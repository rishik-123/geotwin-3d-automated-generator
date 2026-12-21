"""Primary S3-compatible object storage service (RustFS) with streaming, verification, and temp cleanup."""

from contextlib import contextmanager
from datetime import datetime, timezone
import hashlib
import io
import logging
from pathlib import Path
import re
import tempfile
from typing import Iterator, Optional

import boto3
from boto3.s3.transfer import TransferConfig
from botocore.config import Config
from botocore.exceptions import BotoCoreError, ClientError
from pydantic import BaseModel

from app.core.config import Settings

logger = logging.getLogger(__name__)

_SAFE_PART_RE = re.compile(r"[^A-Za-z0-9._-]+")


class StorageError(RuntimeError):
    """Raised when primary object storage (RustFS) fails or is misconfigured."""


class StoredObjectMetadata(BaseModel):
    bucket: str
    object_key: str
    storage_backend: str
    size_bytes: int
    content_type: str
    sha256: str
    etag: Optional[str] = None
    original_filename: Optional[str] = None
    resource_type: Optional[str] = None
    project_id: Optional[str] = None
    job_id: Optional[str] = None
    uploaded_at: datetime


def sanitize_filename(filename: str) -> str:
    """Prevent path traversal and strip unsafe characters from filenames."""
    base = Path(filename).name
    cleaned = _SAFE_PART_RE.sub("_", base).strip("._")
    if not cleaned:
        raise StorageError("Invalid filename after sanitization.")
    return cleaned


def validate_object_key(object_key: str) -> str:
    """Validate an S3 object key to prevent path traversal or malformed keys."""
    if not object_key or object_key.startswith("/") or ".." in object_key.split("/") or "\x00" in object_key:
        raise StorageError(f"Unsafe or invalid object key: '{object_key}'")
    return object_key


