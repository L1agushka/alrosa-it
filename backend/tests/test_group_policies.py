"""Behavioral regression tests for department policies and audit persistence."""
import uuid
import pytest
from fastapi.testclient import TestClient
from app.main import app
from app.core.database import SessionLocal
from app.models import GroupPolicy, AuditSession
from app.models.assistant import Conversation
from app.core.config import settings
from app.schemas.group_policy import PolicySettings


@pytest.fixture
def groups():
    names = ["test-" + uuid.uuid4().hex, "test-" + uuid.uuid4().hex]
    yield names
    with SessionLocal() as db:
        for session in db.query(AuditSession).filter(AuditSession.filename == "test_policy.csv").all():
            db.delete(session)
        db.query(GroupPolicy).filter(GroupPolicy.group_name.in_(names)).delete(synchronize_session=False)
        db.commit()


def set_policy(client, group, **changes):
    settings = PolicySettings().model_dump()
    settings.update(changes)
    response = client.put("/api/v1/criteria/groups/" + group, json=settings)
    assert response.status_code == 200, response.text
    return response.json()


def add_rule(client, group, status="blocker", pattern="special-app", weight=0):
    return client.post("/api/v1/policy/custom-rules", params={"group":group}, json={
        "pattern":pattern, "software_name":pattern, "status":status, "weight":weight,
    })


def upload(client, groups, software="special-app", ram=8):
    csv = "workstation_id,department,ram_gb,cpu_cores,disk_gb,installed_software\n"
    csv += "\n".join(f"WS-{i},{group},{ram},4,120,{software}" for i, group in enumerate(groups))
    response = client.post("/api/v1/audit/upload", files={"file":("test_policy.csv",csv,"text/csv")})
    assert response.status_code == 200, response.text
    return response.json()


def test_group_os_and_hardware_persist_and_apply_to_same_inventory(client, groups, monkeypatch):
    default_target = "Astra Linux Special Edition 1.7"
    targets = client.get("/api/v1/catalog/os").json()
    other_target = next(item["name"] for item in targets if item["name"] != default_target)
    params = {"group": groups[0]}
    saved = client.put("/api/v1/criteria/groups", params=params, json={"target_os": other_target, "minRam": 32})
    assert saved.status_code == 200, saved.text
    assert saved.json()["settings"]["target_os"] == other_target
    assert saved.json()["settings"]["minRam"] == 32
    for group in groups:
        assert add_rule(client, group, "native_ready").status_code == 200

    payload = upload(client, groups)
    rows = client.get(f"/api/v1/audit/history/{payload['id']}").json()["workstations"]
    assessments = {row["department"]: row["assessment"] for row in rows}
    assert assessments[groups[0]]["target_os_name"] == other_target
    assert "ОЗУ: 8 (требуется 32)" in assessments[groups[0]]["hardware_issues"]
    assert assessments[groups[1]]["target_os_name"] == default_target
    assert not assessments[groups[1]]["hardware_issues"]

    invalid = client.put("/api/v1/criteria/groups", params=params, json={"target_os": "Unknown operating system"})
    assert invalid.status_code == 422
    assert client.put("/api/v1/criteria/groups", params=params, json={"target_os": None, "minRam": 32}).status_code == 200
    again = client.post(f"/api/v1/audit/history/{payload['id']}/recheck", json={}).json()
    new_rows = client.get(f"/api/v1/audit/history/{again['id']}").json()["workstations"]
    assert all(row["assessment"]["target_os_name"] == default_target for row in new_rows)
    assert client.get(f"/api/v1/audit/history/{payload['id']}").json()["workstations"] == rows

    compare = client.post(f"/api/v1/audit/history/{again['id']}/comparison", json={}).json()
    assert compare["unchanged"] == 1
    changed, = compare["rows"]
    assert changed["kind"] == "details"
    assert changed["changed_fields"] == ["target_os"]
    assert changed["status_before"] == changed["status_after"]
    assert changed["target_os_before"] == other_target
    assert changed["target_os_after"] == default_target

    monkeypatch.setattr(settings, "assistant_local_model_enabled", False)
    created = client.post("/api/v1/assistant/conversations", json={"audit_session_id": payload["id"]})
    assert created.status_code == 201, created.text
    conversation = created.json()["id"]
    try:
        path = f"/api/v1/assistant/conversations/{conversation}"
        response = client.post(f"{path}/turns", json={"message": "Какие целевые ОС используются?", "request_id": str(uuid.uuid4())})
        assert response.status_code == 200, response.text
        turn = response.json()["id"]
        source = client.get(f"{path}/turns/{turn}/source").json()
        assert source["audit_id"] == payload["id"]
        assert {row["name"]: row["count"] for row in source["target_os_breakdown"]} == {default_target: 1, other_target: 1}
        scene = client.get(f"{path}/diagram/{turn}").json()["scene"]
        body = next(box["text"] for box in scene["pages"][0]["boxes"] if box["id"] == "body:target")
        target_text = " ".join(body.split())
        assert default_target in target_text and other_target in target_text
    finally:
        with SessionLocal.begin() as db:
            db.delete(db.get(Conversation, conversation))


