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


def test_showcase_scenario(monkeypatch):
    from app.core.config import settings
    from conftest import browser_client
    with browser_client() as client:
        monkeypatch.setattr(settings, "deployment_mode", "showcase")
        assert client.post("/api/v1/auth/showcase").status_code == 201
        client.headers["X-CSRF-Token"] = client.cookies["csrf_token"]
        history = "/api/v1/audit/history"
        source = client.get(history).json()[0]
        url = f"{history}/{source['id']}/scenario"
        shelf = url + "s"
        assert client.get(shelf).json() == []
        impact = client.post(url[:-8]+"software-impact",json={"department":"Инженеры","software":"AutoCAD"})
        assert impact.json()["matched"] == 8 and impact.json()["after"]["ready"] == 8
        assert client.post(url[:-8]+"restore").status_code == 409
        options = {"station":"DEMO-002", "prices":{"ram":3000, "cores":8000, "disk":4000}}
        def project(**kwargs):
            return client.post(url, json={"upgrade":{**options, **kwargs}}).json()
        single = project()
        assert single["after"] == [17,23,8]
        assert single["upgrade"]["cost"] == 3000 and single["upgrade"]["similar"] == 8
        assert project(scope="similar")["after"] == [24,16,8]
        limited = project(scope="budget",budget=8999)
        assert limited["after"] == [18,22,8] and limited["upgrade"]["cost"] == 6000
        assert sum(change["cost"] for change in limited["changes"]) == 6000
        assert limited["changes"][0]["hardware"]["ram"] == 4
        assert client.post(url, json={"upgrade":{**options,"targets":{"ram":1,"cores":4,"disk":120}}}).status_code == 422
        assert project(scope="budget",budget=0)["changes"] == []
        assert project(station="DEMO-005")["upgrade"]["after"] == 3
        assert client.post(url,json={"upgrade":{**options,"station":"INVALID"}}).status_code == 422
        assert client.post(shelf,json={"options":{"upgrade":options}}).json()[0]["upgrade_cost"] == 3000
        for size in range(10, 16):
            entry = {"options":{"ram":size},"price_kopecks":300000}
            assert client.post(shelf, json=entry).status_code == 200
        entry["price_kopecks"] = 200000
        saved_options = client.post(shelf, json=entry).json()
        assert [item["options"]["ram"] for item in saved_options] == [15,14,13,12,11]
        assert saved_options[0]["price_kopecks"] == 200000
        assert client.get(shelf).json() == saved_options
        assert client.post(shelf, json={"options":{"ram":8,"confirm":"a"*64}}).status_code == 422
        result = client.post(url, json={"ram": 32})
        assert result.status_code == 200, result.text
        preview = result.json()
        assert sum(preview["before"]) == sum(preview["after"]) == 48
        assert preview["changes"] and not preview["saved_id"]
        assert any(row["after"] != 1 for row in preview["changes"])
        assert client.post(url, json={"ram": 33, "confirm": preview["fingerprint"]}).status_code == 409
        assert client.get(history).json()[0]["id"] == source["id"]
        saved = client.post(url, json={"ram": 32, "confirm":preview["fingerprint"]}).json()
        assert saved["saved_id"] != source["id"]
        assert client.get(history + "/" + str(saved["saved_id"])).json()["source_audit_id"] == source["id"]
        lineage = client.post(history + "/" + str(saved["saved_id"]) + "/station-history",
                              json={"station":"DEMO-002"}).json()
        assert [item["ram_gb"] for item in lineage] == [32, 2]
        restored = client.post(f"{history}/{saved['saved_id']}/restore")
        assert restored.status_code == 201
        path = f"{history}/{restored.json()['id']}"
        check = client.post(path + "/station-history", json={"station":"DEMO-002"}).json()
        assert [item["ram_gb"] for item in check] == [2, 32, 2]
        assert client.get(path + "/scenarios").json() == []

