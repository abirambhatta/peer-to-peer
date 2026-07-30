"""Host lock routes — acquire, release, heartbeat, and status."""

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from server.database import get_db
from server.models import User
from server.auth import get_current_user
from server.services.lock_service import LockService
from server.schemas import LockStatusResponse, LockAcquireResponse
from server.websocket_manager import ws_manager
from shared.constants import WS_EVENT_LOCK_ACQUIRED, WS_EVENT_LOCK_RELEASED

router = APIRouter(prefix="/api/lock", tags=["Host Lock"])


@router.get("/{world_id}", response_model=LockStatusResponse)
def get_lock_status(
    world_id: str,
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
):
    """Get the current host lock status for a world."""
    return LockService.get_lock_status(db, world_id)


@router.post("/{world_id}/acquire", response_model=LockAcquireResponse)
async def acquire_lock(
    world_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Attempt to acquire the host lock."""
    result = LockService.acquire_lock(db, world_id, current_user.id)

    if result.get("success"):
        # Broadcast lock acquired event
        await ws_manager.broadcast_to_world(world_id, WS_EVENT_LOCK_ACQUIRED, {
            "user_id": current_user.id,
            "username": current_user.username,
        })

    return result


@router.post("/{world_id}/release", response_model=LockAcquireResponse)
async def release_lock(
    world_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Release the host lock."""
    result = LockService.release_lock(db, world_id, current_user.id)

    if result.get("success"):
        # Broadcast lock released event
        await ws_manager.broadcast_to_world(world_id, WS_EVENT_LOCK_RELEASED, {
            "user_id": current_user.id,
            "username": current_user.username,
        })

    return result


@router.post("/{world_id}/heartbeat")
def heartbeat(
    world_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Send a heartbeat to keep the lock alive."""
    return LockService.heartbeat(db, world_id, current_user.id)


@router.post("/{world_id}/force-release", response_model=LockAcquireResponse)
async def force_release_lock(
    world_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Force release the lock. Only world owner can do this."""
    result = LockService.force_release(db, world_id, current_user.id)

    if result.get("success"):
        await ws_manager.broadcast_to_world(world_id, WS_EVENT_LOCK_RELEASED, {
            "user_id": current_user.id,
            "username": current_user.username,
            "forced": True,
        })

    return result
