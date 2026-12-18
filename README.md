# Celeris

**Cepat · Tangkas · Elegan** — Aplikasi desktop Windows ringan dan modern untuk memperkecil ukuran berbagai jenis file secara pintar.

[![Download Celeris v2.4.0](https://img.shields.io/badge/Download-Celeris%20Setup%20v2.4.0%20(Windows)-0067C0?style=for-the-badge&logo=windows)](https://github.com/ishalatif/CELERIS/releases/latest)
[![Total Downloads](https://img.shields.io/github/downloads/ishalatif/CELERIS/total?style=for-the-badge&color=0F7B0F)](https://github.com/ishalatif/CELERIS/releases)

---

## Cara Install (Untuk Pengguna Windows)

Tidak perlu meng-install Python atau library tambahan apapun:

1. Buka halaman [**Releases**](https://github.com/ishalatif/CELERIS/releases/latest) *(atau halaman web download `docs/` via GitHub Pages)*.
2. Unduh file **`Celeris-Setup-2.4.0.exe`**.
3. Klik ganda file installer tersebut, lalu klik **Next → Install**.
   - *(Jika Windows SmartScreen muncul karena installer belum bertanda tangan digital komersial, klik **More info → Run anyway**).*
   - *(Jika sebelumnya sudah terpasang versi lama, **tidak perlu uninstall** — installer otomatis menimpa dengan versi terbaru).*
4. Centang **Buat shortcut di Desktop** dan **Tambahkan 'Kompres dengan Celeris' di menu klik kanan Explorer** agar mudah diakses kapan saja.

### Auto-Update Langsung dari Aplikasi (Mulai v2.2.0)

Celeris secara otomatis mengecek pembaruan dari GitHub Releases saat dibuka (atau kapan saja lewat tombol **Cek Pembaruan** di pojok kanan atas). Saat versi baru tersedia, cukup klik **Update & Restart** — Celeris akan mengunduh, memverifikasi SHA-256, memperbarui aplikasi tanpa uninstall manual, lalu membuka ulang secara otomatis.

---

## Fitur Utama

- **Gabung & Pisah PDF**
  - **Gabung ke 1 PDF (`Ctrl+M`)**: susun urutan banyak gambar (`JPG`, `PNG`, `WebP`, dll.) dan/atau dokumen `PDF` lalu gabungkan menjadi 1 file PDF utuh — sekaligus terkompresi sesuai level & target ukuran KB/MB.
  - **Pisah Halaman PDF**: pecah file PDF multi-halaman menjadi file PDF per lembar (`_hal1`, `_hal2`, dst.) dengan 1 klik.
- **Konversi Tipe File (Ubah Format)**
  - **Gambar ↔ Gambar / PDF**: ubah format gambar (`JPG`, `PNG`, `WebP`, `AVIF`, `BMP`, `TIFF`, `GIF`, `ICO`) ke format gambar lain atau langsung ke **PDF**, bisa secara massal maupun diatur khusus per file di daftar antrean.
  - **PDF → Gambar**: ekspor halaman PDF menjadi `JPG`, `PNG`, atau `WebP` (otomatis penomoran `_hal1`, `_hal2`, dst. untuk PDF banyak halaman).
  - **Kompresi & Konversi Sekaligus** atau pilih level **Asli** untuk hanya mengubah tipe file tanpa menurunkan dimensi.
- **Kompresi Pintar & Paralel Multi-Core**
  - **Gambar** (`JPG`, `JPEG`, `PNG`, `WebP`, `BMP`, `TIFF`, `AVIF`, `GIF`, `ICO`) — optimasi kualitas, kuantisasi warna PNG, serta pengecilan dimensi otomatis tanpa merusak orientasi foto (EXIF).
  - **PDF** — optimasi struktur & gambar internal (`pypdf`), dilanjutkan rasterisasi adaptif (`pypdfium2`) bila diperlukan untuk menembus target ukuran KB/MB.
  - **Dokumen Office** (`.docx`, `.xlsx`, `.pptx`) — mengompresi media gambar di dalam dokumen & repacking arsip tanpa merusak format Office.
  - **File Lainnya (Universal)** — kompresi ke format **ZIP** (standar Windows) atau **ZSTD (`.zst`)** untuk rasio kompresi tinggi.
- **Target Ukuran Maksimal (KB / MB)** — dilengkapi tombol cepat **200 KB**, **500 KB**, **1 MB**, dan **2 MB** (cocok untuk syarat upload berkas/formulir).
- **Antarmuka Native Windows Explorer (Terang & Gelap)**
  - **Pratinjau Sebelum & Sesudah** untuk membandingkan ketajaman gambar/PDF hasil kompresi.
  - **Menu Klik Kanan Windows Explorer**, **Drag & Drop** (termasuk subfolder), **Simpan Pengaturan Terakhir**, **Akhiran Nama Custom**, dan **Shortcut Keyboard** (`Ctrl+O`, `Ctrl+Shift+O`, `Ctrl+Enter`, `Ctrl+M`, `Esc`).
  - **100% Offline & Aman untuk PC Kantor** — pemrosesan lokal tanpa unggah ke server, tidak pernah menimpa file asli, build tanpa UPX, serta log diagnostik lokal di `%LOCALAPPDATA%\Celeris\logs`.

---

## Menjalankan dari Source Code (Developer)

Persyaratan: **Python 3.10+** di Windows 10/11.

```powershell
git clone https://github.com/ishalatif/CELERIS.git
cd CELERIS
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe run.py
```

### Menjalankan Unit Tests

```powershell
python -m unittest discover -s tests -v
```

### Build Installer Windows Sendiri

Pastikan [Inno Setup 6](https://jrsoftware.org/isinfo.php) terpasang, lalu jalankan:

```powershell
powershell -ExecutionPolicy Bypass -File .\build_installer.ps1
```

Hasil installer akan tersimpan di folder `release\`.

---

## Lisensi

Dirilis di bawah lisensi [MIT](LICENSE).
