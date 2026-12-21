"""Safe migration of existing local Phase 3 GLBs and Phase 4 resources into RustFS."""

import mimetypes
from pathlib import Path

from pydantic import BaseModel, Field

from app.core.config import Settings
from app.services.storage_service import StorageService, sanitize_filename


class MigratedAssetEntry(BaseModel):
    local_path: str
    object_key: str
    size_bytes: int
    verified: bool
    detail: str


class MigrationReport(BaseModel):
    total_local_files_found: int = 0
    migrated_and_verified: int = 0
    failed: int = 0
    total_bytes_migrated: int = 0
    originals_preserved: bool = True
    entries: list[MigratedAssetEntry] = Field(default_factory=list)


def migrate_local_assets_to_rustfs(settings: Settings) -> MigrationReport:
    """
    Upload existing local GLB models and uploaded resources to RustFS,
    verify remote size == local size, and preserve original local files.
    """
    storage = StorageService(settings)
    storage.ensure_bucket()
    report = MigrationReport(originals_preserved=True)

    models_dir = Path(settings.local_models_dir)
    if models_dir.exists():
        for p in sorted(models_dir.glob("*.glb")):
            if not p.is_file():
                continue
            report.total_local_files_found += 1
            job_id = sanitize_filename(p.stem)
            key = f"models/{job_id}/scene.glb"
            size = p.stat().st_size
            try:
                meta = storage.upload_file(
                    object_key=key,
                    file_path=p,
                    content_type="model/gltf-binary",
                    original_filename=p.name,
                    resource_type="glb_model",
                    job_id=job_id,
                )
                head = storage.head_object(key)
                verified = bool(head and head["size_bytes"] == size)
                if verified:
                    report.migrated_and_verified += 1
                    report.total_bytes_migrated += size
                else:
                    report.failed += 1
                report.entries.append(
                    MigratedAssetEntry(
                        local_path=str(p),
                        object_key=meta.object_key,
                        size_bytes=size,
                        verified=verified,
                        detail="Verified in RustFS (original preserved)" if verified else "Size verification failed",
                    )
                )
            except Exception as exc:
                report.failed += 1
                report.entries.append(
                    MigratedAssetEntry(
                        local_path=str(p),
                        object_key=key,
                        size_bytes=size,
                        verified=False,
                        detail=f"Migration failed: {exc}",
                    )
                )

    resources_dir = Path(settings.local_resources_dir)
    if resources_dir.exists():
        for p in sorted(resources_dir.rglob("*")):
            if not p.is_file():
                continue
            report.total_local_files_found += 1
            rel = p.relative_to(resources_dir)
            parts = [sanitize_filename(part) for part in rel.parts]
            key = f"resources/{'/'.join(parts)}"
            size = p.stat().st_size
            ctype = mimetypes.guess_type(p.name)[0] or "application/octet-stream"
            try:
                meta = storage.upload_file(
                    object_key=key,
                    file_path=p,
                    content_type=ctype,
                    original_filename=p.name,
                    resource_type="migrated_resource",
                )
                head = storage.head_object(key)
                verified = bool(head and head["size_bytes"] == size)
                if verified:
                    report.migrated_and_verified += 1
                    report.total_bytes_migrated += size
                else:
                    report.failed += 1
                report.entries.append(
                    MigratedAssetEntry(
                        local_path=str(p),
                        object_key=meta.object_key,
                        size_bytes=size,
                        verified=verified,
                        detail="Verified in RustFS (original preserved)" if verified else "Size verification failed",
                    )
                )
            except Exception as exc:
                report.failed += 1
                report.entries.append(
                    MigratedAssetEntry(
                        local_path=str(p),
                        object_key=key,
                        size_bytes=size,
                        verified=False,
                        detail=f"Migration failed: {exc}",
                    )
                )

    return report
