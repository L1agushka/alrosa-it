"""Authenticated transport for private migration conversations."""
import asyncio
import json
from threading import Event
from fastapi.responses import StreamingResponse
from ...core.database import SessionLocal
from ...domain.errors import AuditError
from ...integrations.turn_stream import sink
from typing import Annotated, Literal
from uuid import UUID
from fastapi import APIRouter, Depends, File, Query, Response, UploadFile
from sqlalchemy.orm import Session
from pydantic import BaseModel, ConfigDict, StrictBool, Field
from ...integrations.migration_provider import PublicProduct
from ...core.database import get_db
from ...dependencies.auth import require_viewer, require_analyst, require_audit_revision
from ...models import User
from ...repositories.assistant import AssistantUnitOfWork
from ...schemas.assistant import ConversationCreate, ConversationRead, MaterialRead, TurnAuditSource, TurnCreate, TurnRead, ApplyChanges
from ...schemas.migration_conditions import ConditionsCommand, ConditionsHistory, ConditionsRevision, PlanConfirmation
from ...services.assistant import AssistantService
from ...services.materials import MAX_MATERIAL_BYTES

router = APIRouter()
Viewer = Annotated[User, Depends(require_viewer)]
Analyst = Annotated[User, Depends(require_analyst)]


def service(db: Annotated[Session, Depends(get_db)]) -> AssistantService:
    return AssistantService(AssistantUnitOfWork(db))


Service = Annotated[AssistantService, Depends(service)]


@router.get("/status")
def status(app: Service, current: Viewer):
    return app.status(current.id)


class PrivacySettings(BaseModel):
    model_config = ConfigDict(extra="forbid")
    enabled: StrictBool


@router.put("/privacy", response_model=PrivacySettings)
def set_privacy(command: PrivacySettings, app: Service, current: Viewer) -> PrivacySettings:
    return PrivacySettings(enabled=app.set_privacy(current.id, command.enabled))


@router.put("/registry-access", response_model=PrivacySettings)
def set_registry_access(command: PrivacySettings, app: Service, current: Viewer) -> PrivacySettings:
    return PrivacySettings(enabled=app.set_registry_access(current.id, command.enabled))


class PublicSoftwareRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    product: PublicProduct


@router.get("/public-software")
def public_products(app: Service, current: Analyst) -> dict[str, str]:
    return app.public_products(current.id)


@router.post("/public-software")
def public_software(command: PublicSoftwareRequest, app: Service, current: Analyst) -> dict[str, str]:
    return {"message": app.public_software_lookup(current.id, command.product)}


@router.get("/conversations", response_model=list[ConversationRead])
def conversations(app: Service, current: Viewer):
    return app.list(current.id)


@router.post("/conversations", response_model=ConversationRead, status_code=201)
def create(command: ConversationCreate, app: Service, current: Viewer):
    return app.create(current.id, current.role.value == "admin", command)


@router.get("/conversations/{id_}")
def read(id_: UUID, app: Service, current: Viewer):
    return app.read(str(id_), current.id, current.role.value == "admin")


@router.get("/conversations/{id_}/conditions", response_model=ConditionsHistory)
def conditions(id_: UUID, app: Service, current: Viewer):
    return app.conditions(str(id_), current.id)


