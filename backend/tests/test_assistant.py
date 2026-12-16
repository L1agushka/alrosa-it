"""Real PostgreSQL and deterministic provider doubles; no paid calls in pytest."""
from uuid import uuid4
from decimal import Decimal
from xml.etree.ElementTree import fromstring
import httpx
import json
import pytest
from conftest import browser_client, sign_in
from pydantic import ValidationError
from sqlalchemy import select
from app.core.config import settings
from app.core.database import SessionLocal
from app.core.security import hash_password
from app.models import User, UserRole
from app.models.assistant import Conversation, AssistantBudget
from app.schemas.assistant import MigrationAnswer, MigrationDiagram
from app.integrations.migration_provider import ProviderError, decode_model_json, bounded_response_body
from app.services.migration_diagram import build_scene, export_drawio
from app.models import AuditSession
from app.schemas.assistant import InventoryChange
from app.services.inventory_edits import propose
from app.domain.audit import InventoryItem

ANSWER = {
    "message": "Уточним версии программ. Схема предварительная.",
    "questions": [{"id":"office", "text":"Какой офис используется?", "options":["Microsoft Office", "Другое"]}],
    "facts": ["Нужно подготовить переход"], "unknowns": ["Версия офиса"], "actions": ["Сверить рабочие сценарии"],
    "diagram": {"title":"Переход отдела", "nodes":[
        {"id":"current", "label":"Текущая среда", "stage":"current", "state":"known"},
        {"id":"target", "label":"Уточнить целевую ОС", "stage":"target", "state":"unknown"}],
        "edges":[{"source":"current", "target":"target", "label":"Проверить совместимость"}]},
}


@pytest.fixture
def assistant(client, monkeypatch):
    monkeypatch.setattr(settings, "assistant_local_model_enabled", True)
    monkeypatch.setattr(settings, "assistant_endpoint", "http://127.0.0.1:11434/v1")
    monkeypatch.setattr(settings, "assistant_api_key", "test-key-never-used")
    monkeypatch.setattr(settings, "assistant_budget_usd", 1)
    assert client.put("/api/v1/assistant/privacy", json={"enabled": False}).status_code == 200
    calls = []
    def provider(messages):
        calls.append(messages)
        return MigrationAnswer.model_validate(ANSWER), {"prompt_tokens":100,"completion_tokens":100}
    monkeypatch.setattr("app.services.assistant.complete_migration", provider)
    chat = client.post("/api/v1/assistant/conversations", json={"title":"Test migration"})
    assert chat.status_code == 201, chat.text
    id_ = chat.json()["id"]
    yield client, id_, calls
    client.put("/api/v1/assistant/privacy", json={"enabled": True})
    with SessionLocal.begin() as db:
        row = db.get(Conversation, id_)
        if row: db.delete(row)


def send(client, id_, message="Помоги подготовить переход отдела", request_id=None):
    return client.post(f"/api/v1/assistant/conversations/{id_}/turns",
                       json={"request_id":request_id or str(uuid4()),"message":message})


def test_dialogue_persists_questions_history_and_diagram(assistant):
    client, id_, calls = assistant
    first = send(client, id_)
    assert first.status_code == 200 and first.json()["status"] == "succeeded", first.text
    second = send(client, id_, "Используем Office 2019 и макросы")
    assert second.status_code == 200
    assert "Уточним версии" in calls[1][-2]["content"]
    data = client.get(f"/api/v1/assistant/conversations/{id_}").json()
    assert len(data["turns"]) == 2
    turn = first.json()["id"]
    diagram = client.get(f"/api/v1/assistant/conversations/{id_}/diagram/{turn}")
    assert diagram.status_code == 200 and diagram.json()["scene"]["pages"][0]["boxes"]
    download = client.get(f"/api/v1/assistant/conversations/{id_}/diagram/{turn}?download=true")
    assert fromstring(download.text).tag == "mxfile"


def test_idempotent_request_never_calls_provider_twice(assistant):
    client, id_, calls = assistant
    key = str(uuid4())
    a, b = send(client, id_, request_id=key), send(client, id_, request_id=key)
    assert a.json()["id"] == b.json()["id"]
    assert len(calls) == 1
    conflict = send(client,id_,message="Другое сообщение",request_id=key)
    assert conflict.status_code == 409 and len(calls) == 1


def test_conditions_versions_are_saved_and_used_by_offline_dialogue(assistant, monkeypatch):
    client, id_, calls = assistant
    path = f"/api/v1/assistant/conversations/{id_}/conditions"
    conditions = {key: {'status': 'unknown', 'detail': ''} for key in ('target', 'software', 'workflows', 'peripherals', 'integrations')}
    conditions['software'] = {'status': 'confirmed', 'detail': 'Проверена версия DemoCAD на стенде.'}
    command = {'expected_revision': 0, 'expected_audit_id': None, 'conditions': conditions}
    assert client.get(path).json() == {'audit_id': None, 'versions': []}
    first = client.put(path, json=command)
    assert first.status_code == 200 and first.json()['revision'] == 1
    assert client.put(path, json=command).status_code == 409
    command['expected_revision'] = 1
    assert client.put(path, json=command).json()['revision'] == 1
    conditions['target'] = {'status': 'confirmed', 'detail': ''}
    assert client.put(path, json=command).status_code == 422
    conditions['target']['detail'] = 'Проверена Astra Linux SE.'
    conditions['steps'] = [{'id': 'pilot-print', 'title': 'Проверить печать', 'owner': 'ИТ', 'status': 'planned'}]
    second = client.put(path, json=command)
    assert second.json()['revision'] == 2
    versions = client.get(path).json()['versions']
    assert [row['revision'] for row in versions] == [2, 1]
    assert versions[1]['conditions']['target']['status'] == 'unknown'
    assert versions[1]['conditions']['steps'] == []
    assert versions[0]['conditions']['steps'][0]['title'] == 'Проверить печать'
    monkeypatch.setattr(settings, 'assistant_local_model_enabled', False)
    answer = send(client, id_, 'Обнови план миграции').json()['response']
    assert {question['id'] for question in answer['questions']} == {'workflows', 'peripherals', 'integrations'}
    assert not calls


