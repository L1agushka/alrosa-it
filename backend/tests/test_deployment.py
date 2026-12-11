from secrets import token_urlsafe

import pytest

from app.core.config import DEMO_DB_PASSWORD, DEMO_SECRET_KEY, Settings
from app.core.database import SessionLocal
from app.services.deployment import validate_production_secrets, verify_production_accounts


def test_production_rejects_sample_credentials():
    settings = Settings(
        deployment_mode="production", _env_file=None, secret_key=DEMO_SECRET_KEY,
        assistant_cloud_public_enabled=False,
        database_url=f"postgresql+psycopg://app:{DEMO_DB_PASSWORD}@localhost/database",
    )
    with pytest.raises(RuntimeError, match="SECRET_KEY"):
        validate_production_secrets(settings)

    settings.secret_key = token_urlsafe(48)
    with pytest.raises(RuntimeError, match="database password"):
        validate_production_secrets(settings)

    settings.database_url = f"postgresql+psycopg://app:{token_urlsafe(32)}@localhost/database"
    validate_production_secrets(settings)


def test_production_rejects_existing_active_demo_account():
    with SessionLocal() as db:
        with pytest.raises(RuntimeError, match="existing demo account"):
            verify_production_accounts(db)
