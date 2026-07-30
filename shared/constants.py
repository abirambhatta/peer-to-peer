"""Shared constants for the Palworld Shared Host Launcher."""

APP_NAME = "PalShare"
APP_VERSION = "1.0.0"

# Server defaults
DEFAULT_SERVER_HOST = "0.0.0.0"
DEFAULT_SERVER_PORT = 8000

# Authentication
JWT_ALGORITHM = "HS256"
JWT_EXPIRATION_HOURS = 24

# Host lock
HEARTBEAT_INTERVAL_SECONDS = 30
HEARTBEAT_TIMEOUT_SECONDS = 300  # 5 minutes — lock auto-releases if no heartbeat

# Game monitoring
GAME_PROCESS_NAMES = [
    "Palworld-Win64-Shipping.exe",  # Steam
    "Palworld-WinGDK-Shipping.exe", # Xbox / Microsoft Store
    "Palworld.exe"                  # Wrapper/General
]
GAME_POLL_INTERVAL_SECONDS = 3
SAVE_STABILITY_WAIT_SECONDS = 10  # Wait until no file changes for this duration
SAVE_STABILITY_CHECK_INTERVAL = 2  # Check every 2 seconds

# Save management
MAX_BACKUP_VERSIONS = 20
SAVE_FILES = ["Level.sav", "LevelMeta.sav", "LocalData.sav", "WorldOption.sav"]
PLAYERS_FOLDER = "Players"

# Palworld save path (Windows Steam)
PALWORLD_SAVE_RELATIVE = r"Pal\Saved\SaveGames"

# WebSocket events
WS_EVENT_LOCK_ACQUIRED = "lock_acquired"
WS_EVENT_LOCK_RELEASED = "lock_released"
WS_EVENT_SAVE_UPLOADED = "save_uploaded"
WS_EVENT_PLAYER_ONLINE = "player_online"
WS_EVENT_PLAYER_OFFLINE = "player_offline"
WS_EVENT_BACKUP_RESTORED = "backup_restored"
