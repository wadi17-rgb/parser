"""Layanan parser e-Rapor (Cloud Run / Render). Dipanggil dari Google Apps Script lewat UrlFetchApp.

POST /parse  header: X-API-Key  body: {"files":[{"name":"x.pdf","b64":"..."}]}
→ {"ok":true,"results":[ ...segmen... ]}
"""
import base64
import hmac
import os
from flask import Flask, jsonify, request
from rapor_parser import parse_pdf

app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = 40 * 1024 * 1024
API_KEY = os.environ.get("PARSER_KEY", "")


def _izinkan():
    kunci = request.headers.get("X-API-Key", "")
    return bool(API_KEY) and hmac.compare_digest(kunci.encode(), API_KEY.encode())


@app.get("/health")
def health():
    return jsonify(ok=True)


@app.post("/parse")
def parse():
    if not _izinkan():
        return jsonify(ok=False, pesan="Tidak diizinkan."), 401
    body = request.get_json(silent=True) or {}
    hasil = []
    for f in (body.get("files") or [])[:20]:
        try:
            data = base64.b64decode(f.get("b64", ""), validate=False)
            if not data.startswith(b"%PDF"):
                hasil.append({"nisn": "", "status": "gagal", "pesan": "Bukan berkas PDF.", "rows": []})
                continue
            hasil += parse_pdf(data, f.get("name", ""))
        except Exception as e:  # jangan bocorkan detail internal
            hasil.append({"nisn": "", "status": "gagal", "pesan": "Gagal memproses berkas (%s)." % type(e).__name__, "rows": []})
    return jsonify(ok=True, results=hasil)


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", "8080")))
