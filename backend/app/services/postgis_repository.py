"""PostGIS persistence repository for projects, jobs, and unified spatial features."""

import json
import uuid
from typing import Any

from sqlalchemy import create_engine, text

from app.core.config import Settings
from app.services.unified_geo import UnifiedGeographicDataset


class PostGISPersistenceError(RuntimeError):
    """Raised when persisting spatial features to PostGIS fails."""


_DDL_STATEMENTS = [
    "CREATE EXTENSION IF NOT EXISTS postgis;",
    """
    CREATE TABLE IF NOT EXISTS projects (
        id UUID PRIMARY KEY,
        name VARCHAR(120) NOT NULL,
        description TEXT,
        mode VARCHAR(32) NOT NULL,
        location_label VARCHAR(200),
        aoi_geom geometry(Polygon, 4326),
        created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
    );
    """,
    """
    CREATE TABLE IF NOT EXISTS generation_jobs (
        id UUID PRIMARY KEY,
        project_id UUID REFERENCES projects(id) ON DELETE CASCADE,
        mode VARCHAR(32) NOT NULL,
        status VARCHAR(32) NOT NULL,
        current_stage VARCHAR(120) NOT NULL,
        progress_percent INTEGER NOT NULL DEFAULT 0,
        error_message TEXT,
        quality_report JSONB,
        created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        completed_at TIMESTAMPTZ
    );
    """,
    """
    CREATE TABLE IF NOT EXISTS geo_features (
        id UUID PRIMARY KEY,
        project_id UUID REFERENCES projects(id) ON DELETE CASCADE,
        job_id UUID REFERENCES generation_jobs(id) ON DELETE CASCADE,
        feature_layer VARCHAR(48) NOT NULL,
        osm_id VARCHAR(64),
        name VARCHAR(255),
        category VARCHAR(64),
        height_source VARCHAR(32),
        properties JSONB NOT NULL DEFAULT '{}'::jsonb,
        provenance JSONB NOT NULL DEFAULT '{}'::jsonb,
        geom geometry(Geometry, 4326) NOT NULL,
        created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
    );
    """,
    "CREATE INDEX IF NOT EXISTS idx_geo_features_geom ON geo_features USING GIST (geom);",
    "CREATE INDEX IF NOT EXISTS idx_geo_features_job_id ON geo_features (job_id);",
]


class PostGISRepository:
    """Persists AOIs and validated geographic features into PostgreSQL/PostGIS."""

    def __init__(self, settings: Settings) -> None:
        self._settings = settings

    def persist_dataset(
        self,
        *,
        project_id: str,
        project_name: str,
        mode: str,
        location_label: str,
        job_id: str,
        dataset: UnifiedGeographicDataset,
    ) -> int:
        min_lon, min_lat, max_lon, max_lat = dataset.aoi_bbox
        aoi_geojson = json.dumps(
            {
                "type": "Polygon",
                "coordinates": [
                    [
                        [min_lon, min_lat],
                        [max_lon, min_lat],
                        [max_lon, max_lat],
                        [min_lon, max_lat],
                        [min_lon, min_lat],
                    ]
                ],
            }
        )

        all_features: list[dict[str, Any]] = (
            list(dataset.buildings.get("features", []))
            + list(dataset.roads.get("features", []))
            + list(dataset.open_spaces.get("features", []))
            + list(dataset.pois.get("features", []))
        )

        try:
            engine = create_engine(
                self._settings.database_url,
                pool_pre_ping=True,
                connect_args={"connect_timeout": 4},
            )
            with engine.begin() as conn:
                for stmt in _DDL_STATEMENTS:
                    conn.execute(text(stmt))

                conn.execute(
                    text(
                        """
                        INSERT INTO projects (id, name, description, mode, location_label, aoi_geom)
                        VALUES (:id, :name, :desc, :mode, :loc, ST_SetSRID(ST_GeomFromGeoJSON(:aoi), 4326))
                        ON CONFLICT (id) DO NOTHING
                        """
                    ),
                    {
                        "id": project_id,
                        "name": project_name,
                        "desc": f"Phase 2 acquisition ({mode})",
                        "mode": mode,
                        "loc": location_label,
                        "aoi": aoi_geojson,
                    },
                )

                conn.execute(
                    text(
                        """
                        INSERT INTO generation_jobs (id, project_id, mode, status, current_stage, progress_percent)
                        VALUES (:id, :pid, :mode, 'running', 'PostGIS Persistence', 85)
                        ON CONFLICT (id) DO NOTHING
                        """
                    ),
                    {"id": job_id, "pid": project_id, "mode": mode},
                )

                if all_features:
                    rows = []
                    for feat in all_features:
                        props = feat.get("properties") or {}
                        provenance = props.get("provenance") or {}
                        rows.append(
                            {
                                "id": str(uuid.uuid4()),
                                "pid": project_id,
                                "jid": job_id,
                                "layer": str(props.get("feature_layer", "unknown")),
                                "osm_id": props.get("osm_id"),
                                "name": props.get("name"),
                                "category": props.get("category") or props.get("highway"),
                                "height_source": props.get("height_source"),
                                "props": json.dumps(props),
                                "prov": json.dumps(provenance),
                                "geom": json.dumps(feat["geometry"]),
                            }
                        )

                    conn.execute(
                        text(
                            """
                            INSERT INTO geo_features
                                (id, project_id, job_id, feature_layer, osm_id, name, category,
                                 height_source, properties, provenance, geom)
                            VALUES
                                (:id, :pid, :jid, :layer, :osm_id, :name, :category,
                                 :height_source, CAST(:props AS jsonb), CAST(:prov AS jsonb),
                                 ST_SetSRID(ST_GeomFromGeoJSON(:geom), 4326))
                            """
                        ),
                        rows,
                    )
            engine.dispose()
            return len(all_features)
        except Exception as exc:
            raise PostGISPersistenceError(f"PostGIS persistence failed: {exc}") from exc
