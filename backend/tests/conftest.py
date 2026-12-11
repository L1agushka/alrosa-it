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


def browser_client(**kwargs):
    from fastapi.testclient import TestClient
    from app.main import app

    origin = settings.cors_origins[0].rstrip("/")
    return TestClient(app, base_url=origin, headers={"Origin": origin}, **kwargs)


def sign_in(session, email, password):
    response = session.post("/api/v1/auth/token", data={"username": email, "password": password})
    if response.is_success:
        assert session.cookies.get("access_token")
        assert session.cookies.get("refresh_token")
        session.headers["X-CSRF-Token"] = session.cookies["csrf_token"]
    return response


@pytest.fixture
def client():
    with browser_client() as session:
        response = sign_in(session, "admin@alrosa.ru", "admin123")
        assert response.status_code == 200, response.text
        yield session
