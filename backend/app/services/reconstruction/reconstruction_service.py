"""Orchestration service for Phase 5 LiDAR & Photogrammetry reconstruction with RustFS storage."""

from datetime import datetime, timezone
from pathlib import Path
from threading import Lock
from typing import Optional
import uuid

from app.core.config import Settings
from app.schemas.job import LogLevel, ProcessingLogEntry
from app.schemas.reconstruction import (
    AlignmentStatus,
    AssetRole,
    ReconstructionAssetRecord,
    ReconstructionConfig,
    ReconstructionMode,
    ReconstructionQualityReport,
    ReconstructionSessionResponse,
    ReferenceComparisonMetrics,
)
from app.services.generation.gltf_exporter import GLBExportError, export_and_validate_glb
from app.services.reconstruction.alignment_service import (
    AlignmentError,
    apply_transform_to_point_cloud,
    compare_with_reference_geometry,
    compute_similarity_transform,
)
from app.services.reconstruction.lidar_processor import (
    PointCloudProcessingError,
    inspect_point_cloud_file,
    load_and_process_point_cloud,
)
from app.services.reconstruction.photogrammetry_service import (
    PhotogrammetryError,
    inspect_image_exif,
    run_colmap_photogrammetry,
)
from app.services.reconstruction.surface_reconstructor import (
    SurfaceReconstructionError,
    reconstruct_surface_from_point_cloud,
)
from app.services.storage_service import StorageError, StorageService, sanitize_filename

ALLOWED_ROLE_EXTENSIONS: dict[AssetRole, set[str]] = {
    "point_cloud": {".las", ".laz", ".ply"},
    "image": {".jpg", ".jpeg", ".png"},
    "reference_geometry": {".ply", ".obj", ".glb", ".gltf", ".stl"},
}


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


