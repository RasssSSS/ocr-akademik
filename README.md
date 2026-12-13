# AkademikScan OCR — versi pengembangan

Aplikasi web OCR untuk digitalisasi dokumen akademik. Versi ini menambahkan dukungan PDF, opsi prapemrosesan, pencarian teks, ekstraksi field sederhana, dan ekspor multi-format.

## Fitur yang tersedia
1. Input gambar (JPG, PNG, BMP, TIFF) dan PDF.
2. PDF dirender per halaman menjadi gambar (maksimal 20 halaman per proses).
3. Prapemrosesan OpenCV yang dapat diaktifkan/dimatikan:
   - grayscale;
   - peningkatan kontras dengan CLAHE;
   - pengurangan noise dengan median blur;
   - deskew untuk kemiringan kecil;
   - adaptive threshold.
4. Pengenalan teks menggunakan Tesseract OCR melalui pytesseract.
5. Perapian whitespace hasil OCR.
6. Pencarian kata/frasa pada hasil teks.
7. Hasil teks dapat diedit.
8. Ekstraksi field sederhana menggunakan regex: NIM, Nama, IPK, Tanggal.
9. Ekspor TXT, DOCX, PDF, CSV, dan JSON.
10. UI responsif.

## Instalasi di Windows (Python 3.11)
### A. Pasang Tesseract
Unduh installer Windows dari https://github.com/UB-Mannheim/tesseract/wiki
Pasang bahasa Indonesian (`ind`) dan English (`eng`). Periksa melalui:
```powershell
tesseract --version
tesseract --list-langs
```
Jika Tesseract tidak dikenali, atur:
```powershell
$env:TESSERACT_CMD = "C:\Program Files\Tesseract-OCR\tesseract.exe"
```

### B. Pasang dependency dan jalankan
```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
python app.py
```
Buka http://127.0.0.1:5000

## Struktur proyek
```text
AkademikScan_OCR_Web/
├── app.py
├── requirements.txt
├── README.md
├── templates/
│   └── index.html
└── static/
    ├── app.js
    └── style.css
```

## Alur sistem
1. Pengguna mengunggah gambar atau PDF.
2. Flask memvalidasi ekstensi dan ukuran file.
3. Jika PDF, PyMuPDF merender tiap halaman menjadi gambar.
4. OpenCV melakukan prapemrosesan yang dipilih pengguna.
5. pytesseract meneruskan citra ke Tesseract sesuai bahasa.
6. Hasil OCR dirapikan dan field sederhana dicoba diekstrak dengan regex.
7. Website menampilkan hasil yang dapat diedit, dicari, disalin, dan diekspor.

## Penjelasan batasan teknis
- Deskew membantu memperbaiki rotasi kecil; belum menjamin koreksi perspektif untuk foto yang diambil dari sudut tajam.
- Deteksi area teks khusus (EAST/CRAFT) belum ditambahkan. Tesseract menggunakan segmentasi halaman internal (`--psm 6`).
- Koreksi karakter O/0 atau I/1 tidak diterapkan otomatis agar data akademik tidak berubah keliru.
- Ekstraksi NIM/Nama/IPK/Tanggal berbasis pola regex sederhana. Format dokumen tiap kampus berbeda, sehingga hasilnya harus diverifikasi.
- PDF hasil ekspor berisi teks OCR yang dapat dicari, bukan PDF asli dengan lapisan teks transparan di atas scan.
- PDF dibatasi 20 halaman per proses dan unggahan 25 MB.
- File tidak disimpan ke database; aplikasi ini merupakan prototipe lokal untuk demonstrasi.

## Uji coba yang disarankan
- Scan dokumen lurus, terang, dan tajam.
- Foto dokumen sedikit miring.
- PDF beberapa halaman.
- Dokumen dengan teks Indonesia dan Inggris.
- Coba cari kata, edit hasil, lalu ekspor setiap format.