def test_clarifications_only_map_saved_questions_and_keep_plan_unsaved(assistant, monkeypatch):
    client, chat_id, calls = assistant
    monkeypatch.setattr(settings, 'assistant_local_model_enabled', False)
    first = send(client, chat_id, 'Составь план перехода').json()
    path = f'/api/v1/assistant/conversations/{chat_id}'
    command = {
        'request_id': str(uuid4()), 'message': 'Ответы',
        'clarification': {'turn_id': first['id'], 'answers': {'software': 'Проверить DemoCAD', 'peripherals': 'Пока не знаю'}},
    }
    result = client.post(path + '/turns', json=command)
    assert result.status_code == 200, result.text
    assert result.json()['condition_suggestions'] == {'software': 'Проверить DemoCAD'}
    assert 'Какие программы' in result.json()['prompt']
    assert client.get(path + '/conditions').json()['versions'] == []
    assert client.get(path).json()['turns'][-1]['condition_suggestions'] == {'software': 'Проверить DemoCAD'}
    command['clarification']['answers'] = {'target': 'Программа не спрашивалась'}
    assert client.post(path + '/turns', json=command).status_code == 422
    command['cloud_task'] = 'plan'
    assert client.post(path + '/turns', json=command).status_code == 422 and not calls


def test_materials_are_versioned_and_offline_answers_keep_original_excerpt(assistant, monkeypatch):
    client, chat_id, calls = assistant
    path = f'/api/v1/assistant/conversations/{chat_id}/materials'
    monkeypatch.setattr(settings, 'assistant_local_model_enabled', False)
    first = client.post(path, files={'file': ('guide.md', 'Печать: первый стенд'.encode())}).json()
    turn = send(client, chat_id, 'По материалам: проверка печати').json()
    assert turn['material_sources'][0]['id'] == first['id']
    assert turn['material_sources'][0]['line'] == 1
    second = client.post(path, files={'file': ('guide.md', 'Печать: второй стенд'.encode())}).json()
    newer = send(client, chat_id, 'По материалам: проверка печати').json()
    assert [item['id'] for item in newer['material_sources']] == [second['id']]
    stored = client.get(f'/api/v1/assistant/conversations/{chat_id}').json()['turns'][0]
    assert stored['material_sources'][0]['excerpt'] == 'Печать: первый стенд'
    assert len(client.get(path).json()) == 2 and not calls
    assert client.post(path, files={'file': ('bad.html', b'<b>HTML</b>')}).status_code == 422


def test_failed_provider_is_saved_without_fictional_answer(assistant, monkeypatch):
    client, id_, _ = assistant
    def fail(messages): raise ProviderError("provider_unavailable")
    monkeypatch.setattr("app.services.assistant.complete_migration", fail)
    result = send(client, id_).json()
    assert result["status"] == "failed" and result["response"] is None
    assert result["error_code"] == "provider_unavailable"


def test_cloud_endpoint_uses_offline_mode_without_sending_sensitive_text(assistant, monkeypatch):
    client, id_, calls = assistant
    monkeypatch.setattr(settings, "assistant_endpoint", "https://polza.ai/api/v1")
    response = send(client, id_, "Секретное имя сотрудника Иван Петров")
    assert response.status_code == 200 and not calls
    assert response.json()["response"]["diagram"]
    from app.integrations.migration_provider import complete_migration
    with pytest.raises(ProviderError, match="model_endpoint_forbidden"):
        complete_migration([{"role": "user", "content": "private"}])


