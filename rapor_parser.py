"""Parser e-Rapor (PDF) → data terstruktur. Heuristik berbasis teks & tabel (pdfplumber).

Mendukung dua pola umum: Kurikulum Merdeka (kolom "Nilai Akhir") dan K-13 (kolom "Pengetahuan").
PDF gabungan (banyak siswa dalam satu berkas) dipecah per kemunculan NISN.
CATATAN: template e-Rapor tiap sekolah/aplikasi berbeda-beda. Uji dengan sampel PDF sekolah Anda
dan sesuaikan POLA_* / fungsi _baris_dari_tabel bila ada yang tidak terbaca.
"""
import io
import re
import pdfplumber

POLA_NISN = re.compile(r"NISN\s*(?:/\s*NIS[N]?)?\s*[:\-]?\s*(\d{10})")
POLA_NISN_LONGGAR = re.compile(r"\b(\d{10})\b")
POLA_NAMA = re.compile(r"Nama(?:\s+Peserta\s+Didik|\s+Siswa)?\s*[:\-]\s*(.+?)(?:\s{2,}|\s+(?:Kelas|NISN|Fase|Semester|Tahun)\b|$)", re.I)
POLA_KELAS = re.compile(r"Kelas\s*[:\-]\s*((?:XII|XI|X)\b[\w .\-]*?)(?:\s{2,}|\s+(?:Semester|Fase|Tahun|NISN|Sekolah)\b|$)", re.I)
POLA_SEM = re.compile(r"Semester\s*[:\-]?\s*(\d)?\s*\(?\s*(Ganjil|Genap|Satu|Dua|1|2)?", re.I)
POLA_TA = re.compile(r"Tahun\s+(?:Pelajaran|Ajaran)\s*[:\-]?\s*(\d{4}\s*/\s*\d{4})", re.I)
ABAIKAN = re.compile(r"^(jumlah|rata[- ]?rata|peringkat|ranking|kelompok|muatan lokal|mata pelajaran|no\.?|catatan|ekstrakurikuler|ketidakhadiran|sakit|izin|tanpa keterangan|keterangan|predikat|deskripsi|capaian)\b", re.I)
BASE_TINGKAT = {"X": 0, "XI": 2, "XII": 4}


def _num(t):
    t = str(t or "").strip().replace(",", ".")
    if not re.fullmatch(r"\d{1,3}(?:\.\d+)?", t):
        return None
    v = float(t)
    return v if 0 <= v <= 100 else None


def _tingkat(kelas):
    m = re.match(r"\s*(XII|XI|X)\b", (kelas or "").upper())
    return m.group(1) if m else None


def hitung_semester(teks, kelas):
    """Semester kumulatif 1–6 dari 'Semester : 1 (Ganjil)' + tingkat kelas."""
    m = POLA_SEM.search(teks)
    if not m:
        return None
    angka, kata = m.group(1), (m.group(2) or "").lower()
    ke = None
    if kata in ("ganjil", "satu", "1"):
        ke = 1
    elif kata in ("genap", "dua", "2"):
        ke = 2
    elif angka:
        ke = int(angka)
    if ke is None:
        return None
    if ke > 2:                       # sudah kumulatif (3, 4, 5)
        return ke
    t = _tingkat(kelas)
    return BASE_TINGKAT[t] + ke if t else None


def _baris_dari_tabel(tabel):
    """Ambil (nama, pengetahuan, akhir) dari tabel hasil extract_tables."""
    if not tabel:
        return []
    kepala = " ".join(" ".join(str(c or "") for c in r) for r in tabel[:3]).lower()
    ada_nilai_akhir = "nilai akhir" in kepala
    hasil = []
    for r in tabel:
        sel = [str(c or "").replace("\n", " ").strip() for c in r]
        if not any(sel):
            continue
        # nama mapel: sel pertama yang mengandung huruf >= 3 dan bukan penanda nomor
        idx_nama = next((i for i, c in enumerate(sel) if re.search(r"[A-Za-z]{3,}", c) and not ABAIKAN.match(c)), None)
        if idx_nama is None:
            continue
        angka = [(_num(c)) for c in sel[idx_nama + 1:]]
        angka = [a for a in angka if a is not None]
        if not angka:
            continue
        nama = re.sub(r"^\d+[.\s]+", "", sel[idx_nama]).strip()
        if len(nama) < 3 or ABAIKAN.match(nama):
            continue
        if ada_nilai_akhir:
            hasil.append({"kode": "", "nama": nama, "pengetahuan": None, "akhir": angka[0]})
        else:
            hasil.append({"kode": "", "nama": nama, "pengetahuan": angka[0], "akhir": None})
    return hasil


