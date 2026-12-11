from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

from conftest import browser_client, sign_in


PASSWORD = "A separate example password"


def create_account(admin, role="viewer"):
    email = f"access+{uuid4().hex}@example.com"
    response = admin.post("/api/v1/admin/users", json={
        "email": email, "full_name": "Тест доступа", "password": PASSWORD, "role": role,
    })
    assert response.status_code == 201
    return response.json()


def login(public, email):
    return sign_in(public, email, PASSWORD)


def test_block_and_restore_invalidates_previous_tokens(client):
    public = browser_client()
    user = create_account(client)
    assert login(public, user["email"]).status_code == 200
    access_path = f"/api/v1/admin/users/{user['id']}/access"
    assert public.patch(access_path, json={"is_active": False}).status_code == 403
    assert client.patch(access_path, json={"is_active": False}).json()["is_active"] is False
    assert login(public, user["email"]).status_code == 401
    assert public.get("/api/v1/auth/me").status_code == 401

    assert client.patch(access_path, json={"is_active": True}).json()["is_active"] is True
    assert public.get("/api/v1/auth/me").status_code == 401
    assert public.post("/api/v1/auth/refresh").status_code == 401
    assert login(public, user["email"]).status_code == 200
    assert public.get("/api/v1/auth/me").status_code == 200
    assert public.post("/api/v1/auth/refresh").status_code == 200


def test_admin_cannot_remove_own_access_and_concurrent_changes_keep_one_admin(client):
    current = client.get("/api/v1/auth/me").json()
    assert client.patch(f"/api/v1/admin/users/{current['id']}/role", json={"role": "viewer"}).status_code == 409
    assert client.patch(f"/api/v1/admin/users/{current['id']}/access", json={"is_active": False}).status_code == 409

    first = create_account(client, "admin")
    second = create_account(client, "admin")

    def demote_other(own, other):
        with browser_client() as public:
            assert login(public, own["email"]).status_code == 200
            response = public.patch(f"/api/v1/admin/users/{other['id']}/role", json={"role": "viewer"})
            return response.status_code

    with ThreadPoolExecutor(max_workers=2) as executor:
        first_change = executor.submit(demote_other, first, second)
        second_change = executor.submit(demote_other, second, first)
    assert sorted((first_change.result(), second_change.result())) == [200, 403]


def test_admin_can_cancel_invitation_by_email(client):
    email = f"cancel+{uuid4().hex}@example.com"
    code = client.post("/api/v1/admin/invites", json={"email": email}).json()["code"]
    cancel = "/api/v1/admin/invites/revoke"
    public = browser_client()
    assert public.post(cancel, json={"email": email}).status_code == 403
    assert client.post(cancel, json={"email": email.upper()}).status_code == 204
    assert client.post(cancel, json={"email": email}).status_code == 204
    response = public.post("/api/v1/auth/register", json={"code": code, "password": PASSWORD, "full_name": "Тест"})
    assert response.status_code == 400


def test_manual_account_creation_checks_password_without_echoing_it(client):
    password = "я" * 37
    response = client.post("/api/v1/admin/users", json={
        "email": f"access+{uuid4().hex}@example.com", "full_name": "Тест", "password": password,
    })
    assert response.status_code == 422
    assert password not in response.text
