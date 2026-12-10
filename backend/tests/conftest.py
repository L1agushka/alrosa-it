import pytest

from app.core.config import settings
from app.core.database import engine, Base, SessionLocal
from app.models import OperatingSystem
from app.seed import seed_database


@pytest.fixture(scope="session", autouse=True)
def setup_test_database():
    settings.deployment_mode = "demo"

    Base.metadata.create_all(bind=engine)

    db = SessionLocal()
    try:
        if not db.query(OperatingSystem).first():
            seed_database(db)
    finally:
        db.close()

    yield


@pytest.fixture
def client():
    from fastapi.testclient import TestClient
    from app.main import app

    # Берём первый разрешённый Origin из конфигурации.
    allowed_origin = settings.cors_origins[0].rstrip("/")

    with TestClient(
        app,
        base_url=allowed_origin,
        headers={"Origin": allowed_origin},
    ) as session:

        response = session.post(
            "/api/v1/auth/token",
            data={
                "username": "admin@alrosa.ru",
                "password": "admin123",
            },
        )

        assert response.status_code == 200, response.text

        assert session.cookies.get("access_token") is not None
        assert session.cookies.get("refresh_token") is not None

        # CSRF-токен должен передаваться отдельно от cookie.
        csrf_token = session.cookies.get("csrf_token")
        assert csrf_token is not None, "Сервер не установил csrf_token"

        session.headers["X-CSRF-Token"] = csrf_token

        yield session