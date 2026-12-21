"""Asset storage service supporting S3/MinIO with local filesystem fallback."""

import logging
from pathlib import Path
from typing import Optional

import boto3
from botocore.exceptions import BotoCoreError, ClientError

from app.core.config import Settings

logger = logging.getLogger(__name__)


class StorageService:
    """Stores and retrieves generated 3D GLB assets without exposing storage credentials."""

    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._local_dir = Path(settings.local_models_dir)
        self._local_dir.mkdir(parents=True, exist_ok=True)
        self._resources_dir = Path(settings.local_resources_dir)
        self._resources_dir.mkdir(parents=True, exist_ok=True)

    def _s3_configured(self) -> bool:
        return bool(self._settings.s3_endpoint_url and self._settings.s3_access_key and self._settings.s3_secret_key)

    def _get_s3_client(self):
        return boto3.client(
            "s3",
            endpoint_url=self._settings.s3_endpoint_url,
            aws_access_key_id=self._settings.s3_access_key,
            aws_secret_access_key=self._settings.s3_secret_key,
            region_name=self._settings.s3_region,
        )

    def save_glb(self, job_id: str, glb_bytes: bytes) -> tuple[str, str]:
        """Save GLB binary to S3/MinIO if configured & reachable, else local disk."""
        key = f"models/{job_id}/scene.glb"
        if self._s3_configured():
            try:
                client = self._get_s3_client()
                try:
                    client.head_bucket(Bucket=self._settings.s3_bucket_name)
                except ClientError:
                    client.create_bucket(Bucket=self._settings.s3_bucket_name)
                client.put_object(
                    Bucket=self._settings.s3_bucket_name,
                    Key=key,
                    Body=glb_bytes,
                    ContentType="model/gltf-binary",
                )
                return "s3", f"s3://{self._settings.s3_bucket_name}/{key}"
            except (BotoCoreError, ClientError, Exception) as exc:
                logger.warning("S3/MinIO upload failed, falling back to local storage: %s", exc)

        local_path = self._local_dir / f"{job_id}.glb"
        local_path.write_bytes(glb_bytes)
        return "local", str(local_path)

    def load_glb(self, job_id: str) -> Optional[bytes]:
        """Load GLB bytes for a job from local disk or S3/MinIO."""
        local_path = self._local_dir / f"{job_id}.glb"
        if local_path.exists():
            return local_path.read_bytes()

        if self._s3_configured():
            key = f"models/{job_id}/scene.glb"
            try:
                client = self._get_s3_client()
                obj = client.get_object(Bucket=self._settings.s3_bucket_name, Key=key)
                return obj["Body"].read()
            except (BotoCoreError, ClientError, Exception) as exc:
                logger.warning("Failed to fetch GLB from S3/MinIO for job %s: %s", job_id, exc)
                return None

    def save_resource_file(
        self,
        session_id: str,
        resource_id: str,
        filename: str,
        data: bytes,
        content_type: str = "application/octet-stream",
    ) -> tuple[str, str]:
        """Store an uploaded resource file in S3/MinIO or local disk without exposing credentials."""
        safe_name = Path(filename).name
        key = f"resources/{session_id}/{resource_id}_{safe_name}"
        if self._s3_configured():
            try:
                client = self._get_s3_client()
                try:
                    client.head_bucket(Bucket=self._settings.s3_bucket_name)
                except ClientError:
                    client.create_bucket(Bucket=self._settings.s3_bucket_name)
                client.put_object(
                    Bucket=self._settings.s3_bucket_name,
                    Key=key,
                    Body=data,
                    ContentType=content_type,
                )
                return "s3", f"s3://{self._settings.s3_bucket_name}/{key}"
            except (BotoCoreError, ClientError, Exception) as exc:
                logger.warning("S3 resource upload failed, falling back to local storage: %s", exc)

        session_dir = self._resources_dir / session_id
        session_dir.mkdir(parents=True, exist_ok=True)
        local_path = session_dir / f"{resource_id}_{safe_name}"
        local_path.write_bytes(data)
        return "local", str(local_path)

    def load_resource_file(self, session_id: str, resource_id: str, filename: str) -> Optional[bytes]:
        """Retrieve an uploaded resource file from local disk or S3/MinIO."""
        safe_name = Path(filename).name
        local_path = self._resources_dir / session_id / f"{resource_id}_{safe_name}"
        if local_path.exists():
            return local_path.read_bytes()

        if self._s3_configured():
            key = f"resources/{session_id}/{resource_id}_{safe_name}"
            try:
                client = self._get_s3_client()
                obj = client.get_object(Bucket=self._settings.s3_bucket_name, Key=key)
                return obj["Body"].read()
            except (BotoCoreError, ClientError, Exception) as exc:
                logger.warning("Failed to fetch resource from S3/MinIO: %s", exc)
                return None

        return None

        return None

    def save_resource_file(
        self,
        session_id: str,
        resource_id: str,
        filename: str,
        data: bytes,
        content_type: str = "application/octet-stream",
    ) -> tuple[str, str]:
        """Store an uploaded resource file in S3/MinIO or local disk without exposing credentials."""
        safe_name = Path(filename).name
        key = f"resources/{session_id}/{resource_id}_{safe_name}"
        if self._s3_configured():
            try:
                client = self._get_s3_client()
                try:
                    client.head_bucket(Bucket=self._settings.s3_bucket_name)
                except ClientError:
                    client.create_bucket(Bucket=self._settings.s3_bucket_name)
                client.put_object(
                    Bucket=self._settings.s3_bucket_name,
                    Key=key,
                    Body=data,
                    ContentType=content_type,
                )
                return "s3", f"s3://{self._settings.s3_bucket_name}/{key}"
            except (BotoCoreError, ClientError, Exception) as exc:
                logger.warning("S3 resource upload failed, falling back to local storage: %s", exc)

        session_dir = self._resources_dir / session_id
        session_dir.mkdir(parents=True, exist_ok=True)
        local_path = session_dir / f"{resource_id}_{safe_name}"
        local_path.write_bytes(data)
        return "local", str(local_path)

    def load_resource_file(self, session_id: str, resource_id: str, filename: str) -> Optional[bytes]:
        """Retrieve an uploaded resource file from local disk or S3/MinIO."""
        safe_name = Path(filename).name
        local_path = self._resources_dir / session_id / f"{resource_id}_{safe_name}"
        if local_path.exists():
            return local_path.read_bytes()

        if self._s3_configured():
            key = f"resources/{session_id}/{resource_id}_{safe_name}"
            try:
                client = self._get_s3_client()
                obj = client.get_object(Bucket=self._settings.s3_bucket_name, Key=key)
                return obj["Body"].read()
            except (BotoCoreError, ClientError, Exception) as exc:
                logger.warning("Failed to fetch resource from S3/MinIO: %s", exc)
                return None

        return None
