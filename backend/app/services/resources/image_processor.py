"""Image validation, EXIF GPS extraction, and OpenCV visual analysis."""

import io
from typing import Any, Optional

import cv2
import numpy as np
from PIL import ExifTags, Image
from pydantic import BaseModel, Field


class ImageAnalysisResult(BaseModel):
    filename: str
    width_px: int
    height_px: int
    format: str
    has_gps_exif: bool = False
    gps_lon: Optional[float] = None
    gps_lat: Optional[float] = None
    camera_make: Optional[str] = None
    camera_model: Optional[str] = None
    dominant_rgb: list[int] = Field(default_factory=list)
    mean_brightness: float = 0.0
    edge_density: float = 0.0
    placement_status: str = "unplaced_reference_only"
    confidence_tier: str = "approximate_visual"
    notes: list[str] = Field(default_factory=list)


def _dms_to_decimal(dms: Any, ref: str) -> Optional[float]:
    try:
        vals = [float(x) for x in dms]
        if len(vals) != 3:
            return None
        dec = vals[0] + vals[1] / 60.0 + vals[2] / 3600.0
        if ref in ("S", "W"):
            dec = -dec
        return round(dec, 6)
    except Exception:
        return None


def process_image_bytes(data: bytes, filename: str) -> ImageAnalysisResult:
    """Validate and analyze an uploaded photograph/map using Pillow EXIF + OpenCV."""
    if not data:
        raise ValueError(f"Image file '{filename}' is empty.")

    arr = np.frombuffer(data, dtype=np.uint8)
    bgr = cv2.imdecode(arr, cv2.IMREAD_COLOR)
    if bgr is None or bgr.size == 0:
        raise ValueError(f"Corrupted or unsupported image '{filename}'.")

    h, w = bgr.shape[:2]
    rgb = cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)
    mean_rgb = [int(round(v)) for v in np.mean(rgb.reshape(-1, 3), axis=0)]
    gray = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)
    mean_brightness = round(float(np.mean(gray)), 2)

    edges = cv2.Canny(gray, 80, 180)
    edge_density = round(float(np.count_nonzero(edges)) / max(float(w * h), 1.0), 4)

    has_gps = False
    gps_lon: Optional[float] = None
    gps_lat: Optional[float] = None
    make: Optional[str] = None
    model: Optional[str] = None
    img_fmt = "IMAGE"
    notes: list[str] = []

    try:
        pil_img = Image.open(io.BytesIO(data))
        img_fmt = str(pil_img.format or "IMAGE")
        exif_raw = pil_img.getexif()
        if exif_raw:
            exif = {ExifTags.TAGS.get(k, k): v for k, v in exif_raw.items()}
            make = str(exif["Make"]).strip() if exif.get("Make") else None
            model = str(exif["Model"]).strip() if exif.get("Model") else None

            gps_ifd = exif_raw.get_ifd(0x8825)
            if gps_ifd:
                gps_tags = {ExifTags.GPSTAGS.get(k, k): v for k, v in gps_ifd.items()}
                lat_val = _dms_to_decimal(gps_tags.get("GPSLatitude"), str(gps_tags.get("GPSLatitudeRef", "N")))
                lon_val = _dms_to_decimal(gps_tags.get("GPSLongitude"), str(gps_tags.get("GPSLongitudeRef", "E")))
                if lat_val is not None and lon_val is not None:
                    has_gps = True
                    gps_lat = lat_val
                    gps_lon = lon_val
    except Exception as exc:
        notes.append(f"EXIF inspection partial: {exc}")

    if not has_gps:
        notes.append("No GPS EXIF coordinates found; kept as unplaced visual reference (not arbitrarily placed).")
    else:
        notes.append(f"EXIF GPS detected ({gps_lat}, {gps_lon}).")

    if edge_density > 0.08:
        notes.append("High structural edge density detected (suitable for facade/street visual cue).")

    return ImageAnalysisResult(
        filename=filename,
        width_px=int(w),
        height_px=int(h),
        format=img_fmt,
        has_gps_exif=has_gps,
        gps_lon=gps_lon,
        gps_lat=gps_lat,
        camera_make=make,
        camera_model=model,
        dominant_rgb=mean_rgb,
        mean_brightness=mean_brightness,
        edge_density=edge_density,
        placement_status="geolocated_exif" if has_gps else "unplaced_reference_only",
        confidence_tier="approximate_visual",
        notes=notes,
    )
