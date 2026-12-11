import pytest

from app.core.database import SessionLocal
from app.services.showcase import verify_showcase_database


def test_guest_access_is_unavailable_on_normal_installations(client):
    assert client.get("/api/v1/auth/showcase").json() == {"enabled": False}
    assert client.post("/api/v1/auth/showcase").status_code == 404


def test_showcase_refuses_databases_with_ordinary_accounts():
    with SessionLocal() as db:
        with pytest.raises(RuntimeError, match="separate database"):
            verify_showcase_database(db)