@pytest.mark.parametrize("endpoint,model,path", [
    ("https://polza.ai/api/v1", "openai/gpt-6-luna", "/chat/completions"),
    ("https://api.voidluv.com/v1", "gpt-6.1-terra", "/responses"),
])
def test_cloud_mode_constructs_request_from_allowlisted_values(editable, monkeypatch, endpoint, model, path):
    client, chat_id, base, _ = editable
    conditions = {key: {'status': 'unknown', 'detail': ''} for key in ('target', 'software', 'workflows', 'peripherals', 'integrations')}
    conditions['integrations'] = {'status': 'verify', 'detail': 'PRIVATE-INTEGRATION'}
    saved = client.put(f'/api/v1/assistant/conversations/{chat_id}/conditions', json={
        'expected_revision': 0, 'expected_audit_id': base, 'conditions': conditions,
    })
    assert saved.status_code == 200
    material = client.post(f'/api/v1/assistant/conversations/{chat_id}/materials', files={
        'file': ('private-policy.md', b'PRIVATE-MATERIAL SECRET-DEVICE'),
    })
    assert material.status_code == 201
    monkeypatch.setattr(settings, 'assistant_cloud_public_enabled', True)
    monkeypatch.setattr(settings, 'assistant_endpoint', endpoint)
    monkeypatch.setattr(settings, 'assistant_model', model)
    monkeypatch.setattr(settings, 'assistant_cloud_proxy', 'socks5h://host.docker.internal:20808')
    captured = []
    rate_limited = False
    real_client = httpx.Client

    def capture(request):
        assert str(request.url) == endpoint + path
        captured.append(json.loads(request.content))
        if rate_limited:
            return httpx.Response(429)
        if path == "/responses":
            return httpx.Response(200, json={
                "status": "completed", "output": [
                    {"type": "reasoning", "summary": []},
                    {"type": "message", "role": "assistant",
                     "content": [{"type": "output_text", "text": json.dumps(ANSWER)}]},
                ], "usage": {"input_tokens": 14, "output_tokens": 26, "total_tokens": 40},
            })
        return httpx.Response(200, json={'choices': [{'message': {'content': json.dumps(ANSWER)}}]})

    def client_factory(**kwargs):
        assert kwargs['follow_redirects'] is False
        assert kwargs['trust_env'] is False
        assert kwargs.pop('proxy') == 'socks5h://host.docker.internal:20808'
        return real_client(transport=httpx.MockTransport(capture), **kwargs)

    monkeypatch.setattr('app.integrations.migration_provider.httpx.Client', client_factory)
    from app.integrations.migration_provider import complete_migration
    monkeypatch.setattr('app.services.assistant.complete_migration', complete_migration)
    route = f'/api/v1/assistant/conversations/{chat_id}/turns'
    response = client.post(route, json={'request_id': str(uuid4()), 'cloud_task': 'plan',
        'message': 'PRIVATE-EMPLOYEE SECRET-DEVICE secret-register.csv'})
    assert response.status_code == 200 and response.json()['status'] == 'succeeded'
    assert len(captured) == 1
    assert captured[0]["model"] == model
    if path == "/responses":
        assert captured[0]["store"] is False
        assert captured[0]["text"] == {"format": {"type": "json_object"}}
        assert "provider" not in captured[0]
        messages = captured[0]["input"]
    else:
        assert captured[0]["provider"] == {"only": ["openai"], "allow_fallbacks": False}
        messages = captured[0]["messages"]
    assert captured[0]["reasoning"] == {"effort": "low"}
    payload = str(messages)
    for private in ('PRIVATE-EMPLOYEE', 'SECRET-DEVICE', 'PRIVATE-INTEGRATION', 'PRIVATE-MATERIAL', 'private-policy.md', 'secret-register.csv', 'assistant_edit_test.csv', 'EDIT-1', 'test-edit-'):
        assert private not in payload
    assert messages[-1] == {'role': 'user', 'content': 'Задача: предложи шаги миграции.'}
    assert response.json()['response']['changes'] == []
    rate_limited = True
    limited = client.post(route, json={'request_id': str(uuid4()), 'cloud_task': 'plan', 'message': 'Общий план'})
    assert limited.json()['error_code'] == 'provider_rate_limited'
    assert len(captured) == 2


def test_durable_budget_reservation_blocks_calls(assistant, monkeypatch):
    client, id_, calls = assistant
    monkeypatch.setattr(settings, "assistant_budget_usd", 0.00000001)
    response = send(client, id_)
    assert response.status_code == 429 and not calls


def test_conversations_and_diagrams_are_private_even_from_other_admin(assistant):
    client, id_, calls = assistant
    with SessionLocal.begin() as db:
        user = User(email=uuid4().hex+"@example.test", full_name="Another admin", role=UserRole.admin,
                    hashed_password=hash_password("test-secret"), is_active=True)
        db.add(user); db.flush(); user_id, email = user.id, user.email
    try:
        with browser_client() as other:
            assert sign_in(other, email, "test-secret").status_code == 200
            assert other.get(f'/api/v1/assistant/conversations/{id_}').status_code == 404
            assert other.get(f'/api/v1/assistant/conversations/{id_}/conditions').status_code == 404
            assert other.get(f'/api/v1/assistant/conversations/{id_}/materials').status_code == 404
            assert send(other,id_).status_code == 404
            assert all(row['id'] != id_ for row in other.get('/api/v1/assistant/conversations').json())
            assert not calls
    finally:
        with SessionLocal.begin() as db: db.delete(db.get(User,user_id))


@pytest.mark.parametrize("raw", ['{"a":1,"a":2}', '{"a":NaN}', '[]', '{"a":"\\u0000"}'])
def test_reused_json_decoder_rejects_ambiguous_data(raw):
    with pytest.raises(ProviderError): decode_model_json(raw)


def test_reused_bounded_transport_rejects_oversized_body():
    with pytest.raises(ProviderError):
        bounded_response_body(httpx.Response(200, content=b'x'*(2*1024*1024+1)))


def test_diagram_contract_rejects_broken_references_and_escapes_xml():
    bad = {**ANSWER['diagram'], "edges":[{"source":"missing","target":"target"}]}
    with pytest.raises(ValidationError): MigrationDiagram.model_validate(bad)
    diagram = MigrationDiagram.model_validate(ANSWER['diagram'])
    diagram.nodes[0].label = '<script>alert("x")</script>'
    xml = export_drawio(diagram)
    assert '<script>' not in xml and '&lt;script&gt;' in xml
    assert build_scene(diagram)['pages'][0]['width'] == 864


@pytest.fixture
def editable(assistant, monkeypatch):
    client, id_, calls = assistant
    group = 'test-edit-' + uuid4().hex
    csv = ('workstation_id,department,ram_gb,cpu_cores,disk_gb,installed_software\n'
           + f'EDIT-1,{group},8,4,120,Unknown\nEDIT-2,{group},8,4,120,Unknown\n')
    audit = client.post('/api/v1/audit/upload', files={'file':('assistant_edit_test.csv',csv)}).json()
    attached = client.put(f'/api/v1/assistant/conversations/{id_}/audit',json={'expected_base_audit_id':audit['id']})
    assert attached.status_code == 200
    monkeypatch.setattr(settings, "assistant_local_model_enabled", False)
    turn = send(client,id_,f'Установи ОЗУ 16 ГБ для подразделения "{group}"').json()
    assert turn['status'] == 'succeeded', turn
    assert not calls
    yield client,id_,audit['id'],turn['id']
    with SessionLocal.begin() as db:
        # Conversation cleanup belongs to the outer fixture. Detach references first.
        from app.models.assistant import AssistantTurn
        for item in db.scalars(select(AssistantTurn).where(AssistantTurn.conversation_id == id_)):
            item.base_audit_id = item.applied_audit_id = None
        chat = db.get(Conversation,id_)
        chat.audit_session_id = None
        db.flush()
        for row in db.scalars(select(AuditSession).where(AuditSession.filename.in_(['assistant_edit_test.csv','assistant_'+turn['id'][:8]+'.csv']))):
            db.delete(row)
        from app.models import GroupPolicy
        policy = db.scalar(select(GroupPolicy).where(GroupPolicy.group_name == group))
        if policy: db.delete(policy)


