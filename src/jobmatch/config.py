"""Application settings loaded from environment variables."""

from pathlib import Path

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Runtime configuration. Local personal data stays outside the source tree."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_env: str = "development"
    database_url: str = "sqlite:///./data/jobmatch.db"
    storage_dir: Path = Path("data/private")
    max_resume_size_mb: int = 10
    github_api_base_url: str = "https://api.github.com"
    user_agent: str = "JobMatch/0.1.0 (local personal job matching application)"
    auth_username: str = ""
    auth_password: SecretStr = SecretStr("")
    csrf_secret_key: SecretStr = SecretStr("")
    csrf_cookie_secure: bool = False

    @property
    def max_resume_size_bytes(self) -> int:
        return self.max_resume_size_mb * 1024 * 1024


settings = Settings()
