"""REST endpoints for Phase 5 Advanced 3D Reconstruction (LiDAR, Point Clouds & Photogrammetry)."""

from fastapi import APIRouter, BackgroundTasks, Depends, File, Form, HTTPException, Response, UploadFile, status

from app.core.config import Settings, get_settings
from app.schemas.reconstruction import (
    AssetRole,
    ReconstructionAssetRecord,
    ReconstructionConfig,
    ReconstructionSessionCreate,
    ReconstructionSessionResponse,
)
from app.services.reconstruction.reconstruction_service import reconstruction_service
from app.services.storage_service import StorageError, StorageService

router = APIRouter(prefix="/api/v1/reconstruction", tags=["reconstruction"])


@router.post("/sessions", response_model=ReconstructionSessionResponse, status_code=status.HTTP_201_CREATED)
def create_reconstruction_session(payload: ReconstructionSessionCreate) -> ReconstructionSessionResponse:
    return reconstruction_service.create_session(payload.project_name, payload.mode)


@router.get("/sessions", response_model=list[ReconstructionSessionResponse])
def list_reconstruction_sessions() -> list[ReconstructionSessionResponse]:
    return reconstruction_service.list_sessions()


@router.get("/sessions/{session_id}", response_model=ReconstructionSessionResponse)
def get_reconstruction_session(session_id: str) -> ReconstructionSessionResponse:
    session = reconstruction_service.get_session(session_id)
    if not session:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Reconstruction session not found.")
    return session


@router.post("/sessions/{session_id}/upload", response_model=list[ReconstructionAssetRecord])
async def upload_reconstruction_assets(
    session_id: str,
    role: AssetRole = Form(...),
    files: list[UploadFile] = File(...),
    settings: Settings = Depends(get_settings),
) -> list[ReconstructionAssetRecord]:
    if not files:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="No files provided.")

    uploaded: list[ReconstructionAssetRecord] = []
    for f in files:
        data = await f.read()
        if len(data) > settings.max_resource_file_bytes:
            raise HTTPException(
                status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
                detail=f"File '{f.filename}' exceeds maximum allowed size ({settings.max_resource_file_bytes} bytes).",
            )
        try:
            rec = reconstruction_service.add_uploaded_asset(
                session_id=session_id,
                role=role,
                filename=f.filename or "unnamed",
                data=data,
                content_type=f.content_type or "application/octet-stream",
                settings=settings,
            )
            uploaded.append(rec)
        except ValueError as exc:
            msg = str(exc)
            code = status.HTTP_404_NOT_FOUND if "not found" in msg.lower() else status.HTTP_400_BAD_REQUEST
            raise HTTPException(status_code=code, detail=msg) from exc
        except StorageError as exc:
            raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc)) from exc
        except Exception as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    return uploaded


@router.post(
    "/sessions/{session_id}/run",
    response_model=ReconstructionSessionResponse,
    status_code=status.HTTP_202_ACCEPTED,
)
def run_reconstruction(
    session_id: str,
    background_tasks: BackgroundTasks,
    config: ReconstructionConfig = ReconstructionConfig(),
    settings: Settings = Depends(get_settings),
) -> ReconstructionSessionResponse:
    try:
        session = reconstruction_service.prepare_run(session_id, config)
    except ValueError as exc:
        msg = str(exc)
        code = status.HTTP_404_NOT_FOUND if "not found" in msg.lower() else status.HTTP_400_BAD_REQUEST
        raise HTTPException(status_code=code, detail=msg) from exc

    background_tasks.add_task(reconstruction_service.execute_reconstruction, session_id, settings)
    return session


@router.get("/sessions/{session_id}/model")
def download_reconstructed_model(
    session_id: str,
    settings: Settings = Depends(get_settings),
) -> Response:
    session = reconstruction_service.get_session(session_id)
    if not session:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Reconstruction session not found.")
    if not session.glb_object_key:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Reconstructed GLB model not yet available.")

    store = StorageService(settings)
    try:
        data = store.download_object(session.glb_object_key)
    except StorageError as exc:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc)) from exc

    return Response(
        content=data,
        media_type="model/gltf-binary",
        headers={"Content-Disposition": f'inline; filename="{session_id}.glb"'},
    )