def test_rule_csv_exports_and_imports_same_rules_without_formula_execution(client, groups):
    params = {"group": groups[0]}
    response = client.post("/api/v1/policy/custom-rules", params=params,
                           json={"pattern": "example", "software_name": "Example Tool", "note": "=комментарий"})
    rule = response.json()["rule"]
    changed = client.put(f"/api/v1/policy/custom-rules/{rule['id']}", params=params,
                         json={"pattern": "example", "software_name": "Example CAD", "note": "=комментарий"})
    assert changed.status_code == 200
    assert changed.json()["id"] == rule["id"]
    exported = client.get("/api/v1/policy/custom-rules/export.csv", params=params)
    assert "'=комментарий" in exported.content.decode("utf-8-sig")

    target = {"group": groups[1]}
    invalid = client.post("/api/v1/policy/custom-rules/upload", params=target,
                          files={"file": ("rules.csv", "pattern;software_name;weight\nnew;New;50\nother;Other;101", "text/csv")})
    assert invalid.status_code == 422
    assert not any(rule["pattern"] == "new" for rule in client.get("/api/v1/policy/custom-rules", params=target).json())
    uploaded = client.post("/api/v1/policy/custom-rules/upload", params=target,
                           files={"file": ("rules.csv", exported.content, "text/csv")})
    assert uploaded.status_code == 200, uploaded.text
    imported = next(rule for rule in uploaded.json()["rules"] if rule["pattern"] == "example")
    assert imported["software_name"] == "Example CAD"
    assert imported["note"] == "=комментарий"


def test_settings_revision_prevents_overwriting_another_save(client, groups):
    saved = set_policy(client, groups[0], minRam=8)
    settings_url = "/api/v1/criteria/groups"
    params = {"group": groups[0]}
    headers = {"If-Match": f'"{saved["settings_revision"]}"'}
    first = client.put(settings_url, params=params, headers=headers, json={**saved["settings"], "minRam": 16})
    assert first.status_code == 200
    stale = client.put(settings_url, params=params, headers=headers, json={**saved["settings"], "minDisk": 80})
    assert stale.status_code == 412
    current = next(item for item in client.get(settings_url).json() if item["group_name"] == groups[0])
    assert current["settings"]["minRam"] == 16
    assert current["settings"]["minDisk"] is None
    assert current["settings_revision"] == first.json()["settings_revision"]


def test_stale_rule_cannot_be_replaced_or_deleted(client, groups):
    params = {"group": groups[0]}
    create = {"pattern": "sample-cad", "software_name": "Sample CAD", "note": ""}
    added = client.post("/api/v1/policy/custom-rules", params=params, json=create).json()["rule"]
    rules = client.get("/api/v1/policy/custom-rules", params=params).json()
    stored = next(rule for rule in rules if rule["id"] == added["id"])
    headers = {"If-Match": f'"{stored["revision"]}"'}
    url = f"/api/v1/policy/custom-rules/{stored['id']}"
    assert client.put(url, params=params, headers=headers, json={**create, "note": "Reviewed"}).status_code == 200
    assert client.put(url, params=params, headers=headers, json={**create, "weight": 65}).status_code == 412
    assert client.delete(url, params=params, headers=headers).status_code == 412
    exported = client.get("/api/v1/policy/custom-rules/export", params=params).json()
    current = next(rule for rule in exported if rule["id"] == added["id"])
    assert current["note"] == "Reviewed"
    assert "revision" not in current


def test_rule_csv_reports_conflicts_and_preserves_empty_notes(client, groups):
    params = {"group": groups[0]}
    url = "/api/v1/policy/custom-rules"
    csv = "pattern;software_name;note\nsample-cad;Sample CAD;\nsample-pdf;Sample PDF;\n"
    files = {"file": ("rules.csv", csv, "text/csv")}
    first = client.post(url + "/upload", params=params, files=files)
    assert first.status_code == 200 and first.json()["added"] == 2
    changed = csv.replace("Sample PDF;", "Sample PDF;Новая практика")
    second = client.post(url + "/upload", params=params, files={"file": ("rules.csv", changed, "text/csv")})
    assert second.status_code == 200, second.text
    assert second.json()["unchanged"] == 1
    assert second.json()["conflict_count"] == 1
    assert second.json()["conflict_patterns"] == ["sample-pdf"]
    rules = client.get(url, params=params).json()
    assert all(rule["note"] == "" for rule in rules if rule["pattern"].startswith("sample-"))


