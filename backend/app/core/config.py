from typing import Literal
from urllib.parse import urlsplit

from pydantic_settings import BaseSettings, SettingsConfigDict
from pydantic import Field, field_validator


DEMO_SECRET_KEY = "dev-secret-change-me"
DEMO_DB_PASSWORD = "audit_password"
DEMO_ADMIN_EMAIL = "admin@alrosa.ru"
DEMO_ADMIN_PASSWORD = "admin123"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    deployment_mode: Literal["demo", "production", "showcase"] = "production"
    showcase_secure_cookies: bool = False
    showcase_registry_turn_limit: int = Field(default=5, ge=1, le=50)
    showcase_guest_limit: int = Field(default=200, ge=1, le=500)

    # БД
    database_url: str = Field(
        default=f"postgresql+psycopg://audit_user:{DEMO_DB_PASSWORD}@localhost:5432/alrosa_audit",
        repr=False,
    )
    sql_echo: bool = False

    # CORS
    cors_origins: list[str] = [
        "http://localhost",
        "http://localhost:80",
        "http://localhost:3000",
        "http://127.0.0.1:3000",
    ]

    # JWT
    secret_key: str = Field(default=DEMO_SECRET_KEY, repr=False)
    algorithm: str = "HS256"
    access_token_expire_minutes: int = 60

    refresh_token_expire_days: int = 7

    assistant_api_key: str = Field(default="", repr=False)
    assistant_local_model_enabled: bool = False
    assistant_cloud_public_enabled: bool = False
    assistant_cloud_proxy: str = ""
    assistant_endpoint: str = "http://127.0.0.1:11434/v1"
    assistant_model: str = "openai/gpt-6-luna"
    assistant_budget_usd: float = Field(default=0, ge=0, le=10)
    assistant_input_usd_per_million: float = Field(default=0.1, gt=0)
    assistant_output_usd_per_million: float = Field(default=0.5, gt=0)
    assistant_max_output_tokens: int = Field(default=3000, ge=512, le=6000)

    @field_validator("assistant_cloud_proxy")
    @classmethod
    def validate_cloud_proxy(cls, value: str) -> str:
        if value:
            proxy = urlsplit(value)
            if (proxy.hostname not in {"127.0.0.1", "host.docker.internal"} or not proxy.port
                    or value != f"socks5h://{proxy.hostname}:{proxy.port}"):
                raise ValueError("Use a local SOCKS5 proxy with remote DNS and an explicit port")
        return value


settings = Settings()
