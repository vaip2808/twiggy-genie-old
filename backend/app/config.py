from functools import lru_cache
from pathlib import Path

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parents[1]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=BACKEND_DIR / ".env", extra="ignore")

    database_url: str
    session_token_days: int = Field(default=7, gt=0)
    eval_token_days: int = Field(default=30, gt=0)
    app_timezone: str = "Asia/Kolkata"
    travel_speed_kmh: float = Field(default=25, gt=0)
    confirmation_minutes: int = Field(default=10, gt=0)
    # 10 means a 40-minute delivery plays out in 4 real minutes.
    simulator_speed: float = Field(default=10, gt=0)
    # Comma-separated Host headers accepted by /mcp (blocks DNS rebinding).
    mcp_allowed_hosts: str = "localhost:*,127.0.0.1:*"
    render_external_hostname: str | None = None  # set by Render; also allowed
    # Behind a proxy: the header it fills with the visitor's real address. Leave unset
    # otherwise, because visitors could send the header themselves.
    client_ip_header: str | None = None

    gemini_api_key: SecretStr | None = None
    gemini_models: str = (
        "gemini-3.5-flash-lite,gemini-3.8-flash,gemini-3.6-flash"  # tried in order
    )
    chat_per_minute: int = Field(default=10, gt=0)
    chat_per_day: int = Field(default=100, gt=0)
    chat_total_per_day: int = Field(default=1000, gt=0)

    @field_validator("database_url")
    @classmethod
    def _use_psycopg(cls, url: str) -> str:
        """Hosts such as Neon hand out plain postgresql:// addresses."""
        for prefix in ("postgresql://", "postgres://"):
            if url.startswith(prefix):
                return "postgresql+psycopg://" + url.removeprefix(prefix)
        return url


@lru_cache
def get_settings() -> Settings:
    return Settings()
