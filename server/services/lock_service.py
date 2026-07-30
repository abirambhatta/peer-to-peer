"""Host lock service — ensures only one player can host at a time."""

from datetime import datetime, timezone

from sqlalchemy.orm import Session

from server.models import HostLock, World, WorldMember, User
from shared.constants import HEARTBEAT_TIMEOUT_SECONDS


class LockService:
    """Manages host locks for worlds."""

    @staticmethod
    def get_lock_status(db: Session, world_id: str) -> dict:
        """Get the current lock status for a world."""
        lock = db.query(HostLock).filter(HostLock.world_id == world_id).first()

        if not lock:
            return {
                "is_locked": False,
                "world_id": world_id,
                "host_user_id": None,
                "host_username": None,
                "acquired_at": None,
                "heartbeat_at": None,
            }

        # Check if the lock is stale (heartbeat timeout)
        if LockService._is_lock_stale(lock):
            db.delete(lock)
            db.commit()
            return {
                "is_locked": False,
                "world_id": world_id,
                "host_user_id": None,
                "host_username": None,
                "acquired_at": None,
                "heartbeat_at": None,
            }

        user = db.query(User).filter(User.id == lock.user_id).first()
        return {
            "is_locked": True,
            "world_id": world_id,
            "host_user_id": lock.user_id,
            "host_username": user.username if user else "Unknown",
            "acquired_at": lock.acquired_at,
            "heartbeat_at": lock.heartbeat_at,
        }

    @staticmethod
    def acquire_lock(db: Session, world_id: str, user_id: str) -> dict:
        """
        Attempt to acquire the host lock for a world.
        Uses SQLite's transaction isolation for atomicity.
        """
        # Verify world exists
        world = db.query(World).filter(World.id == world_id).first()
        if not world:
            return {"success": False, "message": "World not found"}

        # Verify user is a member
        member = db.query(WorldMember).filter(
            WorldMember.world_id == world_id,
            WorldMember.user_id == user_id,
        ).first()
        if not member:
            return {"success": False, "message": "You are not a member of this world"}

        # Check existing lock
        existing_lock = db.query(HostLock).filter(
            HostLock.world_id == world_id
        ).first()

        if existing_lock:
            # If stale, remove it
            if LockService._is_lock_stale(existing_lock):
                db.delete(existing_lock)
                db.flush()
            else:
                # Lock is active — someone else is hosting
                host_user = db.query(User).filter(
                    User.id == existing_lock.user_id
                ).first()
                host_name = host_user.username if host_user else "Unknown"

                if existing_lock.user_id == user_id:
                    return {
                        "success": False,
                        "message": "You are already hosting this world",
                    }

                return {
                    "success": False,
                    "message": f"This world is currently being hosted by {host_name}",
                }

        # Create new lock
        now = datetime.now(timezone.utc)
        new_lock = HostLock(
            world_id=world_id,
            user_id=user_id,
            acquired_at=now,
            heartbeat_at=now,
        )
        db.add(new_lock)
        db.commit()
        db.refresh(new_lock)

        user = db.query(User).filter(User.id == user_id).first()
        return {
            "success": True,
            "message": "Lock acquired successfully",
            "lock": {
                "is_locked": True,
                "world_id": world_id,
                "host_user_id": user_id,
                "host_username": user.username if user else "Unknown",
                "acquired_at": new_lock.acquired_at,
                "heartbeat_at": new_lock.heartbeat_at,
            },
        }

    @staticmethod
    def release_lock(db: Session, world_id: str, user_id: str) -> dict:
        """Release the host lock. Only the lock holder can release."""
        lock = db.query(HostLock).filter(
            HostLock.world_id == world_id
        ).first()

        if not lock:
            return {"success": True, "message": "No lock to release"}

        if lock.user_id != user_id:
            # Check if the requesting user is the world owner (can force release)
            member = db.query(WorldMember).filter(
                WorldMember.world_id == world_id,
                WorldMember.user_id == user_id,
                WorldMember.role == "owner",
            ).first()

            if not member:
                return {
                    "success": False,
                    "message": "Only the current host or world owner can release the lock",
                }

        db.delete(lock)
        db.commit()
        return {"success": True, "message": "Lock released successfully"}

    @staticmethod
    def heartbeat(db: Session, world_id: str, user_id: str) -> dict:
        """Update the heartbeat timestamp. Only the lock holder can heartbeat."""
        lock = db.query(HostLock).filter(
            HostLock.world_id == world_id,
            HostLock.user_id == user_id,
        ).first()

        if not lock:
            return {"success": False, "message": "You do not hold the lock"}

        lock.heartbeat_at = datetime.now(timezone.utc)
        db.commit()
        return {"success": True, "message": "Heartbeat updated"}

    @staticmethod
    def force_release(db: Session, world_id: str, user_id: str) -> dict:
        """Force release a lock. Only the world owner can do this."""
        member = db.query(WorldMember).filter(
            WorldMember.world_id == world_id,
            WorldMember.user_id == user_id,
            WorldMember.role == "owner",
        ).first()

        if not member:
            return {"success": False, "message": "Only the world owner can force release"}

        lock = db.query(HostLock).filter(HostLock.world_id == world_id).first()
        if not lock:
            return {"success": True, "message": "No lock to release"}

        db.delete(lock)
        db.commit()
        return {"success": True, "message": "Lock force-released successfully"}

    @staticmethod
    def _is_lock_stale(lock: HostLock) -> bool:
        """Check if a lock's heartbeat has timed out."""
        if not lock.heartbeat_at:
            return True
        now = datetime.now(timezone.utc)
        # Handle naive datetimes from SQLite
        heartbeat = lock.heartbeat_at
        if heartbeat.tzinfo is None:
            heartbeat = heartbeat.replace(tzinfo=timezone.utc)
        elapsed = (now - heartbeat).total_seconds()
        return elapsed > HEARTBEAT_TIMEOUT_SECONDS
