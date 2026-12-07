from pydantic_settings import BaseSettings, SettingsConfigDict
from pydantic import Field


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # БД
    database_url: str = "postgresql+psycopg://audit_user:audit_password@localhost:5432/alrosa_audit"
    sql_echo: bool = False

    # CORS
    cors_origins: list[str] = [
        "http://localhost",
        "http://localhost:80",
        "http://localhost:3000",
        "http://127.0.0.1:3000",
    ]

    # JWT (заготовка на будущее)
    secret_key: str = "dev-secret-change-me"
    algorithm: str = "HS256"
    access_token_expire_minutes: int = 60

    refresh_token_expire_days: int = 7

    assistant_api_key: str = Field(default="", repr=False)
    assistant_local_model_enabled: bool = False
    assistant_cloud_aggregate_enabled: bool = False
    assistant_endpoint: str = "http://127.0.0.1:11434/v1"
    assistant_model: str = "openai/gpt-6-luna"
    assistant_budget_usd: float = Field(default=0, ge=0, le=10)
    assistant_input_usd_per_million: float = Field(default=0.1, gt=0)
    assistant_output_usd_per_million: float = Field(default=0.5, gt=0)
    assistant_max_output_tokens: int = Field(default=3000, ge=512, le=6000)


settings = Settings()