def _baris_dari_teks(teks):
    hasil = []
    for ln in teks.splitlines():
        m = re.match(r"^\s*(\d{1,2})[.\s]+(.+?)\s+(\d{2,3}(?:[.,]\d+)?)(?:\s+|$)", ln)
        if not m:
            continue
        nama, v = m.group(2).strip(), _num(m.group(3))
        if v is None or len(nama) < 3 or ABAIKAN.match(nama):
            continue
        hasil.append({"kode": "", "nama": nama, "pengetahuan": None, "akhir": v})
    return hasil


def _unik(rows):
    seen, out = set(), []
    for r in rows:
        k = re.sub(r"[^a-z0-9]", "", r["nama"].lower())
        if k in seen:
            continue
        seen.add(k)
        out.append(r)
    return out


def parse_pdf(data: bytes, nama_berkas: str = ""):
    """Mengembalikan daftar segmen: satu per kombinasi (siswa, semester)."""
    segmen = []
    try:
        pdf = pdfplumber.open(io.BytesIO(data))
    except Exception as e:  # PDF rusak
        return [{"nisn": "", "status": "gagal", "pesan": "PDF tidak dapat dibuka: %s" % type(e).__name__, "rows": []}]
    with pdf:
        saat_ini = None
        total_teks = 0
        for hal in pdf.pages:
            teks = hal.extract_text() or ""
            total_teks += len(teks.strip())
            if not teks.strip():
                continue
            m = POLA_NISN.search(teks)
            nisn = m.group(1) if m else None
            if not nisn and saat_ini is None:
                m2 = POLA_NISN_LONGGAR.search(teks)
                nisn = m2.group(1) if m2 else None
            mulai_baru = saat_ini is None or (nisn and nisn != saat_ini["nisn"]) or (
                re.search(r"semester", teks, re.I) and POLA_SEM.search(teks) and saat_ini and saat_ini.get("sem_teks") and
                hitung_semester(teks, (POLA_KELAS.search(teks) or [None, saat_ini["kelas"]])[1] if POLA_KELAS.search(teks) else saat_ini["kelas"]) != saat_ini["semester"] and
                "mata pelajaran" in teks.lower())
            if mulai_baru:
                nm = POLA_NAMA.search(teks)
                kl = POLA_KELAS.search(teks)
                ta = POLA_TA.search(teks)
                kelas = kl.group(1).strip() if kl else (saat_ini["kelas"] if saat_ini and not nisn else "")
                saat_ini = {"nisn": nisn or (saat_ini["nisn"] if saat_ini else ""), "nama": nm.group(1).strip() if nm else "",
                            "kelas": kelas, "semester": hitung_semester(teks, kelas), "sem_teks": bool(POLA_SEM.search(teks)),
                            "tahunAjaran": ta.group(1).replace(" ", "") if ta else "", "rows": [], "halaman": []}
                segmen.append(saat_ini)
            saat_ini["halaman"].append(hal.page_number)
            rows = []
            try:
                for tb in hal.extract_tables():
                    rows += _baris_dari_tabel(tb)
            except Exception:
                rows = []
            if not rows:
                rows = _baris_dari_teks(teks)
            saat_ini["rows"] += rows
        if total_teks == 0:
            return [{"nisn": "", "status": "gagal", "pesan": "PDF berupa gambar/pindaian tanpa teks (perlu OCR atau unggah ulang dari e-Rapor).", "rows": []}]
    hasil = []
    for s in segmen:
        rows = _unik(s["rows"])
        e = {"nisn": s["nisn"], "nama": s["nama"], "kelas": s["kelas"], "semester": s["semester"],
             "tahunAjaran": s["tahunAjaran"], "rows": rows, "status": "ok", "pesan": "", "berkas": nama_berkas}
        if not s["nisn"]:
            e["status"], e["pesan"] = "gagal", "NISN tidak ditemukan."
        elif not rows:
            e["status"], e["pesan"] = "gagal", "Tabel nilai tidak ditemukan pada halaman %s." % ",".join(map(str, s["halaman"]))
        elif s["semester"] is None:
            e["status"], e["pesan"] = "gagal", "Semester tidak terbaca."
        elif s["semester"] > 5:
            e["status"], e["pesan"] = "gagal", "Semester %d di luar cakupan (1–5)." % s["semester"]
        hasil.append(e)
    return hasil or [{"nisn": "", "status": "gagal", "pesan": "Tidak ada data terbaca.", "rows": []}]
