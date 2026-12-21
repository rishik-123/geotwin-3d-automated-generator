"""Modular PDF site-plan processing service (inspection, vectors, text, OCR, metadata)."""

import re
from typing import Optional

import fitz
from pydantic import BaseModel, Field

from app.services.resources.pdf_ocr_service import run_ocr_on_pdf_page
from app.services.resources.pdf_vector_extractor import PDFPageExtraction, extract_pdf_page_vectors

_SCALE_RE = re.compile(r"\b1\s*:\s*([0-9]{2,6})\b")
_EPSG_RE = re.compile(r"\bEPSG\s*:\s*([0-9]{4,5})\b", re.IGNORECASE)


class PDFExtractionResult(BaseModel):
    filename: str
    page_count: int
    processed_pages: list[int] = Field(default_factory=list)
    pages: list[PDFPageExtraction] = Field(default_factory=list)
    detected_scale: Optional[str] = None
    detected_crs: Optional[str] = None
    north_indicator_found: bool = False
    ocr_used: bool = False
    notes: list[str] = Field(default_factory=list)


def process_pdf_bytes(
    data: bytes,
    filename: str,
    selected_pages: Optional[list[int]] = None,
) -> PDFExtractionResult:
    """Inspect and extract vectors, text, OCR, and map cues from a PDF."""
    if not data:
        raise ValueError(f"PDF file '{filename}' is empty.")

    try:
        doc = fitz.open(stream=data, filetype="pdf")
    except Exception as exc:
        raise ValueError(f"Corrupted or unreadable PDF '{filename}': {exc}") from exc

    total_pages = doc.page_count
    if total_pages == 0:
        doc.close()
        raise ValueError(f"PDF '{filename}' contains 0 pages.")

    if selected_pages:
        page_indices = [p - 1 for p in selected_pages if 1 <= p <= total_pages]
    else:
        page_indices = list(range(min(total_pages, 5)))  # default up to first 5 pages

    res = PDFExtractionResult(
        filename=filename,
        page_count=total_pages,
        processed_pages=[i + 1 for i in page_indices],
    )

    combined_text: list[str] = []
    for idx in page_indices:
        page = doc.load_page(idx)
        page_ext = extract_pdf_page_vectors(page, idx + 1)

        if page_ext.is_scanned_candidate:
            ocr = run_ocr_on_pdf_page(page)
            res.notes.append(f"Page {idx + 1}: {ocr.note}")
            if ocr.ocr_available and ocr.text:
                res.ocr_used = True
                page_ext.raw_text = ocr.text
                page_ext.text_labels.append({"text": ocr.text[:120], "x": page_ext.width_pt / 2.0, "y": page_ext.height_pt / 2.0})

        combined_text.append(page_ext.raw_text)
        res.pages.append(page_ext)

    doc.close()

    full_txt = "\n".join(combined_text)
    scale_m = _SCALE_RE.search(full_txt)
    if scale_m:
        res.detected_scale = f"1:{scale_m.group(1)}"
    epsg_m = _EPSG_RE.search(full_txt)
    if epsg_m:
        res.detected_crs = f"EPSG:{epsg_m.group(1)}"
    if re.search(r"\bnorth\b|\bN\s*\u2191", full_txt, re.IGNORECASE):
        res.north_indicator_found = True

    return res
