"""
Real, permitted geographic data acquisition integration test.
Queries live Nominatim, Overpass API, and Open-Meteo Copernicus DEM for a small known AOI
(Horniman Circle Gardens, Mumbai) and validates the resulting unified dataset.
"""

import os
import pytest

from app.core.config import Settings
from app.services.cache_service import CacheService
from app.services.providers.aoi import validate_bbox
from app.services.providers.elevation import OpenMeteoCopernicusDEMProvider
from app.services.providers.geocoding import NominatimGeocodingProvider
from app.services.providers.overpass import OverpassOSMProvider
from app.services.unified_geo import build_unified_dataset

RUN_REAL_TESTS = os.getenv("GEOTWIN_RUN_REAL_PROVIDER_TESTS", "0") == "1"


@pytest.mark.skipif(
    not RUN_REAL_TESTS,
    reason="Real provider test skipped by default; set GEOTWIN_RUN_REAL_PROVIDER_TESTS=1 to run.",
)
def test_real_permitted_geographic_acquisition() -> None:
    cfg = Settings()
    cache = CacheService(cfg)

    # 1. Real Nominatim Geocoding
    geocoder = NominatimGeocodingProvider(cfg, cache)
    geo_res = geocoder.search("Horniman Circle, Mumbai", limit=3)
    assert len(geo_res.candidates) >= 1
    candidate = geo_res.candidates[0]

    # Clamp to a small ~300m x 300m box around centroid to keep Overpass fast & polite
    bbox = [
        round(candidate.lon - 0.0015, 5),
        round(candidate.lat - 0.0015, 5),
        round(candidate.lon + 0.0015, 5),
        round(candidate.lat + 0.0015, 5),
    ]
    aoi = validate_bbox(bbox, max_area_km2=cfg.max_aoi_area_km2)
    assert aoi.valid is True

    # 2. Real Overpass OSM Acquisition (try primary + public mirrors if overloaded)
    osm_raw = None
    last_err = None
    for endpoint in (
        cfg.overpass_base_url,
        "https://overpass.private.coffee/api/interpreter",
        "https://maps.mail.ru/osm/tools/overpass/api/interpreter",
    ):
        try:
            mirror_cfg = Settings(overpass_base_url=endpoint, provider_max_retries=1)
            osm_raw = OverpassOSMProvider(mirror_cfg, cache).fetch_area_features(aoi.bbox)
            break
        except Exception as exc:
            last_err = exc
    assert osm_raw is not None, f"All public Overpass endpoints failed: {last_err}"
    assert len(osm_raw.elements) > 0

    # 3. Real Copernicus DEM GLO-90 Acquisition (via Open-Meteo)
    elev = OpenMeteoCopernicusDEMProvider(cfg, cache)
    terrain = elev.acquire_terrain(aoi.bbox)

    # 4. Unified Dataset Validation
    dataset = build_unified_dataset(
        aoi_bbox=aoi.bbox,
        normalized_crs=aoi.utm_crs,
        osm_elements=osm_raw.elements,
        retrieved_at=osm_raw.retrieved_at,
        terrain=terrain,
    )
    assert dataset.validation_stats.buildings_count > 0 or dataset.validation_stats.roads_count > 0
    print(
        f"\n[REAL DATA] Location='{candidate.display_name}' | AOI={aoi.area_km2} km2 ({aoi.utm_crs}) | "
        f"Buildings={dataset.validation_stats.buildings_count} | Roads={dataset.validation_stats.roads_count} | "
        f"Terrain={terrain.status} ({terrain.min_elevation_m}..{terrain.max_elevation_m}m)"
    )
