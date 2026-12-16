"""Department-scoped software policies persisted in PostgreSQL."""
import uuid
from pathlib import PurePath
from typing import Annotated
from fastapi import APIRouter, Depends, Header, HTTPException, UploadFile, File, Query, Response
from pydantic import BaseModel
from sqlalchemy.orm import Session
from ...core.database import get_db
from ...dependencies.auth import require_viewer, require_audit_revision
from ...models import User
from ...schemas.group_policy import CustomRuleCreate
from ...services.group_policy import get_policy, revision, verify_revision
from ...services.nlp_matcher import nlp_matcher
from ...services.rule_files import read_rule_file, write_rule_csv

router = APIRouter()
Group = Annotated[str, Query(min_length=1, max_length=255)]
DB = Annotated[Session, Depends(get_db)]
Viewer = Annotated[User, Depends(require_viewer)]
PolicyEditor = Annotated[User, Depends(require_audit_revision)]


def scoped_policy(db, group, owner_id, lock=False):
    try:
        return get_policy(db, group, owner_id=owner_id, lock=lock)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


@router.get("/custom-rules")
def get_custom_rules(current: Viewer, db: DB, group: Group):
    policy = scoped_policy(db, group, current.id)
    rules = [{**rule, "revision": revision(rule)} for rule in policy.rules]
    db.commit()
    return rules


@router.get("/custom-rules/export")
def export_custom_rules(current: Viewer, db: DB, group: Group):
    policy = scoped_policy(db, group, current.id)
    db.commit()
    return policy.rules


@router.get("/custom-rules/export.csv")
def export_custom_rules_csv(current: Viewer, db: DB, group: Group):
    policy = scoped_policy(db, group, current.id)
    csv = write_rule_csv(policy.rules)
    db.commit()
    return Response(csv, media_type="text/csv", headers={"Content-Disposition": "attachment; filename=software-rules.csv"})


@router.post("/custom-rules")
def add_custom_rule(rule: CustomRuleCreate, current: PolicyEditor, db: DB, group: Group):
    policy = scoped_policy(db, group, current.id, lock=True)
    if any(r["pattern"] == rule.pattern for r in policy.rules):
        raise HTTPException(409, "В этой группе уже есть правило с таким паттерном")
    new_rule = {"id": str(uuid.uuid4()), **rule.model_dump()}
    policy.rules = [*policy.rules, new_rule]
    db.commit()
    return {"status": "ok", "rule": new_rule}


@router.post("/custom-rules/upload")
async def upload_custom_rules(current: PolicyEditor, db: DB, group: Group, file: UploadFile = File(...)):
    suffix = PurePath(file.filename or "").suffix.lower()
    if suffix not in {".json", ".csv"}:
        raise HTTPException(400, "Выберите файл JSON или CSV")
    raw = await file.read(1024 * 1024 + 1)
    if len(raw) > 1024 * 1024:
        raise HTTPException(413, "Лимит файла правил: 1 МиБ")
    try:
        validated = read_rule_file(raw, suffix)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from None
    policy = scoped_policy(db, group, current.id, lock=True)
    patterns = {rule["pattern"]: rule for rule in policy.rules}
    added = []
    unchanged = 0
    conflicts = []
    for rule in validated:
        stored = patterns.get(rule.pattern)
        incoming = rule.model_dump()
        if stored is None:
            new = {"id": str(uuid.uuid4()), **incoming}
            added.append(new)
            patterns[rule.pattern] = new
        elif all(stored.get(field) == value for field, value in incoming.items()):
            unchanged += 1
        else:
            conflicts.append(rule.pattern)
    policy.rules = [*policy.rules, *added]
    db.commit()
    return {"status": "ok", "added": len(added), "skipped": len(validated) - len(added),
            "unchanged": unchanged, "conflict_count": len(conflicts), "conflict_patterns": list(dict.fromkeys(conflicts))[:10],
            "errors": [], "rules": added}


@router.put("/custom-rules/{rule_id}")
def update_custom_rule(rule_id: str, body: CustomRuleCreate, current: PolicyEditor, db: DB, group: Group,
                       expected: Annotated[str | None, Header(alias="If-Match")] = None):
    policy = scoped_policy(db, group, current.id, lock=True)
    current = next((rule for rule in policy.rules if rule["id"] == rule_id), None)
    if current is None:
        raise HTTPException(404, "Правило не найдено в выбранной группе")
    verify_revision(current, expected)
    if any(rule["id"] != rule_id and rule["pattern"] == body.pattern for rule in policy.rules):
        raise HTTPException(409, "В этой группе уже есть правило с таким паттерном")
    updated = {"id": rule_id, **body.model_dump()}
    policy.rules = [updated if rule["id"] == rule_id else rule for rule in policy.rules]
    db.commit()
    return updated


@router.delete("/custom-rules/{rule_id}")
def delete_custom_rule(rule_id: str, current: PolicyEditor, db: DB, group: Group,
                       expected: Annotated[str | None, Header(alias="If-Match")] = None):
    policy = scoped_policy(db, group, current.id, lock=True)
    current = next((rule for rule in policy.rules if rule["id"] == rule_id), None)
    if current is None:
        raise HTTPException(404, "Правило не найдено в выбранной группе")
    verify_revision(current, expected)
    policy.rules = [rule for rule in policy.rules if rule["id"] != rule_id]
    db.commit()
    return {"status": "ok", "deleted_id": rule_id}


class NLPMatchRequest(BaseModel):
    query: str
    candidate_desc: str | None = None


@router.post("/nlp-match")
def match_software(req: NLPMatchRequest, current: Viewer, db: DB, group: Group):
    policy = scoped_policy(db, group, current.id)
    db.commit()
    return nlp_matcher.match(req.query, candidate_desc=req.candidate_desc, custom_rules=policy.rules)
