import os
import io
import re
import csv
import json
from pathlib import Path

import cv2
import fitz  # PyMuPDF: render PDF pages to images
import numpy as np
import requests
from PIL import Image, UnidentifiedImageError
from flask import Flask, jsonify, render_template, request, send_file
from docx import Document
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas
from werkzeug.utils import secure_filename

app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = 25 * 1024 * 1024

ALLOWED_IMAGES = {"png", "jpg", "jpeg", "bmp", "tif", "tiff"}
ALLOWED_EXTENSIONS = ALLOWED_IMAGES | {"pdf"}
LANGUAGES = {"ind", "eng", "ind+eng"}

def preprocess_image(image_bytes, options):
    """Prapemrosesan: grayscale, peningkatan kontras, denoise,
    deskew opsional, dan threshold."""
    pil = Image.open(io.BytesIO(image_bytes)).convert("RGB")
    rgb = np.array(pil)
    image = cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR)
    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)

    h, w = gray.shape[:2]
    if max(h, w) < 1800:
        scale = min(2.0, 1800 / max(h, w))
        gray = cv2.resize(gray, None, fx=scale, fy=scale,
                          interpolation=cv2.INTER_CUBIC)

    if options.get("contrast", True):
        gray = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8)).apply(gray)

    if options.get("denoise", True):
        gray = cv2.medianBlur(gray, 3)

    if options.get("deskew", True):
        gray = deskew(gray)

    if options.get("threshold", True):
        # Adaptive threshold membantu foto dengan pencahayaan tidak merata.
        processed = cv2.adaptiveThreshold(
            gray, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C,
            cv2.THRESH_BINARY, 31, 11
        )
    else:
        processed = gray
    return processed