def test_restricted_context_stream(monkeypatch):
    from uuid import uuid4
    import json
    from app.core.config import settings
    from app.services import assistant
    from conftest import browser_client

    with browser_client() as guest:
        monkeypatch.setattr(settings, "deployment_mode", "showcase")
        monkeypatch.setattr(settings, "assistant_cloud_public_enabled", True)
        monkeypatch.setattr(settings, "assistant_api_key", "test-only")
        monkeypatch.setattr(settings, "assistant_endpoint", "https://api.voidluv.com/v1")
        monkeypatch.setattr(settings, "assistant_model", "gpt-6.1-terra")
        monkeypatch.setattr(settings, "assistant_budget_usd", 1)
        assert guest.post("/api/v1/auth/showcase").status_code == 201
        guest.headers["X-CSRF-Token"] = guest.cookies["csrf_token"]
        prefix = "/api/v1/assistant"
        guest.put(prefix+"/privacy", json={"enabled":False})
        guest.put(prefix+"/registry-access", json={"enabled":True})
        audit_id = guest.get("/api/v1/audit/history").json()[0]["id"]
        chat = guest.post(prefix+"/conversations", json={"title":"Тест", "audit_session_id":audit_id}).json()
        def model(messages, endpoint, **kwargs):
            data = json.loads(messages[2]["content"].split(": ",1)[1])
            assert not data["evidence"] and not data.get("requested_rows")
            assert not data["audit"]["saved_blocker_rules"]
            return {"answer":{"message":"Сводка готова"},"citations":[]}, {}
        monkeypatch.setattr(assistant,"complete_json",model)
        response=guest.post(prefix+"/conversations/"+chat["id"]+"/turns/stream",
                            json={"request_id":str(uuid4()), "registry_model":True,
                                  "message":"ОЗУ DEMO-002", "context":{"documents":False, "rows":False,
                                                                       "rules":False, "history":False}})
        events=[json.loads(line[5:]) for line in response.text.splitlines() if line.startswith("data:")]
        assert events[-1]["result"]["response"]["message"] == "Сводка готова",events

        calls = []
        def budget(messages, endpoint, **kwargs):
            calls.append(1)
            if len(calls)==1:
                return {"plan_upgrades":{"department":"Офис","budget":8999}}, {}
            info = json.loads(messages[-1]["content"].split(": ",1)[1])
            assert info["cost"] == 6000 and info["count"] == 2
            return {"answer":{"message":"Два места"}}, {}
        monkeypatch.setattr(assistant,"complete_json",budget)
        turn = guest.post(prefix+"/conversations/"+chat["id"]+"/turns",
                          json={"request_id":str(uuid4()),"registry_model":True,"message":"Бюджет 8999 руб."}).json()
        assert turn["response"]["plan_proposal"]["step"]
        assert len(turn["response"]["diagram"]["nodes"]) == 4
        assert len(guest.get("/api/v1/audit/history").json()) == 1
        def software(messages, endpoint, **kwargs):
            if "Результат инструмента" not in messages[-1]["content"]:
                return {"software_impact":{"department":"Инженеры","software":"AutoCAD"}}, {}
            info = json.loads(messages[-1]["content"].split(": ",1)[1])
            assert info["department_waves_before"] == [8,0,8]
            assert info["department_waves_after"] == [16,0,0]
            assert info["machines_with_software"]["matched"] == info["first_wave_gain"] == 8
            return {"answer":{"message":"Восемь мест"}}, {}
        monkeypatch.setattr(assistant,"complete_json",software)
        projection = guest.post(prefix+"/conversations/"+chat["id"]+"/turns",json={
            "request_id":str(uuid4()),"registry_model":True,"message":"Проверь AutoCAD"}).json()
        assert "8 → 16" in projection["response"]["plan_proposal"]["step"]["criteria"]

        def restricted(messages, endpoint, **kwargs):
            if "Результат инструмента" in messages[-1]["content"]:
                assert "нужны разрешения" in messages[-1]["content"]
                return {"answer":{"message":"Расчёт недоступен"}}, {}
            return {"software_impact":{"department":"Инженеры","software":"AutoCAD"}}, {}
        monkeypatch.setattr(assistant,"complete_json",restricted)
        denied = guest.post(prefix+"/conversations/"+chat["id"]+"/turns",json={
            "request_id":str(uuid4()),"registry_model":True,"message":"Проверь программу",
            "context":{"rows":False,"rules":False}}).json()
        assert denied["response"]["message"] == "Расчёт недоступен"


