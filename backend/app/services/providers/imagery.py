"""Free satellite orthophoto tile fetcher (Esri World Imagery) for terrain & rooftop draping."""

from io import BytesIO
import logging
import math
from typing import Optional

import httpx
from PIL import Image
from pydantic import BaseModel, ConfigDict

from app.core.config import Settings

logger = logging.getLogger(__name__)


class SatelliteImageryResult(BaseModel):
    """Result of fetching and stitching satellite tiles for an AOI."""

    model_config = ConfigDict(arbitrary_types_allowed=True)

    status: str  # "available" | "unavailable"
    source_name: str = "Esri World Imagery"
    licence: str = "Esri, Maxar, Earthstar Geographics (World Imagery)"
    zoom: int = 0
    tiles_fetched: int = 0
    image: Optional[Image.Image] = None
    detail: str = ""


def _lon_to_tile_x_float(lon: float, zoom: int) -> float:
    return (lon + 180.0) / 360.0 * (2**zoom)


def _lat_to_tile_y_float(lat: float, zoom: int) -> float:
    lat_clamped = max(-85.05112878, min(85.05112878, lat))
    rad = math.radians(lat_clamped)
    return (1.0 - math.log(math.tan(rad) + 1.0 / math.cos(rad)) / math.pi) / 2.0 * (2**zoom)


def choose_tile_zoom(bbox: list[float], *, max_zoom: int = 18, max_tiles: int = 25) -> int:
    """Pick the highest Web Mercator zoom <= max_zoom whose tile grid fits within max_tiles."""
    min_lon, min_lat, max_lon, max_lat = bbox
    for z in range(max_zoom, 11, -1):
        x0 = int(math.floor(_lon_to_tile_x_float(min_lon, z)))
        x1 = int(math.floor(_lon_to_tile_x_float(max_lon, z)))
        y0 = int(math.floor(_lat_to_tile_y_float(max_lat, z)))
        y1 = int(math.floor(_lat_to_tile_y_float(min_lat, z)))
        count = (max(0, x1 - x0) + 1) * (max(0, y1 - y0) + 1)
        if count <= max_tiles:
            return z
    return 12


def fetch_satellite_imagery(
    bbox: list[float],
    settings: Settings,
    *,
    http_client: Optional[httpx.Client] = None,
) -> SatelliteImageryResult:
    """Fetch, stitch, and crop satellite orthophoto imagery to the exact AOI bounding box."""
    if not settings.satellite_imagery_enabled:
        return SatelliteImageryResult(status="unavailable", detail="Satellite imagery disabled in settings.")

    min_lon, min_lat, max_lon, max_lat = bbox
    zoom = choose_tile_zoom(
        bbox,
        max_zoom=settings.satellite_max_zoom,
        max_tiles=settings.satellite_max_tiles,
    )

    fx0 = _lon_to_tile_x_float(min_lon, zoom)
    fx1 = _lon_to_tile_x_float(max_lon, zoom)
    fy0 = _lat_to_tile_y_float(max_lat, zoom)  # North = smaller tile y
    fy1 = _lat_to_tile_y_float(min_lat, zoom)  # South = larger tile y

    tx0, tx1 = int(math.floor(fx0)), int(math.floor(fx1))
    ty0, ty1 = int(math.floor(fy0)), int(math.floor(fy1))

    cols = max(1, tx1 - tx0 + 1)
    rows = max(1, ty1 - ty0 + 1)
    tile_px = 256
    mosaic = Image.new("RGB", (cols * tile_px, rows * tile_px))

    headers = {"User-Agent": settings.nominatim_user_agent}
    fetched = 0

    def _download(client: httpx.Client) -> int:
        ok_count = 0
        for ty in range(ty0, ty1 + 1):
            for tx in range(tx0, tx1 + 1):
                url = settings.satellite_tile_url_template.format(z=zoom, x=tx, y=ty)
                resp = client.get(url, headers=headers, timeout=10.0)
                if resp.status_code != 200:
                    continue
                tile_img = Image.open(BytesIO(resp.content)).convert("RGB")
                mosaic.paste(tile_img, ((tx - tx0) * tile_px, (ty - ty0) * tile_px))
                ok_count += 1
        return ok_count

    try:
        if http_client is not None:
            fetched = _download(http_client)
        else:
            with httpx.Client(timeout=10.0, follow_redirects=True) as client:
                fetched = _download(client)
    except Exception as exc:
        logger.warning("Satellite imagery fetch failed for bbox %s: %s", bbox, exc)
        return SatelliteImageryResult(status="unavailable", zoom=zoom, detail=str(exc))

    if fetched == 0:
        return SatelliteImageryResult(status="unavailable", zoom=zoom, detail="No satellite tiles returned.")

    # Crop mosaic to exact AOI pixel bounds
    left = max(0, int(round((fx0 - tx0) * tile_px)))
    top = max(0, int(round((fy0 - ty0) * tile_px)))
    right = min(mosaic.width, max(left + 1, int(round((fx1 - tx0) * tile_px))))
    bottom = min(mosaic.height, max(top + 1, int(round((fy1 - ty0) * tile_px))))

    cropped = mosaic.crop((left, top, right, bottom))
    max_dim = max(cropped.width, cropped.height)
    if max_dim > settings.satellite_texture_max_px:
        scale = settings.satellite_texture_max_px / float(max_dim)
        cropped = cropped.resize(
            (max(1, int(round(cropped.width * scale))), max(1, int(round(cropped.height * scale)))),
            Image.Resampling.LANCZOS,
        )

    return SatelliteImageryResult(
        status="available",
        zoom=zoom,
        tiles_fetched=fetched,
        image=cropped,
        detail=f"Stitched {fetched} satellite tiles at zoom {zoom} ({cropped.width}x{cropped.height}px)",
    )
