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

def test_showcase_guests_can_revise_only_their_own_seeded_audits(monkeypatch):
    from uuid import uuid4

    from app.core.config import settings
    from conftest import browser_client

    with browser_client() as guest_a, browser_client() as guest_b:
        monkeypatch.setattr(settings, "deployment_mode", "showcase")
        for guest in (guest_a, guest_b):
            assert guest.post("/api/v1/auth/showcase").status_code == 201
            guest.headers["X-CSRF-Token"] = guest.cookies["csrf_token"]

        history = "/api/v1/audit/history"
        audit_a, audit_b = (guest.get(history).json()[0]["id"] for guest in (guest_a, guest_b))
        assert audit_a != audit_b
        assert guest_b.get(f"{history}/{audit_a}").status_code == 404

        prefix = "/api/v1/assistant/conversations"
        payload = {"title": "Учебная миграция", "audit_session_id": audit_a}
        assert guest_b.post(prefix, json=payload).status_code == 404
        chat = guest_a.post(prefix, json=payload)
        assert chat.status_code == 201, chat.text
        chat_path = f"{prefix}/{chat.json()['id']}"
        assert guest_b.get(f"{chat_path}/materials").status_code == 404
        initial = guest_a.get("/api/v1/assistant/materials").json()
        assert initial and initial == guest_a.get(f"{chat_path}/materials").json()

        def ask(message):
            response = guest_a.post(f"{chat_path}/turns", json={"request_id": str(uuid4()), "message": message})
            assert response.status_code == 200, response.text
            return response.json()

        lookup = ask("По материалам: что проверить после обновления ОЗУ на DEMO-002?")
        assert lookup["material_sources"][0]["name"] == "Учебный регламент.md"
        edit = ask("Установи ОЗУ 16 ГБ для места «DEMO-002»")
        apply_path = f"{chat_path}/changes/{edit['id']}"
        confirm = {"expected_base_audit_id": audit_a}
        assert guest_b.post(apply_path, json=confirm).status_code == 404
        applied = guest_a.post(apply_path, json=confirm)
        assert applied.status_code == 200, applied.text
        assert applied.json()["affected_rows"] == 1
        revised = applied.json()["audit_id"]
        assert guest_b.get(f"{history}/{revised}").status_code == 404

        def demo_ram(guest, audit):
            rows = guest.get(f"{history}/{audit}").json()["workstations"]
            assert len(rows) == 48
            return next(row["ram_gb"] for row in rows if row["workstation_ext_id"] == "DEMO-002")

        assert (demo_ram(guest_a, audit_a), demo_ram(guest_a, revised), demo_ram(guest_b, audit_b)) == (2, 16, 2)

        from app.services import assistant

        monkeypatch.setattr(settings, "assistant_cloud_public_enabled", True)
        monkeypatch.setattr(settings, "assistant_api_key", "test-only")
        monkeypatch.setattr(settings, "assistant_endpoint", "https://api.voidluv.com/v1")
        monkeypatch.setattr(settings, "assistant_model", "gpt-6.1-terra")
        monkeypatch.setattr(settings, "assistant_budget_usd", 1)
        monkeypatch.setattr(settings, "showcase_registry_turn_limit", 1)

        def terra(messages, endpoint, *, timeout, registry_tools):
            assert endpoint == settings.assistant_endpoint and registry_tools
            assert any("LibreOffice" in message["content"] for message in messages)
            return {"answer": {"message": "Проверьте ведомость и экспорт в PDF."},
                    "citations": ["source_1"]}, {}

        monkeypatch.setattr(assistant, "complete_json", terra)
        prefs = "/api/v1/assistant"
        assert guest_a.put(f"{prefs}/privacy", json={"enabled": False}).status_code == 200
        assert guest_a.put(f"{prefs}/registry-access", json={"enabled": True}).status_code == 200
        assert not guest_b.get(f"{prefs}/status").json()["registry_model_access"]
        request = {"request_id": str(uuid4()), "message": "Что проверить на DEMO-002 по регламенту?", "registry_model": True}
        answer = guest_a.post(f"{chat_path}/turns", json=request)
        assert answer.status_code == 200, answer.text
        assert answer.json()["status"] == "succeeded", answer.text
        assert answer.json()["material_sources"][0]["name"] == "Учебный регламент.md"
        request["request_id"] = str(uuid4())
        assert guest_a.post(f"{chat_path}/turns", json=request).status_code == 429

        monkeypatch.setattr(settings, "showcase_registry_turn_limit", 0)
        resumed = guest_a.post(f"{chat_path}/turns", json=request)
        assert resumed.status_code == 200, resumed.text
        assert resumed.json()["status"] == "succeeded", resumed.text