def test_same_software_different_groups_and_history(client, groups):
    for group in groups:
        set_policy(client, group)
    assert add_rule(client, groups[0], "blocker").status_code == 200
    assert add_rule(client, groups[1], "native_ready").status_code == 200
    report = upload(client, groups)
    assert [w["wave"] for w in report["workstations"]] == [3, 1]
    assert report["workstations"][0]["score"] == 0  # zero-weight hard blockers still block
    history = client.get(f'/api/v1/audit/history/{report["id"]}').json()
    assert history["workstations"][0]["installed_software"] == ["special-app"]
    assert history["workstations"][0]["assessment"]["wave"] == 3
    set_policy(client, groups[1], minRam=32)
    history_again = client.get(f'/api/v1/audit/history/{report["id"]}').json()
    assert history_again["workstations"][1]["assessment"]["wave"] == 1
    repeated = client.post(f'/api/v1/audit/history/{report["id"]}/recheck', json={})
    assert repeated.status_code == 201, repeated.text
    assert repeated.json()['rules_version'] == 2
    with SessionLocal() as db:
        source = db.get(AuditSession, report['id'])
        new = db.get(AuditSession, repeated.json()['id'])
        assert source.id == new.source_audit_id
        assert source.rule_basis['policies'][groups[1]]['min_ram'] is None
        assert new.rule_basis['policies'][groups[1]]['min_ram'] == 32
    assert [w['wave'] for w in repeated.json()['workstations']] == [3, 2]
    comparison = client.post(f'/api/v1/audit/history/{repeated.json()["id"]}/comparison', json={})
    assert comparison.status_code == 200, comparison.text
    changes = comparison.json()
    assert changes['source_id'] == report['id']
    assert changes['counts'] == {'worse': 1, 'improved': 0, 'added': 0, 'removed': 0, 'details': 0}
    assert changes['unchanged'] == 1
    changed = changes['rows'][0]
    assert changed['workstation_id'] == 'WS-1'
    assert changed['status_before'] == 'ready' and changed['status_after'] == 'upgrade_required'
    assert changed['reasons_after'] == ['ОЗУ: 8 (требуется 32)']
    assert 'user_fullname' not in changed
    filtered = client.post(comparison.request.url, json={'search': groups[0]}).json()
    assert filtered['matching'] == 0 and filtered['counts']['worse'] == 1
    assert client.post(f'/api/v1/audit/history/{report["id"]}/comparison', json={}).status_code == 404


def test_independent_thresholds_and_zero_weight(client, groups):
    set_policy(client, groups[0], minRam=16, maxGap=100)
    set_policy(client, groups[1], minRam=4, maxGap=100)
    for group in groups:
        assert add_rule(client, group, "native_ready").status_code == 200
    report = upload(client, groups)
    assert [w["wave"] for w in report["workstations"]] == [2, 1]
    assert report["workstations"][0]["score"] == 30


def test_catalog_blocker_can_have_local_approved_exception(client, groups):
    for group in groups:
        set_policy(client, group)
    assert add_rule(client, groups[1], "native_ready", "autocad").status_code == 200
    report = upload(client, groups, software="AutoCAD")
    assert [w["wave"] for w in report["workstations"]] == [3, 1]


def test_rules_validation_import_and_delete_scope(client, groups):
    for group in groups:
        set_policy(client, group)
    first = add_rule(client, groups[0]).json()["rule"]
    assert add_rule(client, groups[0]).status_code == 409
    assert add_rule(client, groups[1]).status_code == 200
    assert client.delete("/api/v1/policy/custom-rules/" + first["id"], params={"group":groups[1]}).status_code == 404
    bad = client.post("/api/v1/policy/custom-rules", params={"group":groups[0]},
                      json={"pattern":"   ", "software_name":"test", "weight":-1})
    assert bad.status_code == 422
    assert client.get("/api/v1/policy/custom-rules").status_code == 422
    before = client.get("/api/v1/policy/custom-rules", params={"group":groups[0]}).json()
    res = client.post("/api/v1/policy/custom-rules/upload", params={"group":groups[0]},
                      files={"file":("rules.json",'[{"pattern":"new", "software_name":"New", "weight":"oops"}]',"application/json")})
    assert res.status_code == 422
    assert client.get("/api/v1/policy/custom-rules", params={"group":groups[0]}).json() == before


def test_unauthenticated_policy_access_is_rejected():
    with TestClient(app) as anonymous:
        assert anonymous.get("/api/v1/criteria/groups").status_code == 401
        assert anonymous.get("/api/v1/policy/custom-rules",params={"group":"Общий"}).status_code == 401


def test_viewer_can_read_but_cannot_change_policies(groups):
    from app.models import User, UserRole
    from app.core.security import hash_password
    email = uuid.uuid4().hex + "@test.example"
    with SessionLocal() as db:
        user = User(email=email, hashed_password=hash_password("test-password"),
                    full_name="Policy test viewer", role=UserRole.viewer, is_active=True)
        db.add(user)
        db.commit()
        user_id = user.id
    try:
        with TestClient(app) as viewer:
            login = viewer.post("/api/v1/auth/token", data={"username":email, "password":"test-password"})
            assert login.status_code == 200
            viewer.headers["Authorization"] = "Bearer " + login.json()["access_token"]
            assert viewer.get("/api/v1/criteria/groups").status_code == 200
            assert viewer.put("/api/v1/criteria/groups/" + groups[0], json=PolicySettings().model_dump()).status_code == 403
            assert add_rule(viewer, groups[0]).status_code == 403
    finally:
        with SessionLocal() as db:
            db.query(User).filter_by(id=user_id).delete()
            db.commit()

