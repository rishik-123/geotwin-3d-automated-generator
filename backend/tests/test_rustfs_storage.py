"""Mocked unit tests and real RustFS container integration tests for StorageService."""

import hashlib
import os
from pathlib import Path
from unittest.mock import MagicMock, patch
import uuid

from botocore.exceptions import ClientError
import httpx
import pytest

from app.core.config import Settings, get_settings
from app.services.storage_service import StorageError, StorageService, sanitize_filename, validate_object_key

RUN_REAL_RUSTFS = os.getenv("GEOTWIN_RUN_REAL_RUSTFS_TESTS", "0") == "1"


def test_path_traversal_and_filename_sanitization() -> None:
    with pytest.raises(StorageError):
        validate_object_key("../etc/passwd")
    with pytest.raises(StorageError):
        validate_object_key("/absolute/path")
    with pytest.raises(StorageError):
        validate_object_key("models/../../secret")
    assert sanitize_filename("../../evil file?.glb") == "evil_file_.glb"


def test_rustfs_failure_raises_storage_error_without_silent_local_save(tmp_path: Path) -> None:
    cfg = Settings(
        local_models_dir=str(tmp_path / "models"),
        local_temp_dir=str(tmp_path / "tmp"),
        s3_endpoint_url="http://127.0.0.1:9000",
        s3_access_key="bad-key",
        s3_secret_key="bad-secret",
        storage_primary_backend="rustfs",
        storage_allow_local_fallback=False,
    )
    mock_client = MagicMock()
    mock_client.head_bucket.side_effect = ClientError(
        {"Error": {"Code": "403", "Message": "Forbidden"}}, "HeadBucket"
    )
    with patch("app.services.storage_service.boto3.client", return_value=mock_client):
        storage = StorageService(cfg)
        with pytest.raises(StorageError):
            storage.save_glb("fail-job", b"glTF\x02\x00\x00\x00")
    assert not (tmp_path / "models" / "fail-job.glb").exists()


def test_temp_workspace_cleans_up_automatically(tmp_path: Path) -> None:
    cfg = Settings(local_temp_dir=str(tmp_path / "tmp"))
    storage = StorageService(cfg)
    created_dir = None
    with storage.temp_workspace("unit_") as ws:
        created_dir = ws
        (ws / "temp.glb").write_bytes(b"glTF")
        assert (ws / "temp.glb").exists()
    assert created_dir is not None and not created_dir.exists()


def test_credentials_never_exposed_in_storage_stats(tmp_path: Path) -> None:
    cfg = Settings(
        s3_access_key="SUPER_SECRET_ACCESS",
        s3_secret_key="SUPER_SECRET_VALUE",
        local_temp_dir=str(tmp_path / "tmp"),
    )
    mock_client = MagicMock()
    mock_paginator = MagicMock()
    mock_paginator.paginate.return_value = [{"Contents": [{"Key": "models/a/scene.glb", "Size": 100}]}]
    mock_client.get_paginator.return_value = mock_paginator
    with patch("app.services.storage_service.boto3.client", return_value=mock_client):
        stats = StorageService(cfg).get_storage_stats()
    serialized = str(stats)
    assert "SUPER_SECRET_ACCESS" not in serialized
    assert "SUPER_SECRET_VALUE" not in serialized
    assert stats["object_count"] == 1
    assert stats["total_bytes"] == 100


@pytest.mark.skipif(
    not RUN_REAL_RUSTFS,
    reason="Real RustFS test skipped by default; set GEOTWIN_RUN_REAL_RUSTFS_TESTS=1 to run.",
)
def test_real_rustfs_end_to_end_lifecycle(tmp_path: Path) -> None:
    get_settings.cache_clear()
    cfg = get_settings()
    cfg = cfg.model_copy(
        update={
            "local_models_dir": str(tmp_path / "models"),
            "local_resources_dir": str(tmp_path / "resources"),
            "local_temp_dir": str(tmp_path / "tmp"),
        }
    )
    storage = StorageService(cfg)
    bucket = storage.ensure_bucket()
    assert bucket == cfg.s3_bucket_name

    test_id = str(uuid.uuid4())
    # 1. Small GLB upload + verification + zero local permanent copy
    glb_payload = b"glTF\x02\x00\x00\x00" + os.urandom(2048)
    backend, key = storage.save_glb(test_id, glb_payload, project_id="rustfs-test")
    assert backend == "rustfs"
    assert storage.object_exists(key) is True
    assert not (tmp_path / "models" / f"{test_id}.glb").exists()

    fetched = storage.load_glb(test_id)
    assert fetched == glb_payload
    assert len(fetched) == len(glb_payload)

    # 2. Verify object is PRIVATE (unauthenticated HTTP GET must be denied)
    unauth_resp = httpx.get(f"{cfg.s3_endpoint_url}/{bucket}/{key}", timeout=5.0)
    assert unauth_resp.status_code in (401, 403)

    # 3. Large multipart upload (> 8 MB threshold)
    large_key = f"pointclouds/test/{test_id}_large.bin"
    large_bytes = b"LASF" + os.urandom(9 * 1024 * 1024)
    meta = storage.upload_bytes(
        object_key=large_key,
        data=large_bytes,
        content_type="application/octet-stream",
        resource_type="pointcloud_test",
    )
    assert meta.storage_backend == "rustfs"
    assert meta.size_bytes == len(large_bytes)
    assert meta.sha256 == hashlib.sha256(large_bytes).hexdigest()

    downloaded_large = storage.download_object(large_key)
    assert downloaded_large is not None
    assert len(downloaded_large) == len(large_bytes)
    assert hashlib.sha256(downloaded_large).hexdigest() == meta.sha256

    # 4. Cleanup test objects and verify deletion
    assert storage.delete_object(key) is True
    assert storage.delete_object(large_key) is True
    assert storage.object_exists(key) is False
    assert storage.object_exists(large_key) is False