def test_registry_model_reads_scoped_rows_and_returns_checked_proposal(editable, monkeypatch):
    client, chat, base, _ = editable
    monkeypatch.setattr(settings, "assistant_endpoint", "https://api.voidluv.com/v1")
    monkeypatch.setattr(settings, "assistant_cloud_public_enabled", True)
    prefix = f"/api/v1/assistant/conversations/{chat}"
    prompt = {"request_id": str(uuid4()), "message": "Для EDIT-1 уточни ОЗУ и предложи 32 ГБ", "registry_model": True}
    assert client.post(prefix + "/turns", json=prompt).status_code == 403
    assert client.put("/api/v1/assistant/registry-access", json={"enabled": True}).json() == {"enabled": True}
    assert client.get("/api/v1/assistant/status").json()["registry_model_external"] is True
    material = client.post(prefix + "/materials", files={"file": ("requirements.txt", "Требования: ОЗУ для рабочего места EDIT-1 — 32 ГБ.")})
    assert material.status_code < 300, material.text
    calls = []

    def complete(messages, endpoint, *, timeout, registry_tools=False):
        calls.append(list(messages))
        assert endpoint == "https://api.voidluv.com/v1"
        assert registry_tools
        if len(calls) == 1:
            assert '"ref":"source_1"' in str(messages)
            assert "user_fullname" not in messages[1]["content"]
            prepared = json.loads(messages[1]["content"].split(": ", 1)[1])["requested_rows"]
            assert [row["workstation_id"] for row in prepared["rows"]] == ["EDIT-1"]
            return {"read_rows": {"workstation_ids": ["EDIT-1"], "software": "unknown", "ram_below_gb": 16}}, {}
        result = json.loads(messages[-1]["content"].split(": ", 1)[1])
        assert result["matched"] == 1 and result["next_offset"] is None
        row, = result["rows"]
        assert row["workstation_id"] == "EDIT-1" and row["ram_gb"] == 8 and "user_fullname" not in row
        return {"answer": {"message": "У EDIT-1 было 8 ГБ. Предлагаю 32 ГБ.", "changes": [
            {"reason": "Уточнение по материалам", "selector": {"workstation_ids": ["EDIT-1"]}, "updates": {"ram_gb": 32}}
        ]}, "citations": ["source_1"]}, {}

    monkeypatch.setattr("app.services.assistant.complete_json", complete)
    response = client.post(prefix + "/turns", json=prompt)
    turn = response.json()
    assert turn["status"] == "succeeded", response.text
    assert len(calls) == 2 and turn["registry_model"]
    assert turn["material_sources"][0]["name"] == "requirements.txt"
    preview = client.get(prefix + f"/changes/{turn['id']}").json()
    assert preview["affected_rows"] == 1
    assert client.get(f"/api/v1/audit/history/{base}").json()["workstations"][0]["ram_gb"] == 8
    assert client.post(prefix + "/turns", json=prompt).json()["id"] == turn["id"]
    assert len(calls) == 2

    client.put("/api/v1/assistant/privacy", json={"enabled": True}).raise_for_status()
    client.put("/api/v1/assistant/privacy", json={"enabled": False}).raise_for_status()
    assert client.get("/api/v1/assistant/status").json()["registry_model_access"] is False
    assert client.post(prefix + "/turns", json={**prompt, "request_id": str(uuid4())}).status_code == 403
    assert len(calls) == 2


def test_registry_reply_rejects_unknown_source_and_personal_field():
    from app.services.registry_assistant import analyse

    def reject(reply, code):
        with pytest.raises(ProviderError, match=code):
            analyse([], {}, lambda _: (reply, {}), lambda _: pytest.fail("unexpected registry read"))

    reject({"answer": {"message": "Итог"}, "citations": ["source_99"]}, "provider_unauthorized_citation")
    reject({"answer": {"message": "Итог", "changes": [{"reason": "Правка", "selector": {"workstation_ids": ["EDIT-1"]},
            "updates": {"user_fullname": "Тест"}}]}}, "registry_model_personal_field")


def test_registry_read_discards_premature_answer():
    from app.integrations.migration_provider import decode_registry_reply

    read = '{"read_rows":{"workstation_ids":["OFF-003"]}}'
    answer = '{"answer":{"message":"Преждевременный ответ"},"citations":[]}'
    assert decode_registry_reply(read + answer) == {"read_rows": {"workstation_ids": ["OFF-003"]}}
    assert decode_registry_reply(read + read) == {"read_rows": {"workstation_ids": ["OFF-003"]}}
    assert decode_registry_reply(answer + answer) == {"answer": {"message": "Преждевременный ответ"}, "citations": []}
    other_read = read.replace('OFF-003', 'OFF-004')
    assert decode_registry_reply(read + other_read) == {"read_rows": {"workstation_ids": ["OFF-003"]}}
    assert decode_registry_reply(read + 'extra') == {"read_rows": {"workstation_ids": ["OFF-003"]}}
    for value in (answer + read, answer + answer + answer, answer + 'extra'):
        with pytest.raises(ProviderError, match="provider_invalid_rag_json"):
            decode_registry_reply(value)
    with pytest.raises(ProviderError, match="provider_invalid_rag_json"):
        decode_model_json(read + answer)


