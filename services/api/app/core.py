from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")
    app_env: str = "development"
    app_secret_key: str = ""
    database_url: str = "postgresql+psycopg://applypilot:applypilot@localhost:5432/applypilot"
    access_token_minutes: int = 30
    web_origin: str = "http://localhost:3000"
    upload_dir: Path = Path("./data/uploads")
    max_upload_mb: int = 15

    def validate_secret(self) -> None:
        if self.app_env == "production" and len(self.app_secret_key) < 32:
            raise RuntimeError("APP_SECRET_KEY must contain at least 32 characters in production")


settings = Settings()
settings.validate_secret()
