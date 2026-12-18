"""User-friendly Indonesian translations for common file processing exceptions."""

import zipfile
from PIL import UnidentifiedImageError
from pypdf.errors import FileNotDecryptedError, PdfReadError

ENCRYPTED_PDF_KEYWORDS = ("decrypted", "encrypted", "password")


def format_friendly_error(error: Exception) -> str:
    """Translates technical library/OS exceptions into clear Indonesian messages."""
    if isinstance(error, FileNotDecryptedError) or _is_encrypted_pdf_error(error):
        return "PDF terkunci password. Buka kunci password terlebih dahulu sebelum diproses."
    if isinstance(error, PdfReadError):
        return "File PDF rusak atau formatnya tidak didukung."
    if isinstance(error, PermissionError):
        return "File sedang dibuka oleh aplikasi lain atau akses ditolak. Tutup file lalu coba lagi."
    if isinstance(error, FileNotFoundError):
        return "File tidak ditemukan atau sudah dipindahkan."
    if isinstance(error, zipfile.BadZipFile):
        return "Dokumen Office atau arsip rusak sehingga tidak dapat dibaca."
    if isinstance(error, UnidentifiedImageError):
        return "Format gambar rusak atau tidak dikenali."
    if isinstance(error, MemoryError):
        return "Ukuran file terlalu besar untuk memori saat ini. Coba level kompresi Maksimal."
    message = str(error).strip()
    return message or "Terjadi kesalahan yang tidak terduga saat memproses file."


def _is_encrypted_pdf_error(error: Exception) -> bool:
    text = str(error).lower()
    return any(keyword in text for keyword in ENCRYPTED_PDF_KEYWORDS)