def test_prompt_edit_preview_apply_and_idempotency(editable):
    client,id_,base,turn = editable
    before = client.get(f'/api/v1/audit/history/{base}').json()
    assert all(row['ram_gb'] == 8 for row in before['workstations'])
    path=f'/api/v1/assistant/conversations/{id_}/changes/{turn}'
    preview = client.get(path).json()
    assert preview['affected_rows'] == 2
    assert sum(preview["impact"]["before"]) == sum(preview["impact"]["after"]) == 2
    stale = client.post(path, json={"expected_base_audit_id":base,"expected_impact":"0"*64})
    assert stale.status_code == 409
    assert client.get(path).json()["impact"] == preview["impact"]
    assert preview['sample'][0]['fields'] == [{'field':'ram_gb','before':8,'after':16}]
    result = client.post(path,json={'expected_base_audit_id':base,'expected_impact':preview['impact']['token']})
    assert result.status_code == 200,result.text
    new_id=result.json()['audit_id']
    assert new_id != base
    assert all(row['ram_gb'] == 16 for row in client.get(f'/api/v1/audit/history/{new_id}').json()['workstations'])
    assert all(row['ram_gb'] == 8 for row in client.get(f'/api/v1/audit/history/{base}').json()['workstations'])
    scene = client.get(f'/api/v1/assistant/conversations/{id_}/diagram/{turn}').json()['scene']
    source = next(box for box in scene['pages'][0]['boxes'] if box['id'] == 'body:inventory')
    assert f'№{base}' in source['text']
    assert scene['pages'][0]['id'] == 'migration-map'
    source = client.get(f'/api/v1/assistant/conversations/{id_}/turns/{turn}/source').json()
    assert source['audit_id'] == base
    assert set(source) == {'audit_id', 'target_os', 'rules_version', 'summary', 'target_os_breakdown'}
    assert sum(target['count'] for target in source['target_os_breakdown']) == 2
    again=client.post(path,json={'expected_base_audit_id':base})
    assert again.json()['audit_id'] == new_id
    assert again.json()['already_applied'] is True


def test_apply_failure_rolls_back_new_audit(editable,monkeypatch):
    client,id_,base,turn=editable
    from app.repositories.assistant import AssistantRepository
    def fail(*args): raise RuntimeError('simulated binding failure')
    monkeypatch.setattr(AssistantRepository,'bind_applied',fail)
    with browser_client(raise_server_exceptions=False) as http:
        http.cookies.update(client.cookies)
        response=http.post(f'/api/v1/assistant/conversations/{id_}/changes/{turn}',
            headers=dict(client.headers),json={'expected_base_audit_id':base})
    assert response.status_code == 500
    with SessionLocal() as db:
        assert db.scalar(select(AuditSession).where(AuditSession.filename == 'assistant_'+turn[:8]+'.csv')) is None
        assert db.get(Conversation,id_).audit_session_id == base


def test_stale_prompt_edit_is_rejected(editable):
    client,id_,base,turn=editable
    response=client.post(f'/api/v1/assistant/conversations/{id_}/changes/{turn}',json={'expected_base_audit_id':base+1})
    assert response.status_code == 409


def test_department_move_uses_preview_and_preserves_original_inventory(editable):
    client, id_, base, _ = editable
    path = f'/api/v1/assistant/conversations/{id_}'
    group = 'Новый отдел ' + uuid4().hex
    assert client.post('/api/v1/criteria/groups', json={'name': group}).status_code == 201
    response = client.post(path + '/turns', json={'request_id': str(uuid4()), 'message': 'Перенос места',
        'department_move': {'workstation_id': 'EDIT-1', 'destination': group}})
    assert response.status_code == 200, response.text
    change_path = f'{path}/changes/{response.json()["id"]}'
    assert client.get(change_path).json()['affected_rows'] == 1
    applied = client.post(change_path, json={'expected_base_audit_id': base})
    assert applied.status_code == 200, applied.text
    assert client.get(path + '/inventory').json()['rows'][0]['department'] == group
    assert client.get(f'/api/v1/audit/history/{base}').json()['workstations'][0]['department'] != group


def test_other_viewer_cannot_read_registry_or_derived_statistics(editable):
    _, _, audit_id, _ = editable
    email = f"{uuid4().hex}@example.test"
    with SessionLocal.begin() as db:
        user = User(email=email, full_name="Viewer", role=UserRole.viewer,
                    hashed_password=hash_password("test-secret"), is_active=True)
        db.add(user)
        db.flush()
        user_id = user.id
    try:
        with browser_client() as other:
            assert sign_in(other, email, 'test-secret').status_code == 200
            for path in (f'/audit/history/{audit_id}', f'/stats/summary?session_id={audit_id}'):
                response = other.get('/api/v1' + path)
                assert response.status_code == 404
                assert response.headers['Cache-Control'] == 'no-store'
            comparison = other.post(f'/api/v1/audit/history/{audit_id}/comparison', json={})
            assert comparison.status_code == 404 and comparison.headers['Cache-Control'] == 'no-store'
            assert other.get('/api/v1/audit/history').json() == []
            assert other.get('/api/v1/audit/latest').json() is None
            assert other.post(f'/api/v1/audit/history/{audit_id}/recheck', json={}).status_code == 403
    finally:
        with SessionLocal.begin() as db:
            db.delete(db.get(User, user_id))


def test_prompt_edit_does_not_allow_arbitrary_fields_or_unknown_ids():
    with pytest.raises(ValidationError):
        InventoryChange.model_validate({'reason':'x','selector':{'department':'Office'},'updates':{'role':'admin'}})
    change=InventoryChange.model_validate({'reason':'x','selector':{'workstation_ids':['MISSING']},'updates':{'ram_gb':16}})
    from app.domain.errors import AuditError
    with pytest.raises(AuditError,match='номера'):
        propose((InventoryItem('WS','Office',8,4,120,()),),[change])


