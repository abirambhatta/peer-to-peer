"""Client configuration — server URL, save paths, and local settings."""

import json
import os

# Default save path for Palworld (Steam on Windows)
DEFAULT_PALWORLD_SAVE_DIR = os.path.join(
    os.environ.get("LOCALAPPDATA", ""),
    "Pal", "Saved", "SaveGames"
)

CONFIG_DIR = os.path.join(os.path.expanduser("~"), ".palshare")
CONFIG_FILE = os.path.join(CONFIG_DIR, "config.json")
TOKEN_FILE = os.path.join(CONFIG_DIR, "token.json")


class ClientConfig:
    """Manages client-side configuration with persistence."""

    def __init__(self):
        self.server_url: str = "http://localhost:8000"
        self.palworld_save_dir: str = DEFAULT_PALWORLD_SAVE_DIR
        self.steam_id: str = ""
        self.world_guid: str = ""
        self.username: str = ""
        self.user_id: str = ""
        self.access_token: str = ""
        self.selected_world_id: str = ""
        self.auto_sync: bool = True
        self.auto_upload: bool = True

        # Load saved config
        self.load()

    def get_world_save_path(self) -> str:
        """Get the full path to the current world's save directory."""
        if self.steam_id and self.world_guid:
            return os.path.join(
                self.palworld_save_dir, self.steam_id, self.world_guid
            )
        return ""

    def detect_steam_id(self) -> str:
        """Auto-detect Player/Steam ID from save directory.
        
        Supports:
        - Steam version: numeric 17-digit folder (e.g. '76561198xxxxx')
        - Xbox/cracked version: 'wgs', '0', or other short folder names
        """
        if not os.path.exists(self.palworld_save_dir):
            return ""

        try:
            entries = os.listdir(self.palworld_save_dir)
            # Any subfolder that isn't our own backup folder is a candidate
            valid_ids = [
                e for e in entries 
                if e != "_palshare_backups" and os.path.isdir(os.path.join(self.palworld_save_dir, e))
            ]
            if valid_ids:
                # Prioritize: long numeric (Steam) > short numeric ('0') > alphabetic ('wgs')
                numeric_long = [i for i in valid_ids if i.isdigit() and len(i) > 5]
                numeric_short = [i for i in valid_ids if i.isdigit()]
                
                if numeric_long:
                    self.steam_id = numeric_long[0]
                elif numeric_short:
                    self.steam_id = numeric_short[0]
                else:
                    self.steam_id = valid_ids[0]
                return self.steam_id
        except OSError:
            pass

        return ""

    def detect_world_guids(self) -> list[str]:
        """List available world GUIDs in the save directory."""
        if not self.steam_id:
            self.detect_steam_id()
        if not self.steam_id:
            return []

        steam_path = os.path.join(self.palworld_save_dir, self.steam_id)
        if not os.path.exists(steam_path):
            return []

        try:
            return [
                d for d in os.listdir(steam_path)
                if os.path.isdir(os.path.join(steam_path, d))
            ]
        except OSError:
            return []

    def save(self):
        """Save configuration to disk."""
        os.makedirs(CONFIG_DIR, exist_ok=True)

        data = {
            "server_url": self.server_url,
            "palworld_save_dir": self.palworld_save_dir,
            "steam_id": self.steam_id,
            "world_guid": self.world_guid,
            "username": self.username,
            "user_id": self.user_id,
            "selected_world_id": self.selected_world_id,
            "auto_sync": self.auto_sync,
            "auto_upload": self.auto_upload,
        }

        with open(CONFIG_FILE, "w") as f:
            json.dump(data, f, indent=2)

        # Save token separately
        if self.access_token:
            with open(TOKEN_FILE, "w") as f:
                json.dump({"access_token": self.access_token}, f)

    def load(self):
        """Load configuration from disk."""
        if os.path.exists(CONFIG_FILE):
            try:
                with open(CONFIG_FILE, "r") as f:
                    data = json.load(f)
                self.server_url = data.get("server_url", self.server_url)
                self.palworld_save_dir = data.get("palworld_save_dir", self.palworld_save_dir)
                self.steam_id = data.get("steam_id", "")
                self.world_guid = data.get("world_guid", "")
                self.username = data.get("username", "")
                self.user_id = data.get("user_id", "")
                self.selected_world_id = data.get("selected_world_id", "")
                self.auto_sync = data.get("auto_sync", True)
                self.auto_upload = data.get("auto_upload", True)
            except (json.JSONDecodeError, OSError):
                pass

        if os.path.exists(TOKEN_FILE):
            try:
                with open(TOKEN_FILE, "r") as f:
                    data = json.load(f)
                self.access_token = data.get("access_token", "")
            except (json.JSONDecodeError, OSError):
                pass

    def clear_auth(self):
        """Clear authentication data."""
        self.access_token = ""
        self.username = ""
        self.user_id = ""
        if os.path.exists(TOKEN_FILE):
            os.remove(TOKEN_FILE)
        self.save()

    def is_authenticated(self) -> bool:
        """Check if the user has a token."""
        return bool(self.access_token)
