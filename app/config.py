from __future__ import annotations

from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    app_data_dir: Path = Path("./data")
    telegram_api_id: int | None = None
    telegram_api_hash: str | None = None
    openrouter_api_key: str | None = None
    openrouter_default_model: str = "openai/gpt-oss-120b:nitro"
    openrouter_base_url: str = "https://openrouter.ai/api/v1"
    openrouter_trust_env: bool = False

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    @property
    def database_path(self) -> Path:
        return self.app_data_dir / "messages.sqlite3"

    @property
    def telegram_session_path(self) -> Path:
        return self.app_data_dir / "telegram"


settings = Settings()
settings.app_data_dir.mkdir(parents=True, exist_ok=True)