def test_migration_path_is_ordered_and_exports_grouped_nodes():
    diagram=MigrationDiagram.model_validate({
        'layout':'migration_path','title':'Переход отдела',
        'nodes':[{'id':stage,'label':label,'stage':stage,'state':'proposed'} for stage,label in (
            ('current','Windows и текущий офис'),('checks','Проверить форматы и макросы'),
            ('preparation','Подготовить замену ПО'),('target','Astra Linux и Р7-Офис'))],
        'edges':[],
    })
    scene=build_scene(diagram)['pages'][0]
    assert scene['width']==480 and len(scene['edges'])==3
    assert all(edge['points'][0][0] == edge['points'][1][0] for edge in scene['edges'])
    xml=fromstring(export_drawio(diagram))
    cells={cell.attrib['id']:cell for cell in xml.iter('mxCell')}
    assert cells['title:current'].attrib['parent']=='node:current'
    assert cells['edge:0'].attrib['source']=='node:current'
    bad=diagram.model_dump()
    bad['edges']=[{'source':'target','target':'current'}]
    with pytest.raises(ValidationError): MigrationDiagram.model_validate(bad)


def test_infographic_uses_audit_counts_and_exports_all_views():
    diagram = MigrationDiagram.model_validate(ANSWER['diagram'])
    context = {'audit_id': 42, 'distribution': [
        {'department': 'Инженеры', 'status': 'ready', 'count': 3},
        {'department': 'Инженеры', 'status': 'blocked', 'count': 7},
        {'department': 'Офис', 'status': 'upgrade_required', 'count': 5},
        {'department': 'Офис', 'status': 'unassessed', 'count': 1}],
        'obstacles': [{'reason': 'CAD требует проверки', 'workstations': 7}]}
    scene = build_scene(diagram, context)
    assert len(scene['pages']) == 5
    route = {box['id']: box for box in scene['pages'][0]['boxes']}
    assert route['title:inventory']['text'] == 'Реестр · 16 мест'
    assert route['title:blocked']['text'] == '7 мест'
    assert len(scene['pages'][0]['edges']) == 10
    queue = {box['id']: box for box in scene['pages'][1]['boxes']}
    assert '16 рабочих мест' in queue['source']['text']
    assert queue['count:blocked']['text'] == '7'
    assert queue['count:unassessed']['text'] == '1'
    assert queue['bar:blocked']['width'] == 424 * 7 / 16
    obstacles = {box['id']: box for box in scene['pages'][2]['boxes']}
    assert obstacles['affected:0']['text'] == '7 мест'
    for page in scene['pages']:
        assert len({box['id'] for box in page['boxes']}) == len(page['boxes'])
        assert all(box['x'] + box['width'] <= page['width'] for box in page['boxes'])
        assert all(box['y'] + box['height'] <= page['height'] for box in page['boxes'])
    exported = fromstring(export_drawio(diagram, context))
    assert len(exported.findall('diagram')) == 5
    assert exported.find('diagram/mxGraphModel').attrib['pageWidth'] == '960'


@pytest.mark.parametrize("mode", ["production", "showcase"])
def test_external_provider_is_disabled_outside_demo(assistant, monkeypatch, mode):
    client, chat_id, calls = assistant
    monkeypatch.setattr(settings, "deployment_mode", mode)
    monkeypatch.setattr(settings, "assistant_cloud_public_enabled", True)
    monkeypatch.setattr(settings, "assistant_endpoint", "https://polza.ai/api/v1")
    from app.integrations.migration_provider import CloudBrief, complete_migration
    response = client.post(f"/api/v1/assistant/conversations/{chat_id}/turns", json={
        "request_id": str(uuid4()), "cloud_task": "plan", "message": "Служебные данные",
    })
    assert response.status_code == 503
    assert not calls
    with pytest.raises(ProviderError, match="model_endpoint_forbidden"):
        complete_migration(CloudBrief(task="plan"))


def test_public_software_lookup_only_sends_curated_product(editable, monkeypatch):
    client, _, _, _ = editable
    monkeypatch.setattr(settings, "assistant_cloud_public_enabled", True)
    monkeypatch.setattr(settings, "assistant_endpoint", "https://polza.ai/api/v1")
    captured = []

    def capture(brief):
        from app.integrations.migration_provider import cloud_messages
        captured.extend(cloud_messages(brief))
        return MigrationAnswer(message="Проверьте форматы файлов"), {}

    monkeypatch.setattr("app.services.assistant.complete_migration", capture)
    path = "/api/v1/assistant/public-software"
    assert client.get(path).json()["autocad"] == "AutoCAD"
    assert client.post(path, json={"product": "SECRET-DEVICE"}).status_code == 422
    assert client.post(path, json={"product": "autocad", "query": "SECRET"}).status_code == 422
    assert not captured
    result = client.post(path, json={"product": "autocad"})
    assert result.status_code == 200 and result.json() == {"message": "Проверьте форматы файлов"}
    assert captured[-1]["content"] == "Подбери варианты для публичного продукта AutoCAD."
    monkeypatch.setattr(settings, "deployment_mode", "production")
    assert client.get(path).json() == {}
    assert client.post(path, json={"product": "autocad"}).status_code == 503


