"""Backup service — manages backup listing and restoration."""

from sqlalchemy.orm import Session

from server.models import SaveVersion, User
from server.services.sync_service import SyncService


class BackupService:
    """High-level backup operations."""

    @staticmethod
    def list_backups(db: Session, world_id: str) -> list[dict]:
        """List all backups (save versions) for a world with uploader info."""
        versions = SyncService.list_versions(db, world_id)
        result = []
        for v in versions:
            user = db.query(User).filter(User.id == v.uploaded_by).first()
            result.append({
                "id": v.id,
                "version": v.version,
                "uploaded_by": v.uploaded_by,
                "uploaded_by_username": user.username if user else "Unknown",
                "file_hash": v.file_hash,
                "size_bytes": v.size_bytes,
                "is_latest": v.is_latest,
                "created_at": v.created_at,
            })
        return result

    @staticmethod
    def restore_backup(db: Session, world_id: str, version: int) -> dict:
        """Restore a specific backup version as the latest."""
        return SyncService.restore_version(db, world_id, version)

    @staticmethod
    def get_backup_count(db: Session, world_id: str) -> int:
        """Get the number of backups for a world."""
        return db.query(SaveVersion).filter(
            SaveVersion.world_id == world_id
        ).count()
