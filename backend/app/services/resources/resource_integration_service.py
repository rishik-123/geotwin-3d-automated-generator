"""Resource session management, multi-resource processing, and UnifiedGeographicDataset integration."""

from datetime import datetime, timezone
from pathlib import Path
from threading import Lock
from typing import Any, Optional
import uuid

from app.core.config import Settings
from app.schemas.job import JobCreateRequest, ProcessingLogEntry, QualityReport, WithResourcesInput
from app.schemas.resource import (
    FeatureConflict,
    GeoreferenceInfo,
    GeoreferenceRequest,
    IntegrateResourcesRequest,
    ProcessResourcesRequest,
    ResourceProcessingReport,
    ResourceRecord,
    ResourceSessionResponse,
    ResourceType,
)
from app.services.cache_service import CacheService
from app.services.job_store import JobStore
from app.services.providers.aoi import validate_bbox
from app.services.providers.elevation import get_elevation_provider
from app.services.resources.feature_matching_service import match_and_merge_layer
from app.services.resources.geojson_processor import GeoJSONProcessingResult, process_geojson_bytes
from app.services.resources.georeferencing_service import georeference_pdf_features
from app.services.resources.image_processor import ImageAnalysisResult, process_image_bytes
from app.services.resources.pdf_processor import PDFExtractionResult, process_pdf_bytes
from app.services.storage_service import StorageService
from app.services.unified_geo import UnifiedGeographicDataset, ValidationStats

ALLOWED_EXTENSIONS: dict[str, ResourceType] = {
    ".geojson": "geojson",
    ".json": "geojson",
    ".pdf": "pdf",
    ".jpg": "image",
    ".jpeg": "image",
    ".png": "image",
}


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


