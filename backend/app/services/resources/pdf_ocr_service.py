"""OCR fallback service for scanned PDF pages using PyMuPDF rendering + Tesseract."""

import io
import shutil
from typing import Optional

import fitz
from PIL import Image
from pydantic import BaseModel
import pytesseract


class OCRResult(BaseModel):
    ocr_available: bool
    text: str = ""
    note: str


def is_tesseract_available() -> bool:
    return shutil.which("tesseract") is not None


def run_ocr_on_pdf_page(page: fitz.Page, dpi: int = 200) -> OCRResult:
    """Render a PDF page to an image and run Tesseract OCR if installed."""
    if not is_tesseract_available():
        return OCRResult(
            ocr_available=False,
            text="",
            note="OCR fallback skipped: Tesseract OCR binary is not installed on this host.",
        )
    try:
        pix = page.get_pixmap(dpi=dpi)
        img = Image.open(io.BytesIO(pix.tobytes("png")))
        text = pytesseract.image_to_string(img) or ""
        return OCRResult(
            ocr_available=True,
            text=text.strip(),
            note=f"OCR completed at {dpi} DPI.",
        )
    except Exception as exc:
        return OCRResult(
            ocr_available=False,
            text="",
            note=f"OCR execution failed: {exc}",
        )
