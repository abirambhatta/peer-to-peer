"""Save synchronization routes — upload and download save files."""

from fastapi import APIRouter, Depends, HTTPException, UploadFile, File
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from server.database import get_db
from server.models import User
from server.auth import get_current_user
from server.services.sync_service import SyncService
from server.schemas import UploadResponse, SaveVersionResponse
from server.websocket_manager import ws_manager
from server.config import config
from shared.constants import WS_EVENT_SAVE_UPLOADED

router = APIRouter(prefix="/api/sync", tags=["Save Sync"])


@router.post("/{world_id}/upload", response_model=UploadResponse)
async def upload_save(
    world_id: str,
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Upload a save file (zipped). Creates a new version."""
    # Read file content
    content = await file.read()

    if len(content) > config.MAX_UPLOAD_SIZE:
        raise HTTPException(
            status_code=413,
            detail=f"File too large. Max size: {config.MAX_UPLOAD_SIZE // (1024*1024)} MB",
        )

    if len(content) == 0:
        raise HTTPException(status_code=400, detail="Empty file")

    result = SyncService.save_upload(
        db, world_id, current_user.id, content, file.filename or "save.zip"
    )

    if result.get("success"):
        await ws_manager.broadcast_to_world(world_id, WS_EVENT_SAVE_UPLOADED, {
            "user_id": current_user.id,
            "username": current_user.username,
            "version": result.get("version"),
        })

    return result


from fastapi.responses import FileResponse, RedirectResponse

@router.get("/{world_id}/download")
def download_save(
    world_id: str,
    version: int = None,
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
):
    """Download the latest (or specific version) save file."""
    result = SyncService.get_download_url_or_path(db, world_id, version)

    if result.get("type") == "error":
        raise HTTPException(
            status_code=404,
            detail=result.get("message", "Not found"),
        )
        
    if result.get("type") == "url":
        # Redirect the client directly to the Supabase Storage bucket download
        return RedirectResponse(url=result["url"])

    # Fallback for local files
    return FileResponse(
        path=result["path"],
        media_type="application/zip",
        filename=f"save_v{version or 'latest'}.zip",
    )


@router.get("/{world_id}/versions", response_model=list[SaveVersionResponse])
def list_versions(
    world_id: str,
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
):
    """List all save versions for a world."""
    versions = SyncService.list_versions(db, world_id)
    result = []
    for v in versions:
        user = db.query(User).filter(User.id == v.uploaded_by).first()
        result.append({
            "id": v.id,
            "world_id": v.world_id,
            "uploaded_by": v.uploaded_by,
            "uploaded_by_username": user.username if user else "Unknown",
            "version": v.version,
            "file_hash": v.file_hash,
            "size_bytes": v.size_bytes,
            "is_latest": v.is_latest,
            "created_at": v.created_at,
        })
    return result


@router.get("/{world_id}/latest", response_model=SaveVersionResponse)
def get_latest_version(
    world_id: str,
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
):
    """Get metadata of the latest save version."""
    latest = SyncService.get_latest_version(db, world_id)
    if not latest:
        raise HTTPException(status_code=404, detail="No saves found for this world")

    user = db.query(User).filter(User.id == latest.uploaded_by).first()
    return {
        "id": latest.id,
        "world_id": latest.world_id,
        "uploaded_by": latest.uploaded_by,
        "uploaded_by_username": user.username if user else "Unknown",
        "version": latest.version,
        "file_hash": latest.file_hash,
        "size_bytes": latest.size_bytes,
        "is_latest": latest.is_latest,
        "created_at": latest.created_at,
    }
