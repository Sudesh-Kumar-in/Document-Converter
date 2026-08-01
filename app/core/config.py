"""
Application configuration.

Loads settings from environment variables / .env file using pydantic-settings.
All other modules should import `settings` from here rather than reading
os.environ directly, so configuration stays centralized and validated.
"""
from __future__ import annotations

from pathlib import Path

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

BASE_DIR = Path(__file__).resolve().parent.parent.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # --- Telegram ---
    bot_token: str = Field(..., alias="BOT_TOKEN")
    admin_ids: str = Field(default="", alias="ADMIN_IDS")

    # --- Database ---
    database_path: str = Field(default="storage/bot.db", alias="DATABASE_PATH")

    # --- File storage ---
    tmp_storage_path: str = Field(default="storage/tmp", alias="TMP_STORAGE_PATH")
    max_file_size_mb: int = Field(default=20, alias="MAX_FILE_SIZE_MB")

    # --- Logging ---
    log_level: str = Field(default="INFO", alias="LOG_LEVEL")
    log_path: str = Field(default="logs/bot.log", alias="LOG_PATH")

    # --- Environment ---
    environment: str = Field(default="development", alias="ENVIRONMENT")

    @field_validator("bot_token")
    @classmethod
    def validate_bot_token(cls, v: str) -> str:
        if not v or ":" not in v:
            raise ValueError(
                "BOT_TOKEN is missing or malformed. "
                "Set it in your .env file (see .env.example)."
            )
        return v

    @property
    def admin_id_list(self) -> list[int]:
        """Parse comma-separated ADMIN_IDS into a list of ints."""
        if not self.admin_ids.strip():
            return []
        result = []
        for part in self.admin_ids.split(","):
            part = part.strip()
            if part:
                try:
                    result.append(int(part))
                except ValueError:
                    continue
        return result

    @property
    def max_file_size_bytes(self) -> int:
        return self.max_file_size_mb * 1024 * 1024

    @property
    def database_full_path(self) -> Path:
        p = Path(self.database_path)
        if not p.is_absolute():
            p = BASE_DIR / p
        return p

    @property
    def tmp_storage_full_path(self) -> Path:
        p = Path(self.tmp_storage_path)
        if not p.is_absolute():
            p = BASE_DIR / p
        return p

    @property
    def log_full_path(self) -> Path:
        p = Path(self.log_path)
        if not p.is_absolute():
            p = BASE_DIR / p
        return p

    @property
    def is_production(self) -> bool:
        return self.environment.lower() == "production"


settings = Settings()  # type: ignore[call-arg]
