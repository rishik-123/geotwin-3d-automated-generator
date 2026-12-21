"""Mocked unit tests for Phase 2 geocoding, AOI, Overpass, caching, and GeoJSON validation."""

from unittest.mock import MagicMock
import httpx
import pytest

from app.core.config import Settings
from app.services.providers.aoi import AOIValidationError, validate_bbox
from app.services.providers.geocoding import GeocodingError, NominatimGeocodingProvider
from app.services.providers.overpass import (
    OverpassError,
    OverpassOSMProvider,
    deduplicate_osm_elements,
)
from app.services.unified_geo import (
    GeoJSONValidationError,
    build_unified_dataset,
    validate_geojson_collection,
)


class FakeCache:
    """In-memory fake Redis cache for isolated unit tests."""

    def __init__(self) -> None:
        self.store: dict[str, object] = {}

    def get_json(self, key: str):
        return self.store.get(key)

    def set_json(self, key: str, value: object, ttl_seconds=None) -> bool:
        self.store[key] = value
        return True

    def enforce_rate_limit(self, provider_key: str, min_interval_seconds: float = 1.0) -> None:
        return None


def test_successful_geocoding_and_redis_cache() -> None:
    cache = FakeCache()
    mock_http = MagicMock(spec=httpx.Client)
    mock_resp = MagicMock()
    mock_resp.status_code = 200
    mock_resp.json.return_value = [
        {
            "place_id": 101,
            "display_name": "Horniman Circle Gardens, Fort, Mumbai",
            "lat": "18.9318",
            "lon": "72.8332",
            "boundingbox": ["18.9308", "18.9328", "72.8322", "72.8342"],
            "category": "leisure",
            "type": "park",
            "importance": 0.65,
        }
    ]
    mock_http.get.return_value = mock_resp

    provider = NominatimGeocodingProvider(Settings(), cache, http_client=mock_http)
    first = provider.search("Horniman Circle Mumbai")
    assert first.cached is False
    assert first.ambiguous is False
    assert len(first.candidates) == 1
    # Locality expansion ensures at least ~500m x 500m extent
    b = first.candidates[0].bbox
    assert (b[2] - b[0]) >= 0.004
    assert (b[3] - b[1]) >= 0.004

    second = provider.search("Horniman Circle Mumbai")
    assert second.cached is True
    assert mock_http.get.call_count == 1


def test_ambiguous_and_invalid_locations() -> None:
    cache = FakeCache()
    mock_http = MagicMock(spec=httpx.Client)
    mock_resp = MagicMock()
    mock_resp.status_code = 200
    mock_resp.json.return_value = [
        {"place_id": 1, "display_name": "Springfield, IL", "lat": "39.8", "lon": "-89.6"},
        {"place_id": 2, "display_name": "Springfield, MA", "lat": "42.1", "lon": "-72.5"},
    ]
    mock_http.get.return_value = mock_resp

    provider = NominatimGeocodingProvider(Settings(), cache, http_client=mock_http)
    res = provider.search("Springfield")
    assert res.ambiguous is True
    assert len(res.candidates) == 2

    with pytest.raises(GeocodingError):
        provider.search("a")


def test_aoi_boundary_validation() -> None:
    valid = validate_bbox([72.830, 18.930, 72.835, 18.935], max_area_km2=25.0)
    assert valid.valid is True
    assert valid.area_km2 > 0
    assert valid.utm_crs.startswith("EPSG:326")

    with pytest.raises(AOIValidationError, match="exceeds maximum"):
        validate_bbox([72.0, 18.0, 73.0, 19.0], max_area_km2=25.0)

    with pytest.raises(AOIValidationError, match="Longitude bounds"):
        validate_bbox([73.0, 18.0, 72.0, 19.0])


def test_osm_building_road_missing_heights_and_deduplication() -> None:
    elements = [
        {
            "type": "way",
            "id": 1001,
            "tags": {"building": "commercial", "name": "Tower A", "height": "42.5 m"},
            "geometry": [
                {"lat": 18.9310, "lon": 72.8320},
                {"lat": 18.9310, "lon": 72.8325},
                {"lat": 18.9315, "lon": 72.8325},
                {"lat": 18.9315, "lon": 72.8320},
            ],
        },
        {
            "type": "way",
            "id": 1001,
            "tags": {"building": "commercial"},
            "geometry": [
                {"lat": 18.9310, "lon": 72.8320},
                {"lat": 18.9310, "lon": 72.8325},
                {"lat": 18.9315, "lon": 72.8325},
            ],
        },
        {
            "type": "way",
            "id": 1002,
            "tags": {"building": "yes"},
            "geometry": [
                {"lat": 18.9320, "lon": 72.8320},
                {"lat": 18.9320, "lon": 72.8323},
                {"lat": 18.9323, "lon": 72.8323},
            ],
        },
        {
            "type": "way",
            "id": 2001,
            "tags": {"highway": "primary", "name": "Main St"},
            "geometry": [
                {"lat": 18.9310, "lon": 72.8315},
                {"lat": 18.9325, "lon": 72.8315},
            ],
        },
        {
            "type": "way",
            "id": 2002,
            "tags": {"highway": "footway"},
            "geometry": [
                {"lat": 18.9312, "lon": 72.8318},
                {"lat": 18.9318, "lon": 72.8318},
            ],
        },
    ]

    deduped = deduplicate_osm_elements(elements)
    assert len(deduped) == 4

    ds = build_unified_dataset(
        aoi_bbox=[72.831, 18.930, 72.833, 18.933],
        normalized_crs="EPSG:32643",
        osm_elements=deduped,
        retrieved_at="2026-12-21T00:00:00Z",
    )
    assert ds.validation_stats.buildings_count == 2
    assert ds.validation_stats.buildings_with_known_heights == 1
    assert ds.validation_stats.buildings_missing_heights == 1
    assert ds.validation_stats.roads_count == 2
    assert ds.validation_stats.pedestrian_paths_count == 1
    assert ds.validation_stats.total_road_length_m > 0


def test_invalid_geojson_raises() -> None:
    with pytest.raises(GeoJSONValidationError):
        validate_geojson_collection({"type": "NotGeoJSON"})

    with pytest.raises(GeoJSONValidationError):
        validate_geojson_collection({"type": "FeatureCollection", "features": [{"type": "Feature"}]})


def test_overpass_timeout_and_retry() -> None:
    cache = FakeCache()
    mock_http = MagicMock(spec=httpx.Client)
    ok_resp = MagicMock()
    ok_resp.status_code = 200
    ok_resp.json.return_value = {"elements": []}

    mock_http.post.side_effect = [httpx.TimeoutException("timeout"), ok_resp]
    cfg = Settings(provider_max_retries=2)
    provider = OverpassOSMProvider(cfg, cache, http_client=mock_http)
    res = provider.fetch_area_features([72.83, 18.93, 72.832, 18.932])
    assert res.elements == []
    assert mock_http.post.call_count == 2

    mock_http2 = MagicMock(spec=httpx.Client)
    mock_http2.post.side_effect = httpx.TimeoutException("persistent timeout")
    provider2 = OverpassOSMProvider(Settings(provider_max_retries=1), FakeCache(), http_client=mock_http2)
    with pytest.raises(OverpassError):
        provider2.fetch_area_features([72.83, 18.93, 72.832, 18.932])
