"""Uji parser dengan PDF contoh yang dibuat reportlab (3 pola). Jalankan: python3 test_parser.py"""
import io, base64, json
from reportlab.lib.pagesizes import A4
from reportlab.platypus import SimpleDocTemplate, Table, Paragraph, Spacer, PageBreak
from reportlab.lib.styles import getSampleStyleSheet
from rapor_parser import parse_pdf
import main

st = getSampleStyleSheet()

def halaman(nisn, nama, kelas, sem, ta, mapel, k13=False):
    el = [Paragraph("LAPORAN HASIL BELAJAR (RAPOR)", st["Title"]),
          Paragraph("Nama Peserta Didik : %s &nbsp;&nbsp;&nbsp; Kelas : %s" % (nama, kelas), st["Normal"]),
          Paragraph("NISN / NIS : %s / 12345" % nisn, st["Normal"]),
          Paragraph("Semester : %s &nbsp;&nbsp;&nbsp; Tahun Pelajaran : %s" % (sem, ta), st["Normal"]), Spacer(1, 12)]
    if k13:
        data = [["No", "Mata Pelajaran", "Pengetahuan", "", "Keterampilan", ""], ["", "", "Nilai", "Predikat", "Nilai", "Predikat"]]
        for i, (n, v) in enumerate(mapel, 1): data.append([str(i), n, str(v), "B", str(v + 1), "B"])
    else:
        data = [["No", "Mata Pelajaran", "Nilai Akhir", "Capaian Kompetensi"]]
        for i, (n, v) in enumerate(mapel, 1): data.append([str(i), n, str(v), "Menunjukkan penguasaan yang baik"])
    data.append(["", "Jumlah", "999", ""])
    el.append(Table(data, style=[("GRID", (0, 0), (-1, -1), 0.5, "black")]))
    return el

def pdf(*blok):
    buf = io.BytesIO(); doc = SimpleDocTemplate(buf, pagesize=A4); el = []
    for i, b in enumerate(blok):
        if i: el.append(PageBreak())
        el += b
    doc.build(el); return buf.getvalue()

M = [("Pendidikan Agama Islam dan Budi Pekerti", 88), ("Bahasa Indonesia", 90), ("Matematika (Umum)", 85)]
def cek(c, msg):
    if not c: raise SystemExit("GAGAL: " + msg)
    print("  ok ", msg)

# 1. Merdeka, satu siswa, Genap kelas XI -> semester 4
r = parse_pdf(pdf(halaman("0064829104", "AULIA RAHMAWATI", "XI IPA 1", "2 (Genap)", "2024/2025", M)))
cek(len(r) == 1 and r[0]["status"] == "ok", "Merdeka: satu segmen ok")
cek(r[0]["nisn"] == "0064829104" and r[0]["semester"] == 4, "NISN & semester kumulatif (XI Genap = 4)")
cek(len(r[0]["rows"]) == 3 and r[0]["rows"][2]["akhir"] == 85.0, "3 mapel, 'Jumlah' diabaikan")
cek(r[0]["kelas"].startswith("XI IPA 1") and r[0]["tahunAjaran"] == "2024/2025", "kelas & tahun ajaran")
# 2. K13: pengetahuan diambil dari kolom Nilai pertama
r = parse_pdf(pdf(halaman("0064829104", "AULIA", "X IPA 1", "1 (Ganjil)", "2022/2023", M, k13=True)))
cek(r[0]["status"] == "ok" and r[0]["semester"] == 1 and r[0]["rows"][0]["pengetahuan"] == 88.0, "K-13: nilai pengetahuan & semester 1")
# 3. PDF gabungan 2 siswa
r = parse_pdf(pdf(halaman("0000000001", "A", "XII IPA 1", "1 (Ganjil)", "2024/2025", M), halaman("0000000002", "B", "XII IPA 1", "1 (Ganjil)", "2024/2025", M)))
cek(len(r) == 2 and {x["nisn"] for x in r} == {"0000000001", "0000000002"} and all(x["semester"] == 5 for x in r), "PDF gabungan dipecah per siswa (XII Ganjil = 5)")
# 4. XII Genap (semester 6) di luar cakupan
r = parse_pdf(pdf(halaman("0000000001", "A", "XII IPA 1", "2 (Genap)", "2024/2025", M)))
cek(r[0]["status"] == "gagal" and "cakupan" in r[0]["pesan"], "semester 6 ditolak")
# 5. bukan PDF / rusak
r = parse_pdf(b"%PDF-1.4 rusak"); cek(r[0]["status"] == "gagal", "PDF rusak -> gagal, tidak crash")
# 6. API: kunci
c = main.app.test_client(); main.API_KEY = "rahasia"
b = {"files": [{"name": "a.pdf", "b64": base64.b64encode(pdf(halaman("0064829104", "AULIA", "XII IPA 1", "1 (Ganjil)", "2024/2025", M))).decode()}]}
cek(c.post("/parse", json=b).status_code == 401, "tanpa kunci -> 401")
cek(c.post("/parse", json=b, headers={"X-API-Key": "salah"}).status_code == 401, "kunci salah -> 401")
j = c.post("/parse", json=b, headers={"X-API-Key": "rahasia"}).get_json()
cek(j["ok"] and j["results"][0]["semester"] == 5, "API /parse mengembalikan hasil")
j = c.post("/parse", json={"files": [{"name": "x.pdf", "b64": base64.b64encode(b"bukan pdf").decode()}]}, headers={"X-API-Key": "rahasia"}).get_json()
cek(j["results"][0]["status"] == "gagal", "bukan PDF ditolak")
print("Semua uji parser lulus")
