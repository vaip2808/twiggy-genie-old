from functools import lru_cache
from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parents[1]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=BACKEND_DIR / ".env", extra="ignore")

    database_url: str
    session_token_days: int = Field(default=7, gt=0)
    eval_token_days: int = Field(default=30, gt=0)
    app_timezone: str = "Asia/Kolkata"
    travel_speed_kmh: float = Field(default=25, gt=0)


@lru_cache
def get_settings() -> Settings:
    return Settings()