class ChatTitle(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    title: str = Field(min_length=1, max_length=120)


@router.patch("/conversations/{id_}", response_model=ConversationRead)
def rename(id_: UUID, body: ChatTitle, app: Service, current: Viewer):
    return app.rename(str(id_), current.id, body.title)


@router.get("/conversations/{id_}/materials/{material_id}")
def document(id_: UUID, material_id: UUID, app: Service, current: Viewer) -> dict[str, str]:
    return app.document(str(id_), current.id, str(material_id))


@router.get("/materials", response_model=list[MaterialRead])
def initial_materials(app: Service, current: Viewer):
    return app.initial_materials()


@router.get("/conversations/{id_}/materials", response_model=list[MaterialRead])
def materials(id_: UUID, app: Service, current: Viewer):
    return app.materials(str(id_), current.id)


@router.post("/conversations/{id_}/materials", response_model=MaterialRead, status_code=201)
def upload_material(id_: UUID, app: Service, current: Viewer, file: UploadFile = File(...)):
    return app.add_material(str(id_), current.id, file.filename or "", file.file.read(MAX_MATERIAL_BYTES + 1))


@router.put("/conversations/{id_}/conditions", response_model=ConditionsRevision)
def save_conditions(id_: UUID, command: ConditionsCommand, app: Service, current: Viewer):
    return app.save_conditions(str(id_), current.id, command)


@router.post("/conversations/{id_}/turns/stream")
async def stream_turn(id_: UUID, command: TurnCreate, current: Viewer):
    owner, admin = current.id, current.role.value == "admin"
    loop = asyncio.get_running_loop()
    queue = asyncio.Queue()
    stopped = Event()

    def emit(data):
        if stopped.is_set():
            return False
        loop.call_soon_threadsafe(queue.put_nowait, data)
        return True

    def work():
        token = sink.set(emit)
        try:
            with SessionLocal() as db:
                result = service(db).send(str(id_), owner, admin, command)
                emit({"result":TurnRead.model_validate(result).model_dump(mode="json")})
        except AuditError as exc:
            emit({"error":exc.message})
        except Exception:
            emit({"error":"Не удалось завершить запрос. Проверьте историю диалога."})
        finally:
            sink.reset(token)
            emit(None)

    async def events():
        task = asyncio.create_task(asyncio.to_thread(work))
        try:
            while True:
                try:
                    event = await asyncio.wait_for(queue.get(), timeout=10)
                except asyncio.TimeoutError:
                    yield ": keepalive\n\n"
                    continue
                if event is None:
                    await task
                    return
                yield "data: " + json.dumps(event, ensure_ascii=False) + "\n\n"
        finally:
            stopped.set()

    return StreamingResponse(events(), media_type="text/event-stream",
                             headers={"Cache-Control":"no-store","X-Accel-Buffering":"no"})


@router.post("/conversations/{id_}/turns", response_model=TurnRead)
def send(id_: UUID, command: TurnCreate, app: Service, current: Viewer):
    return app.send(str(id_), current.id, current.role.value == "admin", command)


@router.get("/conversations/{id_}/turns/{turn_id}/source", response_model=TurnAuditSource)
def turn_audit_source(id_: UUID, turn_id: UUID, app: Service, current: Viewer):
    return app.turn_audit_source(str(id_), str(turn_id), current.id, current.role.value == "admin")


@router.get("/conversations/{id_}/diagram/{turn_id}")
def diagram(id_: UUID, turn_id: UUID, app: Service, current: Viewer, download: bool = False,
            workstation: Annotated[str | None, Query(min_length=1, max_length=100)] = None):
    result = app.diagram(str(id_), str(turn_id), current.id, current.role.value == "admin", download, workstation)
    if download:
        return Response(result, media_type="application/xml", headers={
            "Content-Disposition": 'attachment; filename="migration.drawio"',
        })
    return result


@router.get("/conversations/{id_}/inventory")
def inventory(id_: UUID, app: Service, current: Viewer):
    return app.inventory(str(id_), current.id, current.role.value == "admin")


@router.put("/conversations/{id_}/audit")
def attach(id_: UUID, command: ApplyChanges, app: Service, current: Viewer):
    return app.attach(str(id_), current.id, current.role.value == "admin", command.expected_base_audit_id)


@router.get("/conversations/{id_}/changes/{turn_id}")
def preview(id_: UUID, turn_id: UUID, app: Service, current: Viewer):
    return app.preview(str(id_), str(turn_id), current.id, current.role.value == "admin")


@router.post("/conversations/{id_}/changes/{turn_id}")
def apply_changes(id_: UUID, turn_id: UUID, command: ApplyChanges, app: Service,
                  current: Annotated[User, Depends(require_audit_revision)]):
    return app.apply(str(id_), str(turn_id), current.id, current.role.value == "admin",
                     command.expected_base_audit_id, command.employee_names, command.policy_revision, command.expected_impact)


@router.get("/conversations/{id_}/plan-proposals/{turn_id}")
def plan_proposal(id_: UUID, turn_id: UUID, app: Service, current: Viewer):
    return app.plan_proposal(str(id_), str(turn_id), current.id)


@router.post("/conversations/{id_}/plan-proposals/{turn_id}")
def confirm_plan_proposal(id_: UUID, turn_id: UUID, command: PlanConfirmation, app: Service,
                          current: Annotated[User, Depends(require_audit_revision)]):
    return app.plan_proposal(str(id_), str(turn_id), current.id, command)


@router.get("/conversations/{id_}/diagram/{turn_id}/evidence")
def map_evidence(id_: UUID, turn_id: UUID, app: Service, current: Viewer,
                 status: Literal["ready", "upgrade_required", "blocked"],
                 department: Annotated[str | None, Query(max_length=255)] = None, reason: Annotated[str | None, Query(max_length=500)] = None):
    return app.map_evidence(str(id_), str(turn_id), current.id, current.role.value == "admin", status, department, reason)


@router.get("/conversations/{id_}/diagram/{turn_id}/rule-impact")
def rule_impact(id_: UUID, turn_id: UUID, app: Service, current: Analyst,
                department: Annotated[str, Query(min_length=1, max_length=255)],
                software: Annotated[str, Query(min_length=1, max_length=255)]):
    return app.rule_impact(str(id_), str(turn_id), current.id, current.role.value == "admin", department, software)
