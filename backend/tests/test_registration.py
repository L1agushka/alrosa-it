from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from hashlib import sha256
from uuid import uuid4

from fastapi.testclient import TestClient

from app.core.database import SessionLocal
from app.main import app
from app.models.user import RegistrationInvite


def invite(client, email):
    response = client.post("/api/v1/admin/invites", json={"email": email})
    assert response.status_code == 201
    assert response.headers["Cache-Control"] == "no-store"
    return response.json()["code"]


def test_invitation_is_bound_to_email_and_consumed_once(client):
    email = f"New.Colleague+{uuid4().hex}@example.com"
    previous_code = invite(client, email)
    code = invite(client, email.lower())
    assert code != previous_code
    with SessionLocal() as db:
        row = db.get(RegistrationInvite, email.lower())
        assert row.token_digest == sha256(code.encode()).hexdigest()

    payload = {
        "code": code,
        "full_name": " Тестовый коллега ",
        "password": "короткий пароль 2026",
        "role": "admin",
        "email": "another@example.com",
    }
    public = TestClient(app)
    assert public.post("/api/v1/admin/invites", json={"email": email}).status_code == 401
    assert public.post("/api/v1/auth/register", json={**payload, "code": previous_code}).status_code == 400

    def redeem():
        return TestClient(app).post("/api/v1/auth/register", json=payload)

    with ThreadPoolExecutor(max_workers=2) as executor:
        attempts = list(executor.map(lambda _: redeem(), range(2)))
    assert sorted(attempt.status_code for attempt in attempts) == [201, 400]
    session = next(attempt for attempt in attempts if attempt.status_code == 201)
    assert session.headers["Cache-Control"] == "no-store"
    headers = {"Authorization": f"Bearer {session.json()['access_token']}"}
    user = public.get("/api/v1/auth/me", headers=headers).json()
    assert user["role"] == "viewer"
    assert user["full_name"] == "Тестовый коллега"
    assert user["email"] == email.lower()
    created_at = datetime.fromisoformat(user["created_at"]).replace(tzinfo=timezone.utc)
    assert abs(datetime.now(timezone.utc) - created_at) < timedelta(minutes=1)
    assert public.post("/api/v1/admin/invites", json={"email": email}, headers=headers).status_code == 403
    assert client.post("/api/v1/admin/invites", json={"email": email}).status_code == 409
    assert public.post(
        "/api/v1/auth/token", data={"username": email, "password": payload["password"]}
    ).status_code == 200


def test_invalid_password_cannot_consume_invite_and_expired_invite_is_rejected(client):
    email = f"expired+{uuid4().hex}@example.com"
    code = invite(client, email)
    public = TestClient(app)
    password = "я" * 37
    payload = {"code": code, "full_name": "Тестовый коллега", "password": password}
    response = public.post("/api/v1/auth/register", json=payload)
    assert response.status_code == 422
    assert password not in response.text
    assert code not in response.text
    with SessionLocal.begin() as db:
        row = db.get(RegistrationInvite, email)
        row.expires_at = datetime(2000, 1, 1, tzinfo=timezone.utc)

    response = public.post("/api/v1/auth/register", json={**payload, "password": "valid long phrase"})
    assert response.status_code == 400
