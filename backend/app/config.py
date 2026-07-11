"""
Application Configuration
==========================

No database — all settings control file-based storage locations and
runtime behaviour.  Settings are loaded from environment variables and
the ``.env`` file at the project root.

File layout controlled by settings
-----------------------------------
::

    <DATA_DIR>/
        projects.parquet       ← all project rows
        assets.parquet         ← all asset rows
        annotations/
            <project_id>/
                <asset_id>.parquet   ← annotations for one asset

    <UPLOAD_DIR>/
        <project_id>/
            <uuid><ext>     ← uploaded media files

    backend/labels.json        ← global label class list (edited manually)

Usage
-----
::

    from app.config import settings
    print(settings.DATA_DIR)   # "/app/data"
"""
from pydantic_settings import BaseSettings
from typing import List
import warnings


class Settings(BaseSettings):
    """
    Pydantic settings model for IntelliLabel.

    All attributes can be overridden by environment variables or the ``.env``
    file.  The class uses ``extra = "allow"`` so unknown env vars do not raise
    validation errors.

    IMPORTANT — data directories
    ----------------------------
    ``DATA_DIR``   controls where Parquet files are written.
    ``UPLOAD_DIR`` controls where uploaded media files are stored.
    These two paths are the **only** persistent state of the application.
    """
    # App
    APP_NAME: str = "IntelliLabel"
    API_ENV: str = "development"
    SECRET_KEY: str = ""
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 60 * 24 * 7  # 7 days

    # All persistent data lives under DATA_DIR:
    #   <DATA_DIR>/projects.parquet
    #   <DATA_DIR>/assets.parquet
    #   <DATA_DIR>/annotations/<project_id>/<asset_id>.parquet
    #
    # Label class names are read from: backend/labels.json  (manually edited)
    DATA_DIR: str = "/app/data"

    # Uploaded media files
    UPLOAD_DIR: str = "/app/uploads"
    MAX_UPLOAD_SIZE_MB: int = 500

    # CORS
    CORS_ORIGINS: List[str] = [
        "http://localhost:5173",
        "http://localhost:1420",
        "tauri://localhost",
        "https://tauri.localhost",
    ]

    # API
    API_PORT: int = 8000

    def validate_settings(self) -> None:
        """
        Post-init validation for settings that cannot be expressed in Pydantic types.

        Behaviour
        ---------
        - In non-development environments, ``SECRET_KEY`` **must** be set;
          a missing key raises ``ValueError`` to fail fast at startup.
        - In development, if ``SECRET_KEY`` is empty a warning is issued and
          a hard-coded insecure placeholder is substituted so the app still
          starts without manual configuration.

        Called by
        ---------
        Module-level, immediately after ``settings = Settings()``.
        """
        if not self.SECRET_KEY:
            if self.API_ENV != "development":
                raise ValueError("SECRET_KEY must be set in production environments.")
            warnings.warn(
                "SECRET_KEY is not set — using an insecure empty key. "
                "Set SECRET_KEY in your .env file before deploying.",
                stacklevel=2,
            )
            self.SECRET_KEY = "dev-only-insecure-key-do-not-use-in-production"

    class Config:
        env_file = ".env"
        extra = "allow"


settings = Settings()
settings.validate_settings()
