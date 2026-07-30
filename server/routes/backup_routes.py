"""Backup routes — list and restore backups."""

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from server.database import get_db
from server.models import User
from server.auth import get_current_user
from server.services.backup_service import BackupService
from server.websocket_manager import ws_manager
from shared.constants import WS_EVENT_BACKUP_RESTORED

router = APIRouter(prefix="/api/backups", tags=["Backups"])


@router.get("/{world_id}")
def list_backups(
    world_id: str,
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
):
    """List all backups for a world."""
    return BackupService.list_backups(db, world_id)


@router.post("/{world_id}/restore/{version}")
async def restore_backup(
    world_id: str,
    version: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Restore a specific backup version as the latest."""
    result = BackupService.restore_backup(db, world_id, version)

    if not result.get("success"):
        raise HTTPException(status_code=400, detail=result.get("message"))

    await ws_manager.broadcast_to_world(world_id, WS_EVENT_BACKUP_RESTORED, {
        "user_id": current_user.id,
        "username": current_user.username,
        "version": version,
    })

    return result


@router.get("/{world_id}/count")
def get_backup_count(
    world_id: str,
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
):
    """Get the number of backups for a world."""
    return {"count": BackupService.get_backup_count(db, world_id)}
