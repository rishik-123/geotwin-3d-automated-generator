"""Vector path and text label extraction from PDF site plans using PyMuPDF."""

import math
from typing import Any

import fitz  # PyMuPDF
from pydantic import BaseModel, Field
from shapely.geometry import LineString, Polygon, mapping


class PDFPageExtraction(BaseModel):
    page_number: int
    width_pt: float
    height_pt: float
    polygons: list[dict[str, Any]] = Field(default_factory=list)
    lines: list[dict[str, Any]] = Field(default_factory=list)
    text_labels: list[dict[str, Any]] = Field(default_factory=list)
    raw_text: str = ""
    is_scanned_candidate: bool = False


def extract_pdf_page_vectors(page: fitz.Page, page_number: int) -> PDFPageExtraction:
    """Extract closed polygon shapes, line paths, and positioned text labels from a PDF page."""
    rect = page.rect
    out = PDFPageExtraction(
        page_number=page_number,
        width_pt=round(float(rect.width), 2),
        height_pt=round(float(rect.height), 2),
    )

    # 1. Extract text blocks with bounding boxes
    blocks = page.get_text("blocks") or []
    text_parts: list[str] = []
    for b in blocks:
        if len(b) >= 5 and isinstance(b[4], str):
            txt = " ".join(b[4].split()).strip()
            if txt:
                text_parts.append(txt)
                cx = (float(b[0]) + float(b[2])) / 2.0
                cy = (float(b[1]) + float(b[3])) / 2.0
                out.text_labels.append({"text": txt, "x": round(cx, 2), "y": round(cy, 2)})
    out.raw_text = "\n".join(text_parts)

    # 2. Extract vector drawings
    drawings = page.get_drawings() or []
    page_area = max(float(rect.width * rect.height), 1.0)

    for d_idx, d in enumerate(drawings):
        items = d.get("items") or []
        close_path = bool(d.get("closePath"))
        pts: list[tuple[float, float]] = []

        for item in items:
            op = item[0]
            if op == "l":  # line segment (p1, p2)
                p1, p2 = item[1], item[2]
                if not pts:
                    pts.append((float(p1.x), float(p1.y)))
                pts.append((float(p2.x), float(p2.y)))
            elif op == "re":  # rectangle
                r = item[1]
                r_pts = [
                    (float(r.x0), float(r.y0)),
                    (float(r.x1), float(r.y0)),
                    (float(r.x1), float(r.y1)),
                    (float(r.x0), float(r.y1)),
                    (float(r.x0), float(r.y0)),
                ]
                poly = Polygon(r_pts)
                if poly.is_valid and 25.0 <= poly.area <= page_area * 0.85:
                    out.polygons.append(
                        {
                            "type": "Feature",
                            "geometry": mapping(poly),
                            "properties": {"pdf_page": page_number, "shape_id": f"p{page_number}_d{d_idx}", "source": "pdf_rect"},
                        }
                    )
            elif op == "c" and len(item) >= 4:  # cubic bezier -> sample endpoint
                p_end = item[3]
                pts.append((float(p_end.x), float(p_end.y)))

        if len(pts) >= 3:
            is_closed = close_path or (math.hypot(pts[0][0] - pts[-1][0], pts[0][1] - pts[-1][1]) < 3.0)
            if is_closed:
                ring = list(pts)
                if ring[0] != ring[-1]:
                    ring.append(ring[0])
                if len(ring) >= 4:
                    poly = Polygon(ring)
                    if poly.is_valid and 25.0 <= poly.area <= page_area * 0.85:
                        out.polygons.append(
                            {
                                "type": "Feature",
                                "geometry": mapping(poly),
                                "properties": {"pdf_page": page_number, "shape_id": f"p{page_number}_d{d_idx}", "source": "pdf_path"},
                            }
                        )
            else:
                line = LineString(pts)
                if line.length >= 10.0:
                    out.lines.append(
                        {
                            "type": "Feature",
                            "geometry": mapping(line),
                            "properties": {"pdf_page": page_number, "shape_id": f"p{page_number}_l{d_idx}", "source": "pdf_line"},
                        }
                    )
        elif len(pts) == 2:
            line = LineString(pts)
            if line.length >= 10.0:
                out.lines.append(
                    {
                        "type": "Feature",
                        "geometry": mapping(line),
                        "properties": {"pdf_page": page_number, "shape_id": f"p{page_number}_l{d_idx}", "source": "pdf_line"},
                    }
                )

    # Associate nearby text labels to extracted polygons
    for poly_feat in out.polygons:
        poly = Polygon(poly_feat["geometry"]["coordinates"][0])
        cx, cy = poly.centroid.x, poly.centroid.y
        best_label = None
        best_dist = 80.0
        for lbl in out.text_labels:
            dist = math.hypot(lbl["x"] - cx, lbl["y"] - cy)
            if dist < best_dist:
                best_dist = dist
                best_label = lbl["text"]
        if best_label:
            poly_feat["properties"]["name"] = best_label

    if not out.raw_text and len(out.polygons) == 0 and len(out.lines) == 0:
        out.is_scanned_candidate = True

    return out
