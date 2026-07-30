"""Server configuration."""

import os
import secrets


class ServerConfig:
    """Configuration for the FastAPI server."""

    # Server
    HOST: str = os.getenv("PALSHARE_HOST", "0.0.0.0")
    PORT: int = int(os.getenv("PALSHARE_PORT", "8000"))

    # Database
    DATABASE_URL: str = os.getenv(
        "PALSHARE_DB_URL",
        "sqlite:///./palshare.db"
    )

    # JWT Secret — auto-generated on first run if not set
    JWT_SECRET: str = os.getenv("PALSHARE_JWT_SECRET", "")

    # Storage
    SUPABASE_URL: str = os.getenv("SUPABASE_URL", "")
    SUPABASE_KEY: str = os.getenv("SUPABASE_KEY", "")

    # Local Fallback Storage
    STORAGE_DIR: str = os.getenv(
        "PALSHARE_STORAGE_DIR",
        os.path.join(os.path.dirname(os.path.abspath(__file__)), "storage", "worlds")
    )

    # Max upload size (500 MB)
    MAX_UPLOAD_SIZE: int = 500 * 1024 * 1024

    @classmethod
    def ensure_jwt_secret(cls) -> str:
        """Ensure JWT secret exists, generate and save if not."""
        if cls.JWT_SECRET:
            return cls.JWT_SECRET

        secret_file = os.path.join(
            os.path.dirname(os.path.abspath(__file__)), ".jwt_secret"
        )

        if os.path.exists(secret_file):
            with open(secret_file, "r") as f:
                cls.JWT_SECRET = f.read().strip()
        else:
            cls.JWT_SECRET = secrets.token_hex(32)
            os.makedirs(os.path.dirname(secret_file), exist_ok=True)
            with open(secret_file, "w") as f:
                f.write(cls.JWT_SECRET)

        return cls.JWT_SECRET


config = ServerConfig()