def deskew(gray):
    """Meluruskan kemiringan kecil berdasarkan piksel foreground."""
    try:
        inverted = cv2.bitwise_not(gray)
        _, binary = cv2.threshold(inverted, 0, 255,
                                  cv2.THRESH_BINARY + cv2.THRESH_OTSU)
        coords = np.column_stack(np.where(binary > 0))
        if len(coords) < 100:
            return gray
        angle = cv2.minAreaRect(coords)[-1]
        if angle < -45:
            angle = -(90 + angle)
        else:
            angle = -angle
        if abs(angle) > 12 or abs(angle) < 0.25:
            return gray
        h, w = gray.shape[:2]
        matrix = cv2.getRotationMatrix2D((w // 2, h // 2), angle, 1.0)
        return cv2.warpAffine(gray, matrix, (w, h),
                              flags=cv2.INTER_CUBIC,
                              borderMode=cv2.BORDER_REPLICATE)
    except Exception:
        return gray


def image_bytes_to_pil(image_bytes):
    return Image.open(io.BytesIO(image_bytes)).convert("RGB")


def pdf_to_images(pdf_bytes, max_pages=20):
    """Render PDF menjadi gambar per halaman. Maksimal 20 halaman per proses."""
    doc = fitz.open(stream=pdf_bytes, filetype="pdf")
    if doc.page_count > max_pages:
        raise ValueError(f"PDF memiliki {doc.page_count} halaman. Batas saat ini {max_pages} halaman.")
    images = []
    for page in doc:
        pix = page.get_pixmap(matrix=fitz.Matrix(2, 2), alpha=False)
        images.append(pix.tobytes("png"))
    doc.close()
    return images


def clean_ocr_text(text):
    """Rapikan whitespace tanpa mengubah isi kata secara agresif."""
    text = text.replace("\x0c", "")
    lines = [re.sub(r"[ \t]+", " ", line).strip() for line in text.splitlines()]
    while lines and not lines[0]:
        lines.pop(0)
    while lines and not lines[-1]:
        lines.pop()
    cleaned = []
    blank = False
    for line in lines:
        if not line:
            if not blank:
                cleaned.append("")
            blank = True
        else:
            cleaned.append(line)
            blank = False
    return "\n".join(cleaned).strip()

def ocr_space(image, language="eng"):
    """Kirim gambar hasil pra-pemrosesan OpenCV ke API OCR.space."""
    api_key = os.environ.get("OCR_SPACE_API_KEY")
    if not api_key:
        raise RuntimeError("OCR_SPACE_API_KEY belum diatur di Environment Variables.")

    # Paket gratis OCR.space membatasi file sekitar 1 MB.
    # Kompres JPEG dulu; perkecil resolusi hanya kalau masih terlalu besar.
    for _ in range(4):
        for quality in (90, 80, 70, 60):
            ok, buf = cv2.imencode(".jpg", image, [cv2.IMWRITE_JPEG_QUALITY, quality])
            if len(buf) <= 1_000_000:
                break
        if len(buf) <= 1_000_000:
            break
        image = cv2.resize(image, None, fx=0.8, fy=0.8,
                           interpolation=cv2.INTER_AREA)

    resp = requests.post(
        "https://api.ocr.space/parse/image",
        files={"file": ("page.jpg", io.BytesIO(buf.tobytes()), "image/jpeg")},
        data={"language": "eng", "OCREngine": 2, "scale": "true", "isTable": "true"},
        headers={"apikey": api_key},
        timeout=60,
    )
    resp.raise_for_status()
    result = resp.json()
    if result.get("IsErroredOnProcessing"):
        msg = result.get("ErrorMessage")
        if isinstance(msg, list):
            msg = "; ".join(msg)
        raise RuntimeError(msg or "OCR.space gagal memproses gambar.")
    return "\n".join(p.get("ParsedText", "") for p in result.get("ParsedResults", []))

def extract_fields(text):
    """Ekstraksi pola sederhana; hasil perlu diverifikasi pengguna."""
    # Gabungkan pola "label / : / nilai" (teks asli PDF) menjadi satu baris
    text = re.sub(r"[ \t]*\n[ \t]*:[ \t]*\n?[ \t]*", " : ", text)

    patterns = {
        "NIM": [r"(?im)\b(?:NIM|N\.I\.M)[ \t]*[:\-]?[ \t]*(\d[A-Z0-9./-]{4,})"],
        "Nama": [r"(?im)\bNama[ \t]*[:\-]?[ \t]*([A-Z][A-Z .,'-]{2,})"],
        "IPK": [r"(?im)\bIPK[ \t]*[:\-]?[ \t]*([0-4](?:[.,]\d{1,2})?)"],
        "Tanggal": [
            r"(?im)\b(?:Tanggal|Tgl)[ \t]*[:\-]?[ \t]*(\d{1,2}[/-]\d{1,2}[/-]\d{2,4})",
            r"(?im)\b(\d{1,2}\s+(?:Januari|Februari|Maret|April|Mei|Juni|Juli|Agustus|September|Oktober|November|Desember)\s+\d{4})",
        ],
    }
    result = {}
    for label, options in patterns.items():
        value = ""
        for pattern in options:
            match = re.search(pattern, text)
            if match:
                value = match.group(1).strip()
                break
        result[label] = value
    return result

def allowed_file(filename):
    return "." in filename and filename.rsplit(".", 1)[1].lower() in ALLOWED_EXTENSIONS


@app.get("/")
def index():
    return render_template("index.html")


@app.post("/api/ocr")
def perform_ocr():
    if "document" not in request.files:
        return jsonify({"error": "Pilih gambar atau PDF terlebih dahulu."}), 400
    uploaded = request.files["document"]
    if not uploaded.filename:
        return jsonify({"error": "File belum dipilih."}), 400

    filename = secure_filename(uploaded.filename)
    if not allowed_file(filename):
        return jsonify({"error": "Format tidak didukung. Gunakan gambar atau PDF."}), 400

    language = request.form.get("language", "ind+eng")
    if language not in LANGUAGES:
        return jsonify({"error": "Pilihan bahasa OCR tidak valid."}), 400

    options = {
        "contrast": request.form.get("contrast") == "on",
        "denoise": request.form.get("denoise") == "on",
        "deskew": request.form.get("deskew") == "on",
        "threshold": request.form.get("threshold") == "on",
    }
    raw = uploaded.read()
    if not raw:
        return jsonify({"error": "File kosong atau tidak dapat dibaca."}), 400

    try:
        extension = filename.rsplit(".", 1)[1].lower()
        page_results = []
        if extension == "pdf":
            doc = fitz.open(stream=raw, filetype="pdf")
            if doc.page_count > 20:
                doc.close()
                raise ValueError(f"PDF memiliki {doc.page_count} halaman. Batas saat ini 20 halaman.")
            for number, page in enumerate(doc, start=1):
                text = page.get_text("text").strip()
                if len(text) < 30:
                    # PDF hasil scan (tidak ada teks asli): pakai OCR
                    pix = page.get_pixmap(matrix=fitz.Matrix(3, 3), alpha=False)
                    processed = preprocess_image(pix.tobytes("png"), options)
                    text = ocr_space(processed, "eng")
                page_results.append({"page": number, "text": clean_ocr_text(text)})
            doc.close()
        else:
            processed = preprocess_image(raw, options)
            text = ocr_space(processed, "eng")
            page_results.append({"page": 1, "text": clean_ocr_text(text)})

        combined = "\n\n".join(
            f"--- HALAMAN {item['page']} ---\n{item['text']}"
            for item in page_results
        ).strip()
        if not combined:
            combined = "Tidak ada teks yang berhasil dikenali. Coba gambar lebih jelas."
        fields = extract_fields(combined)
        return jsonify({
            "text": combined,
            "filename": filename,
            "language": language,
            "pages": len(page_results),
            "characters": len(combined),
            "words": len(combined.split()),
            "fields": fields
        })
    except (UnidentifiedImageError, fitz.FileDataError):
        return jsonify({"error": "File bukan gambar/PDF valid atau file rusak."}), 400
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    except requests.RequestException as exc:
        return jsonify({"error": "Gagal menghubungi layanan OCR: " + str(exc)}), 502
    except Exception as exc:
        app.logger.exception("OCR error")
        return jsonify({"error": "Terjadi kesalahan saat OCR: " + str(exc)}), 500


@app.post("/api/export")
def export_result():
    data = request.get_json(silent=True) or {}
    text = str(data.get("text", ""))
    filename = secure_filename(str(data.get("filename", "hasil-ocr"))) or "hasil-ocr"
    fmt = str(data.get("format", "txt")).lower()
    fields = data.get("fields") or {}

    if not text.strip():
        return jsonify({"error": "Belum ada hasil OCR untuk diekspor."}), 400

    buffer = io.BytesIO()
    if fmt == "txt":
        buffer.write(text.encode("utf-8"))
        mimetype, suffix = "text/plain; charset=utf-8", "txt"
    elif fmt == "docx":
        doc = Document()
        doc.add_heading("Hasil OCR Dokumen Akademik", 0)
        for paragraph in text.split("\n"):
            doc.add_paragraph(paragraph)
        doc.save(buffer)
        mimetype, suffix = "application/vnd.openxmlformats-officedocument.wordprocessingml.document", "docx"
    elif fmt == "pdf":
        pdf = canvas.Canvas(buffer, pagesize=A4)
        width, height = A4
        y = height - 48
        pdf.setTitle("Hasil OCR - " + filename)
        pdf.setFont("Helvetica-Bold", 14)
        pdf.drawString(42, y, "Hasil OCR Dokumen Akademik")
        y -= 28
        pdf.setFont("Helvetica", 9)
        for line in text.splitlines():
            # Bungkus baris panjang agar tidak keluar halaman.
            chunks = [line[i:i+105] for i in range(0, max(1, len(line)), 105)]
            for chunk in chunks:
                safe = chunk.encode("latin-1", "replace").decode("latin-1")
                if y < 45:
                    pdf.showPage()
                    pdf.setFont("Helvetica", 9)
                    y = height - 45
                pdf.drawString(42, y, safe)
                y -= 13
        pdf.save()
        mimetype, suffix = "application/pdf", "pdf"
    elif fmt in {"json", "csv"}:
        if fmt == "json":
            payload = {"filename": filename, "text": text, "extracted_fields": fields}
            buffer.write(json.dumps(payload, ensure_ascii=False, indent=2).encode("utf-8"))
            mimetype, suffix = "application/json", "json"
        else:
            output = io.StringIO()
            writer = csv.writer(output)
            writer.writerow(["Field", "Value"])
            for key, value in fields.items():
                writer.writerow([key, value])
            writer.writerow(["Teks lengkap", text])
            buffer.write(("\ufeff" + output.getvalue()).encode("utf-8"))
            mimetype, suffix = "text/csv; charset=utf-8", "csv"
    else:
        return jsonify({"error": "Format ekspor tidak dikenal."}), 400

    buffer.seek(0)
    return send_file(buffer, mimetype=mimetype, as_attachment=True,
                     download_name=f"{Path(filename).stem}-hasil-ocr.{suffix}")


@app.errorhandler(413)
def too_large(_error):
    return jsonify({"error": "Ukuran file melebihi batas 25 MB."}), 413


if __name__ == "__main__":
    app.run(host="127.0.0.1", port=5000, debug=True)