class ReconstructionService:
    """Manages Phase 5 reconstruction sessions, RustFS asset persistence, and background processing."""

    def __init__(self) -> None:
        self._lock = Lock()
        self._sessions: dict[str, ReconstructionSessionResponse] = {}

    def clear(self) -> None:
        with self._lock:
            self._sessions.clear()

    def create_session(self, project_name: str, mode: ReconstructionMode) -> ReconstructionSessionResponse:
        now = _utc_now()
        sid = str(uuid.uuid4())
        session = ReconstructionSessionResponse(
            id=sid,
            project_name=project_name,
            mode=mode,
            status="queued",
            current_stage="Awaiting Input Assets",
            progress_percent=0,
            created_at=now,
            updated_at=now,
        )
        with self._lock:
            self._sessions[sid] = session
        return session

    def get_session(self, session_id: str) -> Optional[ReconstructionSessionResponse]:
        with self._lock:
            return self._sessions.get(session_id)

    def list_sessions(self) -> list[ReconstructionSessionResponse]:
        with self._lock:
            return sorted(self._sessions.values(), key=lambda s: s.created_at, reverse=True)

    def _append_log(
        self,
        session_id: str,
        stage: str,
        message: str,
        level: LogLevel = "info",
        progress: Optional[int] = None,
    ) -> None:
        with self._lock:
            s = self._sessions.get(session_id)
            if not s:
                return
            s.logs.append(
                ProcessingLogEntry(
                    timestamp=_utc_now(),
                    stage=stage,
                    level=level,
                    message=message,
                )
            )
            s.current_stage = stage
            if progress is not None:
                s.progress_percent = progress
            s.updated_at = _utc_now()

    def add_uploaded_asset(
        self,
        *,
        session_id: str,
        role: AssetRole,
        filename: str,
        data: bytes,
        content_type: str,
        settings: Settings,
        storage: Optional[StorageService] = None,
    ) -> ReconstructionAssetRecord:
        session = self.get_session(session_id)
        if not session:
            raise ValueError("Reconstruction session not found.")
        if not data:
            raise ValueError(f"Uploaded file '{filename}' is empty.")

        safe_name = sanitize_filename(filename)
        ext = Path(safe_name).suffix.lower()
        allowed = ALLOWED_ROLE_EXTENSIONS[role]
        if ext not in allowed:
            raise ValueError(
                f"Unsupported file extension '{ext}' for role '{role}'. Allowed: {', '.join(sorted(allowed))}"
            )

        store = storage or StorageService(settings)
        object_key = f"reconstruction/{session_id}/{role}/{safe_name}"

        # Inspect metadata inside an auto-cleaned temporary workspace
        meta_dict: dict = {}
        if role in {"point_cloud", "image"}:
            with store.temp_workspace(prefix="inspect_") as tmp_dir:
                tmp_file = tmp_dir / safe_name
                tmp_file.write_bytes(data)
                if role == "point_cloud":
                    pc_meta = inspect_point_cloud_file(tmp_file)
                    meta_dict = pc_meta.model_dump()
                else:
                    img_meta = inspect_image_exif(tmp_file)
                    meta_dict = img_meta.model_dump()

        # Persist strictly to RustFS (no permanent local copy)
        stored = store.upload_bytes(
            object_key=object_key,
            data=data,
            content_type=content_type or "application/octet-stream",
            resource_type=role,
            project_id=session_id,
            job_id=session_id,
        )

        record = ReconstructionAssetRecord(
            id=str(uuid.uuid4()),
            filename=safe_name,
            role=role,
            format=ext.lstrip("."),
            size_bytes=stored.size_bytes,
            bucket=stored.bucket,
            object_key=stored.object_key,
            sha256=stored.sha256,
            content_type=stored.content_type,
            storage_backend=stored.storage_backend,
            metadata=meta_dict,
            uploaded_at=_utc_now(),
        )
        with self._lock:
            s = self._sessions[session_id]
            s.assets.append(record)
            s.updated_at = _utc_now()
        self._append_log(
            session_id,
            "Asset Upload",
            f"Uploaded {safe_name} ({stored.size_bytes} bytes) to {stored.storage_backend}://{stored.bucket}/{stored.object_key}.",
        )
        return record

    def prepare_run(self, session_id: str, config: ReconstructionConfig) -> ReconstructionSessionResponse:
        with self._lock:
            s = self._sessions.get(session_id)
            if not s:
                raise ValueError("Reconstruction session not found.")
            has_pc = any(a.role == "point_cloud" for a in s.assets)
            has_imgs = len([a for a in s.assets if a.role == "image"]) >= 3
            has_ref = any(a.role == "reference_geometry" for a in s.assets)
            if s.mode == "lidar" and not (has_pc or has_ref):
                raise ValueError(
                    "Upload at least one point cloud (.las, .laz, .ply) OR a reference geometry (.glb, .obj, .ply)."
                )
            if s.mode == "photogrammetry" and not (has_imgs or has_ref):
                raise ValueError(
                    "Upload at least 3 overlapping images OR a reference geometry (.glb, .obj, .ply)."
                )
            s.config = config
            s.status = "running"
            s.current_stage = "Queued Reconstruction"
            s.progress_percent = 5
            s.error_message = None
            s.updated_at = _utc_now()
            return s

    def execute_reconstruction(
        self,
        session_id: str,
        settings: Settings,
        storage: Optional[StorageService] = None,
    ) -> ReconstructionSessionResponse:
        session = self.get_session(session_id)
        if not session:
            raise ValueError("Reconstruction session not found.")

        store = storage or StorageService(settings)
        config = session.config

        try:
            with store.temp_workspace(prefix="recon_") as tmp_dir:
                # Download required input assets from RustFS into temp workspace
                self._append_log(session_id, "Fetching Assets from RustFS", "Downloading input assets to temporary workspace.", progress=10)
                local_point_clouds: list[Path] = []
                local_images: list[Path] = []
                local_refs: list[Path] = []

                for asset in session.assets:
                    sub = tmp_dir / asset.role
                    sub.mkdir(parents=True, exist_ok=True)
                    dst = sub / asset.filename
                    raw_bytes = store.download_object(asset.object_key)
                    dst.write_bytes(raw_bytes)
                    if asset.role == "point_cloud":
                        local_point_clouds.append(dst)
                    elif asset.role == "image":
                        local_images.append(dst)
                    elif asset.role == "reference_geometry":
                        local_refs.append(dst)

                failed_or_skipped: list[str] = []
                known_limitations: list[str] = []
                trans_matrix: Optional[list[list[float]]] = None
                ref_metrics: Optional[ReferenceComparisonMetrics] = None

                use_ref_only = (
                    (session.mode == "lidar" and not local_point_clouds)
                    or (session.mode == "photogrammetry" and len(local_images) < 3)
                ) and bool(local_refs)

                if use_ref_only:
                    import trimesh
                    from app.services.generation.coordinate_service import LocalOrigin

                    ref_path = local_refs[0]
                    self._append_log(session_id, "Reference Model Ingestion", f"Loading {ref_path.name} directly as 3D model.", progress=45)
                    loaded = trimesh.load(str(ref_path), force="scene")
                    if isinstance(loaded, trimesh.Trimesh):
                        scene = trimesh.Scene([loaded])
                    elif isinstance(loaded, trimesh.Scene):
                        scene = loaded
                    else:
                        raise SurfaceReconstructionError(f"Unsupported reference 3D asset '{ref_path.name}'.")

                    geoms = [g for g in scene.geometry.values() if isinstance(g, trimesh.Trimesh)]
                    if not geoms:
                        raise SurfaceReconstructionError(f"Reference file '{ref_path.name}' contains no triangle meshes.")
                    v_count = int(sum(len(g.vertices) for g in geoms))
                    f_count = int(sum(len(g.faces) for g in geoms))
                    b = scene.bounds
                    b_min = [float(x) for x in b[0]] if b is not None else [0.0, 0.0, 0.0]
                    b_max = [float(x) for x in b[1]] if b is not None else [0.0, 0.0, 0.0]
                    center = [(b_min[i] + b_max[i]) * 0.5 for i in range(3)]
                    has_vcolors = any(
                        hasattr(g.visual, "vertex_colors") and g.visual.vertex_colors is not None
                        for g in geoms
                    )

                    self._append_log(session_id, "GLB Export & RustFS Upload", "Exporting and validating GLB model to RustFS.", progress=85)
                    glb_bytes, stored_glb, _ = export_and_validate_glb(
                        scene=scene,
                        storage=store,
                        generation_job_id=session_id,
                        project_id=session_id,
                    )
                    report = ReconstructionQualityReport(
                        mode=session.mode,
                        input_files=[a.filename for a in session.assets],
                        input_formats=sorted({a.format for a in session.assets}),
                        input_image_count=len(local_images),
                        registered_image_count=0,
                        imported_point_count=0,
                        valid_point_count=0,
                        downsampled_point_count=0,
                        filtered_point_count=0,
                        bounds_min=b_min,
                        bounds_max=b_max,
                        crs=config.target_crs,
                        unit="local_units",
                        classification_stats={},
                        classification_method=None,
                        surface_method=config.surface_method,
                        reconstructed_vertex_count=v_count,
                        reconstructed_face_count=f_count,
                        mesh_file_size_bytes=len(glb_bytes),
                        has_vertex_colors=has_vcolors,
                        texture_available=False,
                        alignment_status="unreferenced_local",
                        local_origin=LocalOrigin(x=center[0], y=center[1], z=center[2]),
                        transformation_matrix=None,
                        reference_comparison=None,
                        failed_or_skipped_stages=["point_cloud_or_colmap_skipped (loaded directly from uploaded reference geometry)"],
                        known_limitations=[
                            "Loaded directly from uploaded reference 3D geometry without point-cloud or photogrammetry reconstruction."
                        ],
                    )
                    model_url = f"/api/v1/reconstruction/sessions/{session_id}/model"
                    with self._lock:
                        s = self._sessions[session_id]
                        s.status = "completed"
                        s.current_stage = "Completed"
                        s.progress_percent = 100
                        s.model_url = model_url
                        s.glb_bucket = stored_glb.bucket
                        s.glb_object_key = stored_glb.object_key
                        s.glb_sha256 = stored_glb.sha256
                        s.quality_report = report
                        s.completed_at = _utc_now()
                        s.updated_at = _utc_now()
                    self._append_log(
                        session_id,
                        "Completed",
                        f"Loaded reference 3D model ({v_count} vertices, {f_count} faces, {len(glb_bytes)} bytes) -> {stored_glb.object_key}.",
                        progress=100,
                    )
                    return self._sessions[session_id]

                if session.mode == "lidar":
                    self._append_log(session_id, "Point Cloud Processing", f"Processing {local_point_clouds[0].name}...", progress=30)
                    proc = load_and_process_point_cloud(local_point_clouds[0], config)
                    pcd = proc.point_cloud
                    known_limitations.extend(proc.warnings)
                    alignment_status: AlignmentStatus = proc.alignment_status
                    local_origin = proc.local_origin
                    crs_str = proc.metadata.crs or config.target_crs
                    unit_str = proc.metadata.unit
                    imported_pts = proc.metadata.point_count
                    valid_pts = proc.metadata.valid_point_count
                    down_pts = proc.downsampled_point_count
                    filt_pts = proc.filtered_point_count
                    cls_stats = proc.classification_stats
                    cls_method = proc.classification_method
                    reg_images = 0
                    in_images = 0
                    bounds_min = proc.metadata.bounds_min
                    bounds_max = proc.metadata.bounds_max
                else:
                    def _on_pg_stage(stage: str, pct: int, msg: str) -> None:
                        self._append_log(session_id, stage, msg, progress=pct)

                    pg = run_colmap_photogrammetry(
                        image_paths=local_images,
                        workspace_dir=tmp_dir / "colmap_ws",
                        config=config,
                        on_stage=_on_pg_stage,
                    )
                    pcd = pg.point_cloud
                    failed_or_skipped.extend(pg.failed_or_skipped_stages)
                    known_limitations.extend(pg.known_limitations)
                    known_limitations.extend(pg.warnings)
                    alignment_status = "unreferenced_local"
                    local_origin = pg.local_origin
                    crs_str = None
                    unit_str = "local_units"
                    imported_pts = pg.point_count
                    valid_pts = pg.point_count
                    down_pts = pg.point_count
                    filt_pts = pg.point_count
                    cls_stats = {}
                    cls_method = None
                    reg_images = pg.registered_image_count
                    in_images = pg.input_image_count
                    bounds_min = pg.bounds_min
                    bounds_max = pg.bounds_max

                # Optional control-point alignment
                if len(config.control_points) >= 3:
                    self._append_log(session_id, "Coordinate Alignment", f"Applying 3D similarity transform from {len(config.control_points)} control points.", progress=68)
                    T = compute_similarity_transform(config.control_points, allow_scale=True)
                    pcd = apply_transform_to_point_cloud(pcd, T)
                    trans_matrix = T.tolist()
                    alignment_status = "control_point_aligned"
                    unit_str = "meters"
                elif config.control_points:
                    known_limitations.append(
                        f"Only {len(config.control_points)} control points supplied (need >= 3 for 3D alignment); kept local coordinates."
                    )

                # Optional reference geometry validation (Test C)
                if local_refs:
                    self._append_log(session_id, "Reference Validation", f"Comparing reconstructed geometry against {local_refs[0].name}.", progress=74)
                    ref_metrics = compare_with_reference_geometry(
                        reconstructed_pcd=pcd,
                        reference_path=local_refs[0],
                        unit=unit_str,
                    )

                # Surface reconstruction
                self._append_log(session_id, "Surface Reconstruction", f"Running {config.surface_method} surface reconstruction.", progress=82)
                surface = reconstruct_surface_from_point_cloud(pcd, config)
                known_limitations.extend(surface.warnings)

                # Export GLB to RustFS via Phase 3 exporter
                self._append_log(session_id, "GLB Export & RustFS Upload", "Exporting and validating GLB model to RustFS.", progress=92)
                glb_bytes, stored_glb, _ = export_and_validate_glb(
                    scene=surface.scene,
                    storage=store,
                    generation_job_id=session_id,
                    project_id=session_id,
                )

                report = ReconstructionQualityReport(
                    mode=session.mode,
                    input_files=[a.filename for a in session.assets],
                    input_formats=sorted({a.format for a in session.assets}),
                    input_image_count=in_images,
                    registered_image_count=reg_images,
                    imported_point_count=imported_pts,
                    valid_point_count=valid_pts,
                    downsampled_point_count=down_pts,
                    filtered_point_count=filt_pts,
                    bounds_min=bounds_min,
                    bounds_max=bounds_max,
                    crs=crs_str,
                    unit=unit_str,
                    classification_stats=cls_stats,
                    classification_method=cls_method,
                    surface_method=surface.method,
                    reconstructed_vertex_count=surface.vertex_count,
                    reconstructed_face_count=surface.face_count,
                    mesh_file_size_bytes=len(glb_bytes),
                    has_vertex_colors=surface.has_vertex_colors,
                    texture_available=False,
                    alignment_status=alignment_status,
                    local_origin=local_origin,
                    transformation_matrix=trans_matrix,
                    reference_comparison=ref_metrics,
                    failed_or_skipped_stages=failed_or_skipped,
                    known_limitations=known_limitations,
                )

                model_url = f"/api/v1/reconstruction/sessions/{session_id}/model"
                with self._lock:
                    s = self._sessions[session_id]
                    s.status = "completed"
                    s.current_stage = "Completed"
                    s.progress_percent = 100
                    s.model_url = model_url
                    s.glb_bucket = stored_glb.bucket
                    s.glb_object_key = stored_glb.object_key
                    s.glb_sha256 = stored_glb.sha256
                    s.quality_report = report
                    s.completed_at = _utc_now()
                    s.updated_at = _utc_now()

                self._append_log(
                    session_id,
                    "Completed",
                    f"Reconstructed {surface.vertex_count} vertices, {surface.face_count} faces ({len(glb_bytes)} bytes) -> {stored_glb.object_key}.",
                    progress=100,
                )
                return self._sessions[session_id]

        except (
            PointCloudProcessingError,
            PhotogrammetryError,
            SurfaceReconstructionError,
            AlignmentError,
            GLBExportError,
            StorageError,
            Exception,
        ) as exc:
            with self._lock:
                s = self._sessions[session_id]
                s.status = "failed"
                s.error_message = str(exc)
                s.updated_at = _utc_now()
            self._append_log(session_id, "Failed", str(exc), level="error")
            return self._sessions[session_id]


reconstruction_service = ReconstructionService()
