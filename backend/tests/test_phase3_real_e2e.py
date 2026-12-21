"""
Real Phase 2 dataset -> Phase 3 3D GLB generation end-to-end integration test.
Acquires live Nominatim + Overpass + Copernicus DEM data and generates a validated .glb model.
"""

import os
from pathlib import Path
import pytest

from app.core.config import Settings
from app.services.cache_service import CacheService
from app.services.generation.generation_service import run_3d_generation_pipeline
from app.services.providers.aoi import validate_bbox
from app.services.providers.elevation import OpenMeteoCopernicusDEMProvider
from app.services.providers.geocoding import NominatimGeocodingProvider
from app.services.providers.overpass import OverpassOSMProvider
from app.services.storage_service import StorageService
from app.services.unified_geo import build_unified_dataset

RUN_REAL_TESTS = os.getenv("GEOTWIN_RUN_REAL_PROVIDER_TESTS", "0") == "1"


@pytest.mark.skipif(
    not RUN_REAL_TESTS,
    reason="Real E2E test skipped by default; set GEOTWIN_RUN_REAL_PROVIDER_TESTS=1 to run.",
)
def test_real_phase2_to_phase3_3d_generation(tmp_path: Path) -> None:
    cfg = Settings(local_models_dir=str(tmp_path / "models"))
    cache = CacheService(cfg)

    geocoder = NominatimGeocodingProvider(cfg, cache)
    geo_res = geocoder.search("Horniman Circle, Mumbai", limit=3)
    assert len(geo_res.candidates) >= 1
    cand = geo_res.candidates[0]

    aoi = validate_bbox(cand.bbox, max_area_km2=cfg.max_aoi_area_km2)
    osm_raw = OverpassOSMProvider(cfg, cache).fetch_area_features(aoi.bbox)
    terrain = OpenMeteoCopernicusDEMProvider(cfg, cache).acquire_terrain(aoi.bbox)

    dataset = build_unified_dataset(
        aoi_bbox=aoi.bbox,
        normalized_crs=aoi.utm_crs,
        osm_elements=osm_raw.elements,
        retrieved_at=osm_raw.retrieved_at,
        terrain=terrain,
    )

    storage = StorageService(cfg)
    manifest = run_3d_generation_pipeline(
        dataset=dataset,
        project_id="real-e2e-proj",
        dataset_job_id="real-e2e-ds",
        generation_job_id="real-e2e-3d",
        settings=cfg,
        storage=storage,
    )

    assert manifest.building_count > 0
    assert manifest.export_file_size_bytes > 1000
    glb = storage.load_glb("real-e2e-3d")
    assert glb is not None and glb[:4] == b"glTF"
    print(
        f"\n[REAL 3D E2E] AOI={aoi.area_km2:.3f} km2 | Buildings={manifest.building_count} | "
        f"Roads={manifest.road_count} | Paths={manifest.path_count} | Trees={manifest.tree_count} | "
        f"Labels={len(manifest.labels)} | GLB={manifest.export_file_size_bytes} bytes"
    )
