from uuid import uuid4

from conftest import browser_client, sign_in


CSV = "workstation_id,department,ram_gb,cpu_cores,disk_gb,installed_software\nSHARE-01,Office,8,4,120,LibreOffice\n"
PASSWORD = "Synthetic team password"


def create_member(admin, role):
    email = f"sharing+{uuid4().hex}@example.com"
    response = admin.post("/api/v1/admin/users", json={
        "email": email, "full_name": "Тест совместного доступа", "role": role, "password": PASSWORD,
    })
    assert response.status_code == 201
    public = browser_client()
    login = sign_in(public, email, PASSWORD)
    assert login.status_code == 200
    return public, email, response.json()["id"]


def test_owner_grants_and_revokes_only_one_saved_audit(client):
    owner, _, owner_id = create_member(client, "analyst")
    recipient, email, recipient_id = create_member(client, "analyst")
    viewer, viewer_email, _ = create_member(client, "viewer")
    upload = owner.post("/api/v1/audit/upload", files={"file": ("sharing.csv", CSV, "text/csv")})
    assert upload.status_code == 200
    original = upload.json()["id"]
    next_audit = owner.post(f"/api/v1/audit/history/{original}/recheck", json={})
    assert next_audit.status_code == 201
    audit = next_audit.json()["id"]
    path = f"/api/v1/audit/history/{audit}"

    assert recipient.get(path).status_code == 404
    assert recipient.post(path + "/access", json={"email": viewer_email}).status_code == 404
    grant = owner.post(path + "/access", json={"email": email.upper()})
    assert grant.status_code == 201, grant.text
    assert grant.json()["user_id"] == recipient_id
    assert owner.post(path + "/access", json={"email": email}).json() == grant.json()
    assert owner.get(path + "/access").json() == [grant.json()]

    change = {"revision": 0, "tasks": {"test": {"owner": "Отдел ИТ"}}}
    assert owner.put(path + "/plan", json=change).status_code == 200
    shared = recipient.get(path + "/plan").json()
    assert not shared["editable"] and shared["tasks"]["test"]["owner"] == "Отдел ИТ"
    assert recipient.put(path + "/plan", json=change).status_code == 404
    assert recipient.get(path).json()["is_shared"] is True
    assert recipient.get("/api/v1/audit/latest").json()["id"] == audit
    assert [entry["id"] for entry in recipient.get("/api/v1/audit/history").json()] == [audit]
    assert recipient.get("/api/v1/stats/summary", params={"session_id": audit}).status_code == 200
    assert recipient.get(f"/api/v1/audit/history/{original}").status_code == 404
    assert recipient.post(path + "/comparison", json={}).status_code == 404
    assert recipient.post(path + "/recheck", json={}).status_code == 404
    assert recipient.get(path + "/access").status_code == 404
    assert recipient.post("/api/v1/assistant/conversations", json={"audit_session_id": audit}).status_code == 404
    assert viewer.get(path).status_code == 404

    assert owner.post(path + "/access", json={"email": viewer_email}).status_code == 201
    assert viewer.get(path).status_code == 200
    assert viewer.post(path + "/access", json={"email": email}).status_code == 403
    assert owner.delete(f"{path}/access/{recipient_id}").status_code == 204
    assert owner.delete(f"{path}/access/{recipient_id}").status_code == 204
    assert recipient.get(path).status_code == 404
    assert recipient.get("/api/v1/audit/history").json() == []
    assert recipient.get("/api/v1/stats/summary", params={"session_id": audit}).status_code == 404
    assert viewer.get(path).status_code == 200
    assert recipient.get(path + "/access/events").status_code == 404
    assert viewer.get(path + "/access/events").status_code == 403
    events = owner.get(path + "/access/events").json()
    assert [event["action"] for event in events] == ["revoked", "granted", "granted"]
    assert all(event["actor_id"] == owner_id for event in events)
    assert events[0]["recipient_id"] == recipient_id == events[-1]["recipient_id"]