class ResourceIntegrationService:
    """Manages Mode A resource sessions, extraction, georeferencing, conflict review, and Phase 3 integration."""

    def __init__(self) -> None:
        self._lock = Lock()
        self._sessions: dict[str, ResourceSessionResponse] = {}
        self._geojson_results: dict[str, list[GeoJSONProcessingResult]] = {}
        self._pdf_results: dict[str, list[PDFExtractionResult]] = {}
        self._image_results: dict[str, list[ImageAnalysisResult]] = {}

    def create_session(self, project_name: str) -> ResourceSessionResponse:
        now = _utc_now()
        sid = str(uuid.uuid4())
        session = ResourceSessionResponse(
            id=sid,
            project_name=project_name.strip(),
            status="draft",
            created_at=now,
            updated_at=now,
        )
        with self._lock:
            self._sessions[sid] = session
        return session

    def get_session(self, session_id: str) -> Optional[ResourceSessionResponse]:
        with self._lock:
            return self._sessions.get(session_id)

    def add_uploaded_file(
        self,
        *,
        session_id: str,
        filename: str,
        data: bytes,
        content_type: str,
        settings: Settings,
        storage: Optional[StorageService] = None,
    ) -> ResourceRecord:
        session = self.get_session(session_id)
        if not session:
            raise KeyError(f"Resource session '{session_id}' not found.")

        ext = Path(filename).suffix.lower()
        if ext not in ALLOWED_EXTENSIONS:
            raise ValueError(
                f"Unsupported file type '{ext}' for '{filename}'. Allowed: .geojson, .json, .pdf, .jpg, .jpeg, .png."
            )
        if len(data) == 0:
            raise ValueError(f"Uploaded file '{filename}' is empty (0 bytes).")
        if len(data) > settings.max_resource_file_bytes:
            raise ValueError(
                f"File '{filename}' ({len(data)} bytes) exceeds max limit ({settings.max_resource_file_bytes} bytes)."
            )

        res_type = ALLOWED_EXTENSIONS[ext]
        rid = str(uuid.uuid4())
        store = storage or StorageService(settings)
        meta = store.save_resource_file(
            session_id=session_id,
            resource_id=rid,
            filename=filename,
            data=data,
            content_type=content_type,
            resource_type=res_type,
        )

        page_count: Optional[int] = None
        if res_type == "pdf":
            try:
                import fitz
                doc = fitz.open(stream=data, filetype="pdf")
                page_count = doc.page_count
                doc.close()
            except Exception as exc:
                raise ValueError(f"Invalid or corrupted PDF '{filename}': {exc}") from exc

        record = ResourceRecord(
            id=rid,
            session_id=session_id,
            filename=meta.original_filename or Path(filename).name,
            resource_type=res_type,
            content_type=content_type,
            size_bytes=len(data),
            storage_backend=meta.storage_backend,
            bucket=meta.bucket,
            object_key=meta.object_key,
            sha256=meta.sha256,
            status="uploaded",
            page_count=page_count,
            selected_pages=[1] if page_count else [],
            uploaded_at=_utc_now(),
        )
        with self._lock:
            cur = self._sessions[session_id]
            self._sessions[session_id] = cur.model_copy(
                update={"resources": list(cur.resources) + [record], "updated_at": _utc_now()}
            )
        return record

    def process_session(
        self,
        *,
        session_id: str,
        payload: ProcessResourcesRequest,
        settings: Settings,
        storage: Optional[StorageService] = None,
    ) -> ResourceSessionResponse:
        session = self.get_session(session_id)
        if not session:
            raise KeyError(f"Resource session '{session_id}' not found.")
        if not session.resources:
            raise ValueError("Upload at least one resource before processing.")

        store = storage or StorageService(settings)
        updated_resources: list[ResourceRecord] = []
        geojson_list: list[GeoJSONProcessingResult] = []
        pdf_list: list[PDFExtractionResult] = []
        image_list: list[ImageAnalysisResult] = []

        failed_details: list[str] = []
        features_by_source: dict[str, int] = {"geojson": 0, "pdf_vectors": 0, "image_exif": 0}
        valid_geoms = 0
        repaired_geoms = 0
        skipped_geoms = 0
        duplicates = 0

        for rec in session.resources:
            raw = store.load_resource_file(session_id, rec.id, rec.filename)
            if raw is None:
                failed_details.append(f"{rec.filename}: stored file not found")
                updated_resources.append(rec.model_copy(update={"status": "failed", "error_message": "Stored file missing"}))
                continue

            try:
                if rec.resource_type == "geojson":
                    gres = process_geojson_bytes(raw, rec.filename)
                    geojson_list.append(gres)
                    cnt = len(gres.buildings) + len(gres.roads) + len(gres.open_spaces)
                    features_by_source["geojson"] += cnt
                    valid_geoms += gres.valid_count
                    repaired_geoms += gres.repaired_count
                    duplicates += gres.duplicate_count
                    skipped_geoms += len(gres.unsupported_or_invalid)
                    updated_resources.append(
                        rec.model_copy(
                            update={
                                "status": "processed",
                                "summary": {
                                    "source_crs": gres.source_crs,
                                    "buildings": len(gres.buildings),
                                    "roads": len(gres.roads),
                                    "open_spaces": len(gres.open_spaces),
                                    "repaired": gres.repaired_count,
                                    "duplicates": gres.duplicate_count,
                                    "invalid_skipped": len(gres.unsupported_or_invalid),
                                },
                            }
                        )
                    )
                elif rec.resource_type == "pdf":
                    pages = payload.pdf_pages.get(rec.id) or rec.selected_pages or [1]
                    pres = process_pdf_bytes(raw, rec.filename, selected_pages=pages)
                    pdf_list.append(pres)
                    poly_cnt = sum(len(p.polygons) for p in pres.pages)
                    line_cnt = sum(len(p.lines) for p in pres.pages)
                    lbl_cnt = sum(len(p.text_labels) for p in pres.pages)
                    features_by_source["pdf_vectors"] += poly_cnt + line_cnt
                    updated_resources.append(
                        rec.model_copy(
                            update={
                                "status": "processed",
                                "selected_pages": pres.processed_pages,
                                "summary": {
                                    "pages_processed": pres.processed_pages,
                                    "polygons_extracted": poly_cnt,
                                    "lines_extracted": line_cnt,
                                    "text_labels": lbl_cnt,
                                    "detected_scale": pres.detected_scale,
                                    "detected_crs": pres.detected_crs,
                                    "ocr_used": pres.ocr_used,
                                    "notes": pres.notes,
                                },
                            }
                        )
                    )
                elif rec.resource_type == "image":
                    ires = process_image_bytes(raw, rec.filename)
                    image_list.append(ires)
                    if ires.has_gps_exif:
                        features_by_source["image_exif"] += 1
                    updated_resources.append(
                        rec.model_copy(
                            update={
                                "status": "processed",
                                "summary": ires.model_dump(),
                            }
                        )
                    )
            except Exception as exc:
                failed_details.append(f"{rec.filename}: {exc}")
                updated_resources.append(rec.model_copy(update={"status": "failed", "error_message": str(exc)}))

        with self._lock:
            self._geojson_results[session_id] = geojson_list
            self._pdf_results[session_id] = pdf_list
            self._image_results[session_id] = image_list

        # Determine initial georeferencing status
        geojson_bbox = next((g.bbox for g in geojson_list if g.bbox is not None), None)
        georef_info = GeoreferenceInfo(status="unreferenced", detail="No geographic extent established yet.")
        if payload.georeference is not None:
            georef_info = self._apply_georef_internal(pdf_list, payload.georeference)
        elif geojson_bbox is not None:
            georef_info = GeoreferenceInfo(
                status="georeferenced",
                method="geojson_extent",
                target_crs="EPSG:4326",
                bbox=geojson_bbox,
                detail="Geographic extent derived from uploaded GeoJSON.",
            )

        # Compute conflicts if both GeoJSON and georeferenced PDF exist
        conflicts, merge_dups, preview = self._compute_preview_and_conflicts(
            geojson_list, pdf_list, image_list, georef_info
        )
        duplicates += merge_dups

        report = ResourceProcessingReport(
            total_resources_uploaded=len(updated_resources),
            successfully_processed=sum(1 for r in updated_resources if r.status == "processed"),
            failed_resources=len(failed_details),
            failed_details=failed_details,
            features_by_source=features_by_source,
            valid_geometries=valid_geoms,
            invalid_or_repaired_geometries=repaired_geoms,
            unsupported_or_skipped=skipped_geoms,
            duplicate_features=duplicates,
            conflicting_features=len(conflicts),
            features_requiring_review=sum(1 for c in conflicts if c.resolution == "pending")
            + (1 if pdf_list and georef_info.status == "unreferenced" else 0),
            georeferencing=georef_info,
            provenance_notes=[
                "GeoJSON features retain user-provided properties and verified/estimated height tags.",
                "PDF vector shapes are marked as inferred_pdf until confirmed by admin.",
                "Reference images without EXIF GPS are never placed at arbitrary coordinates.",
            ],
        )

        with self._lock:
            cur = self._sessions[session_id]
            updated = cur.model_copy(
                update={
                    "status": "ready_for_review",
                    "resources": updated_resources,
                    "georeferencing": georef_info,
                    "conflicts": conflicts,
                    "extracted_preview": preview,
                    "report": report,
                    "updated_at": _utc_now(),
                }
            )
            self._sessions[session_id] = updated
            return updated

    def _apply_georef_internal(
        self,
        pdf_list: list[PDFExtractionResult],
        req: GeoreferenceRequest,
    ) -> GeoreferenceInfo:
        if not pdf_list:
            return GeoreferenceInfo(status="unreferenced", detail="No processed PDF found to georeference.")
        first_pdf = pdf_list[0]
        if not first_pdf.pages:
            return GeoreferenceInfo(status="unreferenced", detail="PDF has no processed pages.")
        p0 = first_pdf.pages[0]
        polys = [poly for p in first_pdf.pages for poly in p.polygons]
        lines = [ln for p in first_pdf.pages for ln in p.lines]
        _, _, info = georeference_pdf_features(
            polygons=polys,
            lines=lines,
            page_width_pt=p0.width_pt,
            page_height_pt=p0.height_pt,
            control_points=req.control_points,
            target_bbox=req.target_bbox,
            filename=first_pdf.filename,
        )
        return info

    def georeference_session(self, session_id: str, req: GeoreferenceRequest) -> ResourceSessionResponse:
        session = self.get_session(session_id)
        if not session:
            raise KeyError(f"Resource session '{session_id}' not found.")

        with self._lock:
            geojson_list = self._geojson_results.get(session_id, [])
            pdf_list = self._pdf_results.get(session_id, [])
            image_list = self._image_results.get(session_id, [])

        georef_info = self._apply_georef_internal(pdf_list, req)
        conflicts, _, preview = self._compute_preview_and_conflicts(geojson_list, pdf_list, image_list, georef_info)

        with self._lock:
            cur = self._sessions[session_id]
            rep = cur.report.model_copy(
                update={
                    "georeferencing": georef_info,
                    "conflicting_features": len(conflicts),
                    "features_requiring_review": sum(1 for c in conflicts if c.resolution == "pending"),
                }
            ) if cur.report else None
            updated = cur.model_copy(
                update={
                    "georeferencing": georef_info,
                    "conflicts": conflicts,
                    "extracted_preview": preview,
                    "report": rep,
                    "updated_at": _utc_now(),
                }
            )
            self._sessions[session_id] = updated
            return updated

    def _compute_preview_and_conflicts(
        self,
        geojson_list: list[GeoJSONProcessingResult],
        pdf_list: list[PDFExtractionResult],
        image_list: list[ImageAnalysisResult],
        georef_info: GeoreferenceInfo,
    ) -> tuple[list[FeatureConflict], int, dict[str, Any]]:
        g_buildings = [b for g in geojson_list for b in g.buildings]
        g_roads = [r for g in geojson_list for r in g.roads]
        g_open = [o for g in geojson_list for o in g.open_spaces]

        pdf_buildings: list[dict[str, Any]] = []
        pdf_roads: list[dict[str, Any]] = []
        pdf_labels: list[str] = []
        for pres in pdf_list:
            for p in pres.pages:
                pdf_labels.extend(lbl["text"] for lbl in p.text_labels[:30])
            if georef_info.status == "georeferenced" and pres.pages:
                p0 = pres.pages[0]
                polys = [poly for p in pres.pages for poly in p.polygons]
                lines = [ln for p in pres.pages for ln in p.lines]
                cp_list = []
                if georef_info.method == "affine_control_points" and georef_info.bbox:
                    # Use target bbox fallback if control points aren't re-passed; otherwise re-transform via bbox
                    pass
                b_geo, r_geo, _ = georeference_pdf_features(
                    polygons=polys,
                    lines=lines,
                    page_width_pt=p0.width_pt,
                    page_height_pt=p0.height_pt,
                    control_points=cp_list,
                    target_bbox=georef_info.bbox,
                    filename=pres.filename,
                )
                pdf_buildings.extend(b_geo)
                pdf_roads.extend(r_geo)

        _, b_conflicts, b_dups = match_and_merge_layer(
            layer_name="building",
            primary_features=g_buildings,
            secondary_features=pdf_buildings,
            primary_label="user_geojson",
            secondary_label="user_pdf",
        )
        _, r_conflicts, r_dups = match_and_merge_layer(
            layer_name="road",
            primary_features=g_roads,
            secondary_features=pdf_roads,
            primary_label="user_geojson",
            secondary_label="user_pdf",
        )

        preview = {
            "geojson_buildings": len(g_buildings),
            "geojson_roads": len(g_roads),
            "geojson_open_spaces": len(g_open),
            "pdf_buildings_extracted": sum(len(p.polygons) for pres in pdf_list for p in pres.pages),
            "pdf_lines_extracted": sum(len(p.lines) for pres in pdf_list for p in pres.pages),
            "pdf_labels_sample": pdf_labels[:20],
            "images_analyzed": len(image_list),
            "images_with_gps": sum(1 for im in image_list if im.has_gps_exif),
        }
        return b_conflicts + r_conflicts, b_dups + r_dups, preview

    def integrate_to_unified_dataset(
        self,
        *,
        session_id: str,
        req: IntegrateResourcesRequest,
        store: JobStore,
        settings: Settings,
    ) -> tuple[ResourceSessionResponse, str]:
        """Confirm review, integrate all approved resources into UnifiedGeographicDataset, and register a Job."""
        if not req.confirmed:
            raise ValueError("Admin confirmation is required before integrating resources.")

        session = self.get_session(session_id)
        if not session:
            raise KeyError(f"Resource session '{session_id}' not found.")

        with self._lock:
            geojson_list = self._geojson_results.get(session_id, [])
            pdf_list = self._pdf_results.get(session_id, [])

        g_buildings = [b for g in geojson_list for b in g.buildings]
        g_roads = [r for g in geojson_list for r in g.roads]
        g_open = [o for g in geojson_list for o in g.open_spaces]
        g_pois = [p for g in geojson_list for p in g.pois]

        pdf_buildings: list[dict[str, Any]] = []
        pdf_roads: list[dict[str, Any]] = []
        # Only use PDF-derived geometries when explicitly georeferenced (or when no GeoJSON buildings exist)
        use_pdf_geom = (
            session.georeferencing.status == "georeferenced"
            and session.georeferencing.bbox is not None
            and (session.georeferencing.method != "geojson_extent" or len(g_buildings) == 0)
        )
        if use_pdf_geom:
            for pres in pdf_list:
                if not pres.pages:
                    continue
                p0 = pres.pages[0]
                polys = [poly for p in pres.pages for poly in p.polygons]
                lines = [ln for p in pres.pages for ln in p.lines]
                b_geo, r_geo, _ = georeference_pdf_features(
                    polygons=polys,
                    lines=lines,
                    page_width_pt=p0.width_pt,
                    page_height_pt=p0.height_pt,
                    control_points=[],
                    target_bbox=session.georeferencing.bbox,
                    filename=pres.filename,
                )
                pdf_buildings.extend(b_geo)
                pdf_roads.extend(r_geo)

        merged_buildings, _, _ = match_and_merge_layer(
            layer_name="building",
            primary_features=g_buildings,
            secondary_features=pdf_buildings,
            primary_label="user_geojson",
            secondary_label="user_pdf",
            resolutions=req.conflict_resolutions,
        )
        merged_roads, _, _ = match_and_merge_layer(
            layer_name="road",
            primary_features=g_roads,
            secondary_features=pdf_roads,
            primary_label="user_geojson",
            secondary_label="user_pdf",
            resolutions=req.conflict_resolutions,
        )

        if not merged_buildings and not merged_roads and not g_open:
            raise ValueError(
                "No georeferenced geographic features are available to integrate. "
                "Upload a GeoJSON or georeference your PDF first."
            )

        # Compute overall AOI bbox from integrated features
        from shapely.geometry import shape

        min_lon, min_lat, max_lon, max_lat = 180.0, 90.0, -180.0, -90.0
        for feat in merged_buildings + merged_roads + g_open:
            b = shape(feat["geometry"]).bounds
            min_lon, min_lat = min(min_lon, b[0]), min(min_lat, b[1])
            max_lon, max_lat = max(max_lon, b[2]), max(max_lat, b[3])

        # Pad slightly if single-point-like extent
        if max_lon - min_lon < 0.0005:
            min_lon -= 0.0005
            max_lon += 0.0005
        if max_lat - min_lat < 0.0005:
            min_lat -= 0.0005
            max_lat += 0.0005

        aoi_bbox = [round(min_lon, 6), round(min_lat, 6), round(max_lon, 6), round(max_lat, 6)]
        aoi = validate_bbox(aoi_bbox, min_area_km2=settings.min_aoi_area_km2, max_area_km2=settings.max_aoi_area_km2)
        utm_crs = aoi.utm_crs

        # Acquire DEM terrain metadata for the integrated AOI (graceful fallback if unavailable)
        terrain_meta = None
        try:
            terrain_meta = get_elevation_provider(settings, CacheService(settings)).acquire_terrain(aoi_bbox)
        except Exception:
            terrain_meta = None

        known_h = sum(1 for b in merged_buildings if (b.get("properties") or {}).get("height_source") == "source_verified")
        est_h = sum(1 for b in merged_buildings if (b.get("properties") or {}).get("height_source") == "estimated")
        miss_h = len(merged_buildings) - known_h - est_h

        dataset = UnifiedGeographicDataset(
            aoi_bbox=aoi_bbox,
            original_crs="EPSG:4326",
            normalized_crs=utm_crs,
            buildings={"type": "FeatureCollection", "features": merged_buildings},
            roads={"type": "FeatureCollection", "features": merged_roads},
            open_spaces={"type": "FeatureCollection", "features": g_open},
            pois={"type": "FeatureCollection", "features": g_pois},
            terrain=terrain_meta,
            validation_stats=ValidationStats(
                raw_elements=len(merged_buildings) + len(merged_roads) + len(g_open) + len(g_pois),
                buildings_count=len(merged_buildings),
                buildings_with_known_heights=known_h,
                buildings_with_estimated_heights=est_h,
                buildings_missing_heights=miss_h,
                roads_count=len(merged_roads),
                parks_count=len(g_open),
                pois_count=sum(1 for p in g_pois if (p.get("properties") or {}).get("feature_layer") == "poi"),
                trees_count=sum(1 for p in g_pois if (p.get("properties") or {}).get("feature_layer") == "tree"),
            ),
        )

        # Register a Job in JobStore so Phase 3 POST /api/v1/jobs/{job_id}/generate-3d works identically!
        wr_input = WithResourcesInput(
            geojson_filename=next((r.filename for r in session.resources if r.resource_type == "geojson"), None),
            geojson_feature_count=len(g_buildings) + len(g_roads) + len(g_open),
            pdf_filename=next((r.filename for r in session.resources if r.resource_type == "pdf"), None),
            image_filenames=[r.filename for r in session.resources if r.resource_type == "image"],
        )
        job_req = JobCreateRequest(
            project_name=session.project_name,
            mode="with_resources",
            with_resources=wr_input,
        )
        job = store.create_job(job_req)
        store.set_dataset(job.id, dataset)

        q_report = QualityReport(
            buildings_detected=len(merged_buildings),
            buildings_with_known_heights=known_h,
            buildings_with_estimated_heights=est_h,
            road_coverage=f"{len(merged_roads)} integrated road/path features",
            terrain_source_and_resolution="Flat-Ground Fallback (Resource-only integration)",
            image_source_coverage=f"{len(wr_input.image_filenames)} reference image(s) analyzed",
            missing_data=[f"{miss_h} building(s) missing height"] if miss_h else [],
            processing_errors=session.report.failed_details if session.report else [],
            overall_quality_category="Mode A Integrated Dataset (Ready for Phase 3 3D)",
        )
        store.update_job(
            job.id,
            status="completed",
            current_stage="Mode A Resources Integrated (Ready for 3D)",
            progress_percent=100,
            quality_report=q_report,
            log_entry=ProcessingLogEntry(
                timestamp=_utc_now(),
                stage="resource_integration",
                level="info",
                message=f"Integrated {len(merged_buildings)} buildings, {len(merged_roads)} roads from session '{session_id}'.",
            ),
            completed=True,
        )

        with self._lock:
            cur = self._sessions[session_id]
            updated = cur.model_copy(
                update={
                    "status": "integrated",
                    "integrated_job_id": job.id,
                    "updated_at": _utc_now(),
                }
            )
            self._sessions[session_id] = updated
            return updated, job.id

    def clear(self) -> None:
        with self._lock:
            self._sessions.clear()
            self._geojson_results.clear()
            self._pdf_results.clear()
            self._image_results.clear()


resource_service = ResourceIntegrationService()
