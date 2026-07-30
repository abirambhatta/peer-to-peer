"""Save synchronization service — manages save file uploads, downloads, and versioning."""

import hashlib
import os
import shutil
import tempfile
from typing import Optional

from sqlalchemy.orm import Session
from supabase import create_client, Client

from server.config import config
from server.models import SaveVersion, World
from shared.constants import MAX_BACKUP_VERSIONS


# Initialize Supabase if credentials are provided
supabase: Optional[Client] = None
if config.SUPABASE_URL and config.SUPABASE_KEY:
    supabase = create_client(config.SUPABASE_URL, config.SUPABASE_KEY)
    # Ensure bucket exists (or instruct user to create it)
    # The bucket name will be "palshare-saves"
    BUCKET_NAME = "palshare-saves"


class SyncService:
    """Manages save file uploads, downloads, and versioning."""

    @staticmethod
    def get_world_storage_path(world_id: str) -> str:
        """Get the local storage directory for a world (fallback)."""
        path = os.path.join(config.STORAGE_DIR, world_id)
        os.makedirs(path, exist_ok=True)
        return path

    @staticmethod
    def get_version_path(world_id: str, version: int) -> str:
        """Get the storage path (local or supabase path)."""
        return f"{world_id}/v{version}"

    @staticmethod
    def compute_file_hash(file_content: bytes) -> str:
        """Compute SHA-256 hash of file content."""
        return hashlib.sha256(file_content).hexdigest()

    @staticmethod
    def save_upload(
        db: Session,
        world_id: str,
        user_id: str,
        file_content: bytes,
        filename: str = "save.zip",
    ) -> dict:
        """
        Save an uploaded file and create a version record.
        Uploads to Supabase if configured, otherwise saves locally.
        """
        # Verify world exists
        world = db.query(World).filter(World.id == world_id).first()
        if not world:
            return {"success": False, "message": "World not found"}

        # Compute hash
        file_hash = SyncService.compute_file_hash(file_content)

        # Check for duplicates
        existing = db.query(SaveVersion).filter(
            SaveVersion.world_id == world_id,
            SaveVersion.file_hash == file_hash,
        ).first()
        if existing:
            return {
                "success": False,
                "message": f"This save already exists as version {existing.version}",
            }

        # Determine next version
        latest = db.query(SaveVersion).filter(
            SaveVersion.world_id == world_id
        ).order_by(SaveVersion.version.desc()).first()

        next_version = (latest.version + 1) if latest else 1
        
        # Path for Supabase or Local
        storage_path = f"{world_id}/v{next_version}/{filename}"

        if supabase:
            # Upload to Supabase Storage
            try:
                res = supabase.storage.from_(BUCKET_NAME).upload(
                    path=storage_path,
                    file=file_content,
                    file_options={"content-type": "application/zip"}
                )
                actual_path = storage_path
            except Exception as e:
                # If error, maybe it already exists (though hash check should prevent it)
                if "Duplicate" in str(e):
                    actual_path = storage_path
                else:
                    return {"success": False, "message": f"Supabase upload failed: {str(e)}"}
        else:
            # Local Storage fallback
            version_dir = os.path.join(SyncService.get_world_storage_path(world_id), f"v{next_version}")
            os.makedirs(version_dir, exist_ok=True)
            actual_path = os.path.join(version_dir, filename)
            with open(actual_path, "wb") as f:
                f.write(file_content)

        # Mark all previous as not latest
        db.query(SaveVersion).filter(
            SaveVersion.world_id == world_id,
            SaveVersion.is_latest == True,  # noqa: E712
        ).update({"is_latest": False})

        # Create record
        save_version = SaveVersion(
            world_id=world_id,
            uploaded_by=user_id,
            version=next_version,
            file_path=actual_path,
            file_hash=file_hash,
            size_bytes=len(file_content),
            is_latest=True,
        )
        db.add(save_version)
        db.commit()
        db.refresh(save_version)

        # Auto-prune old versions
        SyncService._prune_old_versions(db, world_id)

        return {
            "success": True,
            "message": f"Save uploaded as version {next_version}",
            "version": next_version,
            "file_hash": file_hash,
        }

    @staticmethod
    def get_latest_version(db: Session, world_id: str) -> Optional[SaveVersion]:
        """Get the latest save version for a world."""
        return db.query(SaveVersion).filter(
            SaveVersion.world_id == world_id,
            SaveVersion.is_latest == True,  # noqa: E712
        ).first()

    @staticmethod
    def get_version(db: Session, world_id: str, version: int) -> Optional[SaveVersion]:
        """Get a specific save version."""
        return db.query(SaveVersion).filter(
            SaveVersion.world_id == world_id,
            SaveVersion.version == version,
        ).first()

    @staticmethod
    def get_download_url_or_path(db: Session, world_id: str, version: Optional[int] = None) -> dict:
        """
        Returns a dict: {"type": "url", "url": "..."} for Supabase
        or {"type": "path", "path": "..."} for local file.
        """
        if version:
            save = SyncService.get_version(db, world_id, version)
        else:
            save = SyncService.get_latest_version(db, world_id)

        if not save:
            return {"type": "error", "message": "No save file found"}

        if supabase:
            # Generate a signed URL valid for 60 seconds
            try:
                # The file_path stores the relative path in the bucket
                res = supabase.storage.from_(BUCKET_NAME).create_signed_url(save.file_path, 60)
                if "signedURL" in res:
                    return {"type": "url", "url": res["signedURL"]}
                else:
                    return {"type": "error", "message": "Failed to generate signed URL"}
            except Exception as e:
                return {"type": "error", "message": str(e)}
        else:
            if not os.path.exists(save.file_path):
                return {"type": "error", "message": "Local file missing"}
            return {"type": "path", "path": save.file_path}

    @staticmethod
    def list_versions(db: Session, world_id: str) -> list:
        """List all save versions for a world."""
        versions = db.query(SaveVersion).filter(
            SaveVersion.world_id == world_id
        ).order_by(SaveVersion.version.desc()).all()
        return versions

    @staticmethod
    def restore_version(db: Session, world_id: str, version: int) -> dict:
        """Restore a previous version as the latest."""
        save = SyncService.get_version(db, world_id, version)
        if not save:
            return {"success": False, "message": f"Version {version} not found"}

        # Mark all as not latest
        db.query(SaveVersion).filter(
            SaveVersion.world_id == world_id,
            SaveVersion.is_latest == True,  # noqa: E712
        ).update({"is_latest": False})

        # Mark the target version as latest
        save.is_latest = True
        db.commit()

        return {
            "success": True,
            "message": f"Version {version} restored as latest",
        }

    @staticmethod
    def _prune_old_versions(db: Session, world_id: str):
        """Remove old versions beyond the max backup count."""
        versions = db.query(SaveVersion).filter(
            SaveVersion.world_id == world_id
        ).order_by(SaveVersion.version.desc()).all()

        if len(versions) <= MAX_BACKUP_VERSIONS:
            return

        to_delete = versions[MAX_BACKUP_VERSIONS:]
        for v in to_delete:
            if supabase:
                try:
                    supabase.storage.from_(BUCKET_NAME).remove([v.file_path])
                except:
                    pass
            else:
                if os.path.exists(v.file_path):
                    version_dir = os.path.dirname(v.file_path)
                    shutil.rmtree(version_dir, ignore_errors=True)
            db.delete(v)

        db.commit()