class StorageService:
    """
    Primary S3-compatible storage service targeting RustFS.
    Supports streaming/multipart uploads, integrity verification, and temporary workspace cleanup.
    """

    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._local_models_dir = Path(settings.local_models_dir)
        self._local_resources_dir = Path(settings.local_resources_dir)
        self._temp_root = Path(settings.local_temp_dir)
        self._transfer_config = TransferConfig(
            multipart_threshold=settings.s3_multipart_threshold_bytes,
            multipart_chunksize=8 * 1024 * 1024,
            max_concurrency=4,
            use_threads=True,
        )

    def _s3_configured(self) -> bool:
        return bool(self._settings.s3_endpoint_url and self._settings.s3_access_key and self._settings.s3_secret_key)

    def _use_rustfs(self) -> bool:
        return self._settings.storage_primary_backend.lower() in ("rustfs", "s3", "minio")

    def _get_s3_client(self):
        if not self._s3_configured():
            raise StorageError("RustFS/S3 credentials are not configured in backend environment.")
        cfg = Config(
            signature_version="s3v4",
            s3={"addressing_style": self._settings.s3_addressing_style},
            retries={"max_attempts": 3, "mode": "standard"},
            connect_timeout=5,
            read_timeout=30,
        )
        return boto3.client(
            "s3",
            endpoint_url=self._settings.s3_endpoint_url,
            aws_access_key_id=self._settings.s3_access_key,
            aws_secret_access_key=self._settings.s3_secret_key,
            region_name=self._settings.s3_region,
            config=cfg,
        )

    def ensure_bucket(self) -> str:
        """Verify or create the private target bucket in RustFS."""
        client = self._get_s3_client()
        bucket = self._settings.s3_bucket_name
        try:
            client.head_bucket(Bucket=bucket)
        except ClientError as exc:
            code = str((exc.response or {}).get("Error", {}).get("Code", ""))
            if code in ("404", "NoSuchBucket", "NotFound"):
                client.create_bucket(Bucket=bucket)
            else:
                raise StorageError(f"Bucket check failed for '{bucket}': {exc}") from exc
        return bucket

    @contextmanager
    def temp_workspace(self, prefix: str = "geotwin_") -> Iterator[Path]:
        """Provide an isolated temporary directory that is always cleaned up after processing."""
        self._temp_root.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(prefix=prefix, dir=str(self._temp_root)) as tmp:
            yield Path(tmp)

    def upload_bytes(
        self,
        *,
        object_key: str,
        data: bytes,
        content_type: str = "application/octet-stream",
        original_filename: Optional[str] = None,
        resource_type: Optional[str] = None,
        project_id: Optional[str] = None,
        job_id: Optional[str] = None,
    ) -> StoredObjectMetadata:
        """Upload bytes to RustFS (using multipart streaming for large payloads) and verify object size."""
        key = validate_object_key(object_key)
        sha256 = hashlib.sha256(data).hexdigest()
        size_bytes = len(data)
        now = datetime.now(timezone.utc)

        if self._use_rustfs():
            try:
                client = self._get_s3_client()
                bucket = self.ensure_bucket()
                extra_args = {
                    "ContentType": content_type,
                    "ACL": "private",
                    "Metadata": {
                        "sha256": sha256,
                        **({"original_filename": sanitize_filename(original_filename)} if original_filename else {}),
                        **({"resource_type": resource_type} if resource_type else {}),
                        **({"project_id": project_id} if project_id else {}),
                        **({"job_id": job_id} if job_id else {}),
                    },
                }
                client.upload_fileobj(
                    io.BytesIO(data),
                    bucket,
                    key,
                    ExtraArgs=extra_args,
                    Config=self._transfer_config,
                )
                head = client.head_object(Bucket=bucket, Key=key)
                remote_size = int(head.get("ContentLength", -1))
                if remote_size != size_bytes:
                    raise StorageError(
                        f"RustFS verification mismatch for '{key}': expected {size_bytes} bytes, got {remote_size}."
                    )
                return StoredObjectMetadata(
                    bucket=bucket,
                    object_key=key,
                    storage_backend="rustfs",
                    size_bytes=size_bytes,
                    content_type=content_type,
                    sha256=sha256,
                    etag=str(head.get("ETag", "")).strip('"') or None,
                    original_filename=original_filename,
                    resource_type=resource_type,
                    project_id=project_id,
                    job_id=job_id,
                    uploaded_at=now,
                )
            except (BotoCoreError, ClientError, StorageError) as exc:
                if not self._settings.storage_allow_local_fallback:
                    raise StorageError(f"RustFS upload failed for '{key}': {exc}") from exc
                logger.warning("RustFS upload failed; explicit local fallback enabled: %s", exc)

        if not self._settings.storage_allow_local_fallback and self._use_rustfs():
            raise StorageError("RustFS is primary storage and local fallback is disabled.")

        # Explicit local fallback (e.g. offline tests or explicitly enabled)
        target = self._resolve_local_fallback_path(key)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
        return StoredObjectMetadata(
            bucket="local",
            object_key=key,
            storage_backend="local",
            size_bytes=size_bytes,
            content_type=content_type,
            sha256=sha256,
            original_filename=original_filename,
            resource_type=resource_type,
            project_id=project_id,
            job_id=job_id,
            uploaded_at=now,
        )

    def upload_file(
        self,
        *,
        object_key: str,
        file_path: Path,
        content_type: str = "application/octet-stream",
        original_filename: Optional[str] = None,
        resource_type: Optional[str] = None,
        project_id: Optional[str] = None,
        job_id: Optional[str] = None,
    ) -> StoredObjectMetadata:
        """Stream a file from disk to RustFS (with multipart support) and verify size."""
        key = validate_object_key(object_key)
        if not file_path.exists():
            raise StorageError(f"Source file does not exist: {file_path}")

        size_bytes = file_path.stat().st_size
        h = hashlib.sha256()
        with file_path.open("rb") as f:
            for chunk in iter(lambda: f.read(1024 * 1024), b""):
                h.update(chunk)
        sha256 = h.hexdigest()
        now = datetime.now(timezone.utc)

        if self._use_rustfs():
            try:
                client = self._get_s3_client()
                bucket = self.ensure_bucket()
                extra_args = {
                    "ContentType": content_type,
                    "ACL": "private",
                    "Metadata": {
                        "sha256": sha256,
                        **({"original_filename": sanitize_filename(original_filename)} if original_filename else {}),
                        **({"resource_type": resource_type} if resource_type else {}),
                    },
                }
                with file_path.open("rb") as f:
                    client.upload_fileobj(f, bucket, key, ExtraArgs=extra_args, Config=self._transfer_config)
                head = client.head_object(Bucket=bucket, Key=key)
                remote_size = int(head.get("ContentLength", -1))
                if remote_size != size_bytes:
                    raise StorageError(f"Size mismatch after upload: {remote_size} != {size_bytes}")
                return StoredObjectMetadata(
                    bucket=bucket,
                    object_key=key,
                    storage_backend="rustfs",
                    size_bytes=size_bytes,
                    content_type=content_type,
                    sha256=sha256,
                    etag=str(head.get("ETag", "")).strip('"') or None,
                    original_filename=original_filename,
                    resource_type=resource_type,
                    project_id=project_id,
                    job_id=job_id,
                    uploaded_at=now,
                )
            except (BotoCoreError, ClientError, StorageError) as exc:
                if not self._settings.storage_allow_local_fallback:
                    raise StorageError(f"RustFS file upload failed for '{key}': {exc}") from exc
                logger.warning("RustFS file upload failed; explicit local fallback enabled: %s", exc)

        target = self._resolve_local_fallback_path(key)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(file_path.read_bytes())
        return StoredObjectMetadata(
            bucket="local",
            object_key=key,
            storage_backend="local",
            size_bytes=size_bytes,
            content_type=content_type,
            sha256=sha256,
            original_filename=original_filename,
            resource_type=resource_type,
            project_id=project_id,
            job_id=job_id,
            uploaded_at=now,
        )

    def download_object(self, object_key: str) -> Optional[bytes]:
        """Download object bytes from RustFS (or legacy local path if fallback/migrating)."""
        key = validate_object_key(object_key)
        if self._use_rustfs() and self._s3_configured():
            try:
                client = self._get_s3_client()
                obj = client.get_object(Bucket=self._settings.s3_bucket_name, Key=key)
                return obj["Body"].read()
            except ClientError as exc:
                code = str((exc.response or {}).get("Error", {}).get("Code", ""))
                if code not in ("NoSuchKey", "404", "NotFound"):
                    logger.warning("RustFS get_object error for '%s': %s", key, exc)
            except BotoCoreError as exc:
                logger.warning("RustFS connection error on get_object '%s': %s", key, exc)

        local_path = self._resolve_local_fallback_path(key)
        if local_path.exists():
            return local_path.read_bytes()
        return None

    def object_exists(self, object_key: str) -> bool:
        key = validate_object_key(object_key)
        if self._use_rustfs() and self._s3_configured():
            try:
                client = self._get_s3_client()
                client.head_object(Bucket=self._settings.s3_bucket_name, Key=key)
                return True
            except ClientError:
                return False
        return self._resolve_local_fallback_path(key).exists()

    def head_object(self, object_key: str) -> Optional[dict]:
        key = validate_object_key(object_key)
        if self._use_rustfs() and self._s3_configured():
            try:
                client = self._get_s3_client()
                head = client.head_object(Bucket=self._settings.s3_bucket_name, Key=key)
                return {
                    "object_key": key,
                    "size_bytes": int(head.get("ContentLength", 0)),
                    "content_type": head.get("ContentType"),
                    "etag": str(head.get("ETag", "")).strip('"'),
                    "metadata": head.get("Metadata", {}),
                }
            except ClientError:
                return None
        return None

    def delete_object(self, object_key: str) -> bool:
        key = validate_object_key(object_key)
        deleted = False
        if self._use_rustfs() and self._s3_configured():
            try:
                client = self._get_s3_client()
                client.delete_object(Bucket=self._settings.s3_bucket_name, Key=key)
                deleted = True
            except (BotoCoreError, ClientError) as exc:
                raise StorageError(f"Failed to delete '{key}' from RustFS: {exc}") from exc
        local_path = self._resolve_local_fallback_path(key)
        if local_path.exists():
            local_path.unlink()
            deleted = True
        return deleted

    def list_objects(self, prefix: str = "") -> list[dict]:
        if prefix:
            validate_object_key(prefix.rstrip("/") or "a")
        if self._use_rustfs() and self._s3_configured():
            client = self._get_s3_client()
            bucket = self.ensure_bucket()
            paginator = client.get_paginator("list_objects_v2")
            items: list[dict] = []
            for page in paginator.paginate(Bucket=bucket, Prefix=prefix):
                for obj in page.get("Contents", []):
                    items.append(
                        {
                            "object_key": obj["Key"],
                            "size_bytes": int(obj["Size"]),
                            "last_modified": obj["LastModified"].isoformat() if obj.get("LastModified") else None,
                        }
                    )
            return items
        return []

    def get_storage_stats(self) -> dict:
        """Return bucket object count and total stored bytes without exposing credentials."""
        if self._use_rustfs() and self._s3_configured():
            try:
                objs = self.list_objects()
                total_bytes = sum(o["size_bytes"] for o in objs)
                models_count = sum(1 for o in objs if o["object_key"].startswith("models/"))
                resources_count = sum(1 for o in objs if o["object_key"].startswith("resources/"))
                return {
                    "backend": "rustfs",
                    "bucket": self._settings.s3_bucket_name,
                    "status": "ok",
                    "object_count": len(objs),
                    "models_count": models_count,
                    "resources_count": resources_count,
                    "total_bytes": total_bytes,
                }
            except Exception as exc:
                return {
                    "backend": "rustfs",
                    "bucket": self._settings.s3_bucket_name,
                    "status": "unavailable",
                    "detail": str(exc),
                }
        return {"backend": "local", "bucket": "local", "status": "ok"}

    def generate_presigned_url(self, object_key: str, expires_seconds: int = 300) -> str:
        """Generate a short-lived presigned GET URL (max 1 hour) when explicitly required."""
        key = validate_object_key(object_key)
        ttl = min(max(expires_seconds, 30), 3600)
        client = self._get_s3_client()
        return client.generate_presigned_url(
            "get_object",
            Params={"Bucket": self._settings.s3_bucket_name, "Key": key},
            ExpiresIn=ttl,
        )

    # --- Domain convenience methods (Phase 3 & Phase 4) ---

    def save_glb(self, job_id: str, glb_bytes: bytes, project_id: Optional[str] = None) -> tuple[str, str]:
        """Store validated GLB in RustFS (no permanent local duplicate). Returns (backend, object_key)."""
        meta = self.upload_bytes(
            object_key=f"models/{sanitize_filename(job_id)}/scene.glb",
            data=glb_bytes,
            content_type="model/gltf-binary",
            original_filename=f"{job_id}.glb",
            resource_type="glb_model",
            project_id=project_id,
            job_id=job_id,
        )
        return meta.storage_backend, meta.object_key

    def load_glb(self, job_id: str) -> Optional[bytes]:
        return self.download_object(f"models/{sanitize_filename(job_id)}/scene.glb")

    def save_resource_file(
        self,
        session_id: str,
        resource_id: str,
        filename: str,
        data: bytes,
        content_type: str = "application/octet-stream",
        resource_type: Optional[str] = None,
    ) -> StoredObjectMetadata:
        safe_name = sanitize_filename(filename)
        key = f"resources/{sanitize_filename(session_id)}/{sanitize_filename(resource_id)}_{safe_name}"
        return self.upload_bytes(
            object_key=key,
            data=data,
            content_type=content_type,
            original_filename=safe_name,
            resource_type=resource_type,
            project_id=session_id,
        )

    def load_resource_file(self, session_id: str, resource_id: str, filename: str) -> Optional[bytes]:
        safe_name = sanitize_filename(filename)
        key = f"resources/{sanitize_filename(session_id)}/{sanitize_filename(resource_id)}_{safe_name}"
        return self.download_object(key)

    def _resolve_local_fallback_path(self, key: str) -> Path:
        if key.startswith("models/") and key.endswith("/scene.glb"):
            job_id = key.split("/")[1]
            return self._local_models_dir / f"{job_id}.glb"
        if key.startswith("resources/"):
            parts = key.split("/", 2)
            if len(parts) == 3:
                return self._local_resources_dir / parts[1] / parts[2]
        return self._temp_root / key