def test_account_privacy_blocks_all_models_and_preserves_offline_assistant(assistant, monkeypatch):
    client, chat_id, calls = assistant
    assert client.get("/api/v1/assistant/status").json()["mode"] == "local_model"
    assert client.put("/api/v1/assistant/privacy", json={"enabled": "true"}).status_code == 422
    assert client.put("/api/v1/assistant/privacy", json={"enabled": True}).json() == {"enabled": True}
    status = client.get("/api/v1/assistant/status").json()
    assert status["privacy_mode"] is True and status["mode"] == "offline"
    assert send(client, chat_id, "Секретная метка учебного теста").json()["response"]["diagram"]
    monkeypatch.setattr(settings, "assistant_endpoint", "https://polza.ai/api/v1")
    monkeypatch.setattr(settings, "assistant_cloud_public_enabled", True)
    assert client.get("/api/v1/assistant/public-software").json() == {}
    assert client.post("/api/v1/assistant/public-software", json={"product": "autocad"}).status_code == 503
    assert not calls
    # A separate authenticated account keeps its own setting.
    with SessionLocal.begin() as db:
        other = User(email=uuid4().hex + "@example.test", full_name="Other user", role=UserRole.viewer,
                     hashed_password=hash_password("test-secret"), is_active=True)
        db.add(other)
        db.flush()
        other_email = other.email
    with browser_client() as second:
        assert sign_in(second, other_email, "test-secret").status_code == 200
        assert second.get("/api/v1/assistant/status").json()["privacy_mode"] is True
        assert second.put("/api/v1/assistant/privacy", json={"enabled": False}).json() == {"enabled": False}
        assert second.get("/api/v1/assistant/status").json()["cloud_available"] is True
    assert client.get("/api/v1/assistant/status").json()["privacy_mode"] is True


def test_map_uses_saved_audit_and_preview_does_not_write_rules(editable):
    client, chat_id, audit_id, turn_id = editable
    prefix = f"/api/v1/assistant/conversations/{chat_id}/diagram/{turn_id}"
    evidence = client.get(prefix + "/evidence", params={"status": "upgrade_required"}).json()
    assert evidence["audit_id"] == audit_id
    assert evidence["count"] == 2
    department = evidence["workstations"][0]["department"]
    assert "user_fullname" not in evidence["workstations"][0]
    result = client.get(prefix + "/rule-impact", params={"department": department, "software": "Unknown"})
    assert result.status_code == 200, result.text
    assert result.json()["before"] == {"upgrade_required": 2}
    assert result.json()["after"] == {"ready": 2}
    assert client.get(prefix + "/evidence", params={"status": "upgrade_required"}).json()["count"] == 2


def test_decision_graph_uses_selected_place_saved_plan_and_audit_lineage(editable):
    client, chat_id, audit_id, turn_id = editable
    prefix = f"/api/v1/assistant/conversations/{chat_id}"
    applied = client.post(f"{prefix}/changes/{turn_id}", json={"expected_base_audit_id": audit_id})
    assert applied.status_code == 200, applied.text
    new_audit = applied.json()["audit_id"]
    turn = send(client, chat_id, "Подготовь схему проверки").json()
    conditions = {key: {"status": "unknown"} for key in ("target", "software", "workflows", "peripherals", "integrations")}
    conditions["steps"] = [{"id": "print", "title": "Проверить печать", "status": "planned"}]
    saved = client.put(f"{prefix}/conditions", json={
        "expected_revision": 0, "expected_audit_id": new_audit, "conditions": conditions,
    })
    assert saved.status_code == 200, saved.text
    path = f"{prefix}/diagram/{turn['id']}"
    response = client.get(path, params={"workstation": "EDIT-2"})
    assert response.status_code == 200, response.text
    pages = {p["id"]: p for p in response.json()["scene"]["pages"]}
    assert pages["decision-overview"]["boxes"][1]["text"] == f"Проверка №{new_audit} · 2 рабочих мест"
    assert response.headers["Cache-Control"] == "no-store"
    assert "EDIT-2" in str(pages["decision-place"])
    comparison = str(pages["decision-compare"])
    assert "8 ГБ ОЗУ" in comparison and "16 ГБ ОЗУ" in comparison
    assert "Проверить печать" in str(pages["decision-plan"])
    graph = pages["decision-graph"]
    assert len(graph["edges"]) == 6
    assert all(box["link_page"] in pages for box in graph["boxes"] if "link_page" in box)
    xml = fromstring(client.get(path, params={"workstation": "EDIT-2", "download": "true"}).text)
    assert xml.find("diagram").attrib["id"] == "decision-overview"
    assert xml.find(".//object[@id='link-graph']").attrib["link"] == "data:page/id,decision-graph"
    assert client.get(path, params={"workstation": "OUTSIDE"}).status_code == 404
    followup = send(client, chat_id, 'Что изменилось у рабочего места «EDIT-2»?').json()
    assert "8 → 16" in followup["response"]["message"]
    assert not followup["response"]["questions"]
    focused = client.get(f"{prefix}/diagram/{followup['id']}").json()["scene"]["pages"]
    focused_place = next(page for page in focused if page["id"] == "decision-place")
    assert "EDIT-2" in str(focused_place)
    original = client.get(f"{prefix}/diagram/{turn_id}").json()["scene"]["pages"]
    assert "decision-compare" not in {page["id"] for page in original}
    assert "Проверить печать" not in str(original)


def test_plan_proposal_receipt_and_old_revision_check(editable):
    client, chat_id, audit_id, _ = editable
    plan = f"/api/v1/assistant/conversations/{chat_id}"
    step = send(client, chat_id, 'Добавь шаг «Проверить DemoCAD». Ответственный: Инженер. Критерий: Запуск проекта').json()
    condition = send(client, chat_id, 'Уточни периферию: проверить печать на целевой ОС').json()
    step_path = f"{plan}/plan-proposals/{step['id']}"
    condition_path = f"{plan}/plan-proposals/{condition['id']}"
    assert client.get(step_path).json()["revision"] == 0
    assert client.get(plan + "/conditions").json()["versions"] == []
    command = {"expected_revision": 0, "expected_audit_id": audit_id}
    saved = client.post(step_path, json=command)
    assert saved.status_code == 200, saved.text
    assert saved.json()["receipt"]["revision"] == 1
    assert client.post(step_path, json=command).json() == saved.json()
    assert client.post(condition_path, json=command).status_code == 409
    command["expected_revision"] = 1
    assert client.post(condition_path, json=command).status_code == 200
    latest = client.get(plan + "/conditions").json()["versions"][0]["conditions"]
    assert latest["steps"][0]["owner"] == "Инженер"
    assert latest["peripherals"] == {"status": "verify", "detail": "проверить печать на целевой ОС"}


