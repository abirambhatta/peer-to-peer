"""Save manager — handles zipping/unzipping and copying save files to/from Palworld."""

import os
import shutil
import zipfile
import tempfile
from datetime import datetime
from typing import Optional


class SaveManager:
    """Manages save file operations: zip, unzip, backup, copy."""

    def __init__(self, palworld_save_dir: str, steam_id: str = ""):
        self.palworld_save_dir = palworld_save_dir
        self.steam_id = steam_id

    def get_world_path(self, world_guid: str) -> str:
        """Get the full path to a world's save directory."""
        return os.path.join(self.palworld_save_dir, self.steam_id, world_guid)

    def world_exists(self, world_guid: str) -> bool:
        """Check if a world save directory exists locally."""
        path = self.get_world_path(world_guid)
        return os.path.exists(path) and os.path.isdir(path)

    def zip_world(self, world_guid: str, output_path: Optional[str] = None) -> Optional[str]:
        """
        Zip a world's save directory for upload.
        Returns the path to the zip file.
        """
        world_path = self.get_world_path(world_guid)
        if not os.path.exists(world_path):
            return None

        if not output_path:
            temp_dir = tempfile.mkdtemp(prefix="palshare_")
            output_path = os.path.join(temp_dir, "save.zip")

        try:
            with zipfile.ZipFile(output_path, "w", zipfile.ZIP_DEFLATED) as zf:
                for root, dirs, files in os.walk(world_path):
                    for fname in files:
                        file_path = os.path.join(root, fname)
                        arcname = os.path.relpath(file_path, world_path)
                        zf.write(file_path, arcname)
            return output_path
        except Exception:
            return None

    def unzip_world(self, zip_path: str, world_guid: str, backup_first: bool = True) -> bool:
        """
        Unzip a downloaded save into the Palworld save directory.
        Optionally backs up the existing world first.
        """
        world_path = self.get_world_path(world_guid)

        # Backup existing world
        if backup_first and os.path.exists(world_path):
            self.backup_local(world_guid)

        # Clear existing world directory
        if os.path.exists(world_path):
            shutil.rmtree(world_path, ignore_errors=True)

        # Create world directory
        os.makedirs(world_path, exist_ok=True)

        try:
            with zipfile.ZipFile(zip_path, "r") as zf:
                zf.extractall(world_path)
            return True
        except Exception:
            return False

    def backup_local(self, world_guid: str) -> Optional[str]:
        """
        Create a local backup of a world's save directory.
        Returns the backup path.
        """
        world_path = self.get_world_path(world_guid)
        if not os.path.exists(world_path):
            return None

        # Create backups directory
        backup_dir = os.path.join(
            self.palworld_save_dir, self.steam_id, "_palshare_backups"
        )
        os.makedirs(backup_dir, exist_ok=True)

        # Timestamp-based backup name
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        backup_name = f"{world_guid}_{timestamp}"
        backup_path = os.path.join(backup_dir, backup_name)

        try:
            shutil.copytree(world_path, backup_path)
            return backup_path
        except Exception:
            return None

    def list_local_backups(self, world_guid: str) -> list[dict]:
        """List local backups for a world."""
        backup_dir = os.path.join(
            self.palworld_save_dir, self.steam_id, "_palshare_backups"
        )
        if not os.path.exists(backup_dir):
            return []

        backups = []
        try:
            for entry in os.listdir(backup_dir):
                if entry.startswith(world_guid):
                    full_path = os.path.join(backup_dir, entry)
                    if os.path.isdir(full_path):
                        stat = os.stat(full_path)
                        backups.append({
                            "name": entry,
                            "path": full_path,
                            "created_at": datetime.fromtimestamp(stat.st_ctime),
                        })
        except OSError:
            pass

        backups.sort(key=lambda x: x["created_at"], reverse=True)
        return backups

    def restore_local_backup(self, world_guid: str, backup_name: str) -> bool:
        """Restore a local backup."""
        backup_dir = os.path.join(
            self.palworld_save_dir, self.steam_id, "_palshare_backups"
        )
        backup_path = os.path.join(backup_dir, backup_name)

        if not os.path.exists(backup_path):
            return False

        world_path = self.get_world_path(world_guid)

        # Remove current
        if os.path.exists(world_path):
            shutil.rmtree(world_path, ignore_errors=True)

        try:
            shutil.copytree(backup_path, world_path)
            return True
        except Exception:
            return False

    def get_world_size(self, world_guid: str) -> int:
        """Get total size of a world's save in bytes."""
        world_path = self.get_world_path(world_guid)
        if not os.path.exists(world_path):
            return 0

        total = 0
        for root, dirs, files in os.walk(world_path):
            for fname in files:
                try:
                    total += os.path.getsize(os.path.join(root, fname))
                except OSError:
                    pass
        return total

    @staticmethod
    def format_size(size_bytes: int) -> str:
        """Format bytes into human-readable size."""
        if size_bytes < 1024:
            return f"{size_bytes} B"
        elif size_bytes < 1024 * 1024:
            return f"{size_bytes / 1024:.1f} KB"
        elif size_bytes < 1024 * 1024 * 1024:
            return f"{size_bytes / (1024 * 1024):.1f} MB"
        else:
            return f"{size_bytes / (1024 * 1024 * 1024):.1f} GB"