def test_expiry_and_restore(monkeypatch):
    from datetime import datetime, timedelta
    from app.core.config import settings
    from app.core.database import SessionLocal
    from app.models import User, AuditSession
    from conftest import browser_client
    with browser_client() as a, browser_client() as b:
        monkeypatch.setattr(settings, "deployment_mode", "showcase")
        path = "/api/v1/auth/showcase"
        assert a.post(path).status_code == 201
        a.headers["X-CSRF-Token"] = a.cookies["csrf_token"]
        copy_id = a.post(path + "/restore").json()["id"]
        assert len(a.get("/api/v1/audit/history").json()) == 2
        uid = a.get("/api/v1/auth/me").json()["id"]
        with SessionLocal() as db:
            db.get(User,uid).demo_expires_at = datetime.utcnow()-timedelta(minutes=1)
            db.commit()
        assert a.get("/api/v1/audit/history").status_code == 401
        assert b.post(path).status_code == 201
        with SessionLocal() as db:
            assert db.get(User,uid) is None and db.get(AuditSession,copy_id) is None


def test_plan_persistence_and_versions(monkeypatch):
    from app.core.config import settings
    from conftest import browser_client
    with browser_client() as client:
        monkeypatch.setattr(settings, "deployment_mode", "showcase")
        assert client.post("/api/v1/auth/showcase").status_code == 201
        client.headers["X-CSRF-Token"] = client.cookies["csrf_token"]
        history = "/api/v1/audit/history"
        url = f"{history}/{client.get(history).json()[0]['id']}/plan"
        assert client.get(url).json() == {"revision": 0, "tasks": {}, "editable": True}
        change = {"revision": 0, "tasks": {"task": {"date": "2027-01-20", "owner": "ИТ"}}}
        assert client.put(url, json=change).status_code == 200
        assert client.put(url, json=change).status_code == 409
        assert client.get(url).json()["tasks"]["task"]["owner"] == "ИТ"
        assert client.put(url, json={"revision": 1, "tasks": {"task": {"date":"2027-02-30"}}}).status_code == 422
        assert client.post("/api/v1/auth/showcase").status_code == 201
        client.headers["X-CSRF-Token"] = client.cookies["csrf_token"]
        assert client.get(url).status_code == 404
        assert client.put(url, json=change).status_code == 404


def test_semantic_retrieval_without_shared_words():
    import os
    import pytest
    from app.services.material_ranking import rank_scores, lexical_scores
    if not os.getenv("MD_ENCODER_DIR"):
        pytest.skip("Needs the Docker encoder")
    query = "Как восстановить удалённые файлы?"
    passages = ["Возврат потерянных документов из резервной копии.", "Минимальная частота процессора."]
    assert lexical_scores(query, passages) == [0, 0]
    first, second = rank_scores(query, passages)
    assert first > second
    assert rank_scores("OFF-003", ["OFF-004"])[0] == 0


def test_native_registry_functions():
    from app.integrations.migration_provider import registry_call, registry_functions
    tool = {"name":"plan_upgrades","arguments":'{"budget":12000}'}
    assert len(registry_functions(True)) == 2
    for obj,mode in [({"output":[{"type":"function_call",**tool}]},True),
                     ({"choices":[{"message":{"tool_calls":[{"function":tool}]}}]},False)]:
        assert registry_call(obj, mode) == {"plan_upgrades":{"budget":12000}}