def test_attachment_selection_uses_exact_versions_and_only_this_chat(assistant, monkeypatch):
    client, chat_id, calls = assistant
    monkeypatch.setattr(settings, 'assistant_local_model_enabled', False)
    base = f'/api/v1/assistant/conversations/{chat_id}'
    versions = [client.post(base + '/materials', files={'file': ('guide.md', 'Печать: ' + value)}).json()
                for value in ('первая', 'вторая')]

    def ask(ids):
        return client.post(base + '/turns', json={'request_id': str(uuid4()), 'message': 'Проверка печати',
                                                  'material_ids': ids})

    result = ask([versions[0]['id']]).json()
    assert not result['response']['diagram']
    assert client.get(base + '/materials/' + versions[0]['id']).json()['text'] == 'Печать: первая'
    assert client.patch(base, json={'title':'Печать'}).json()['title'] == 'Печать'
    unrelated = client.post(base + '/turns', json={'request_id':str(uuid4()),'message':'Как установить компас?',
                                                 'material_ids':[versions[0]['id']]}).json()
    assert not unrelated['material_sources']
    assert 'Печать: первая' in result['response']['message']
    assert [item['excerpt'] for item in result['material_sources']] == ['Печать: первая']
    broad = client.post(base + '/turns', json={'request_id': str(uuid4()), 'message': 'Сравни документы',
                                                'material_ids': [item['id'] for item in versions]}).json()
    assert {item['excerpt'] for item in broad['material_sources']} == {'Печать: первая', 'Печать: вторая'}
    assert ask([versions[0]['id'], str(uuid4())]).status_code == 422
    assert ask([versions[0]['id']] * 2).status_code == 422
    assert ask([str(uuid4()) for _ in range(6)]).status_code == 422
    assert not calls


def test_attachment_pdf_docx_extraction(assistant):
    from io import BytesIO
    from zipfile import ZipFile
    from pypdf import PdfWriter
    from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

    client, chat_id, _ = assistant
    base = f'/api/v1/assistant/conversations/{chat_id}'
    doc = BytesIO()
    with ZipFile(doc, 'w') as archive:
        archive.writestr('word/document.xml',
                         '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
                         '<w:p><w:r><w:t>Настройка печати</w:t></w:r></w:p></w:document>')
    pdf = BytesIO()
    writer = PdfWriter()
    page = writer.add_blank_page(width=400, height=300)
    page[NameObject('/Resources')] = DictionaryObject({NameObject('/Font'): DictionaryObject({
        NameObject('/F1'): DictionaryObject({NameObject('/Type'): NameObject('/Font'),
                                            NameObject('/Subtype'): NameObject('/Type1'),
                                            NameObject('/BaseFont'): NameObject('/Helvetica')})})})
    stream = DecodedStreamObject()
    stream.set_data(b'BT /F1 12 Tf 10 100 Td (Printing guide) Tj ET')
    page[NameObject('/Contents')] = stream
    writer.write(pdf)
    for name, blob, phrase in [('guide.docx', doc, 'Настройка печати'), ('guide.pdf', pdf, 'Printing guide')]:
        uploaded = client.post(base + '/materials', files={'file': (name, blob.getvalue())})
        assert uploaded.status_code == 201, uploaded.text
        assert client.post(base + '/materials', files={'file': (name, b'broken')}).status_code == 422
        result = send(client, chat_id, 'По материалам: ' + phrase).json()
        assert result['material_sources'][0]['excerpt'] == phrase


def test_offline_stream_selection(assistant, monkeypatch):
    client, chat_id, _ = assistant
    monkeypatch.setattr(settings, "assistant_local_model_enabled", False)
    url = f"/api/v1/assistant/conversations/{chat_id}/turns/stream"
    response = client.post(url, json={"message":"Проверка","request_id":str(uuid4()),"context":{"documents":False}})
    events = [json.loads(line[5:]) for line in response.text.splitlines() if line.startswith("data:")]
    assert events[-1]["result"]["status"] == "succeeded"
    assert not events[-1]["result"]["material_sources"]


def test_stream_only_exposes_message():
    from app.integrations.turn_stream import sink, draft
    from app.integrations.migration_provider import read_events
    assert not draft('{"read_rows":{"message":"служебное"}}')
    events = []
    token = sink.set(lambda data: events.append(data) or True)
    try:
        message = "Ответ по выбранному подразделению"
        text = json.dumps({"answer":{"message":message,"actions":["test"]}}, ensure_ascii=False)
        lines = [{"type":"response.output_text.delta","delta":text},
                 {"type":"response.completed","response":{"status":"completed"}}]
        response = httpx.Response(200, content="".join("data: " + json.dumps(row) + "\n\n" for row in lines))
        assert read_events(response)["status"] == "completed"
        assert events == [{"draft":message}]
    finally:
        sink.reset(token)


def test_proposal_scopes_are_stable_and_unambiguous():
    from app.domain.errors import AuditError
    rows = (InventoryItem("A","Office",8,4,100,(),"Alex"), InventoryItem("B","IT",8,4,100,(),"Alex"))

    def change(selector, **updates):
        return InventoryChange(reason="Test", selector=selector, updates=updates)

    moved = change({"department":"Office"},department="IT")
    ram = change({"department":"IT"},ram_gb=16)
    updated, _ = propose(rows,[moved,ram])
    assert [(r.department,r.ram_gb) for r in updated] == [("IT",8),("IT",16)]
    for commands in ([change({"user_fullname":"Alex"},ram_gb=16)],
                     [change({"department":"Office","workstation_ids":["A","B"]},ram_gb=16)],
                     [ram,change({"workstation_ids":["B"]},ram_gb=32)],
                     [change({"department":"IT"},installed_software=["App;Second"])]):
        with pytest.raises(AuditError):
            propose(rows,commands)
