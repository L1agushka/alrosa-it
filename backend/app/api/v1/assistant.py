"""Authenticated transport for private migration conversations."""
from typing import Annotated
from uuid import UUID
from fastapi import APIRouter, Depends, File, Response, UploadFile
from sqlalchemy.orm import Session
from ...core.database import get_db
from ...dependencies.auth import require_viewer, require_analyst
from ...models import User
from ...repositories.assistant import AssistantUnitOfWork
from ...schemas.assistant import ConversationCreate, ConversationRead, MaterialRead, TurnAuditSource, TurnCreate, TurnRead, ApplyChanges
from ...schemas.migration_conditions import ConditionsCommand, ConditionsHistory, ConditionsRevision
from ...services.assistant import AssistantService
from ...services.materials import MAX_MATERIAL_BYTES

router = APIRouter()
Viewer = Annotated[User, Depends(require_viewer)]
Analyst = Annotated[User, Depends(require_analyst)]


def service(db: Annotated[Session, Depends(get_db)]) -> AssistantService:
    return AssistantService(AssistantUnitOfWork(db))


Service = Annotated[AssistantService, Depends(service)]


@router.get("/status")
def status(app: Service, _: Viewer):
    return app.status()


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


@router.get("/conversations/{id_}/materials", response_model=list[MaterialRead])
def materials(id_: UUID, app: Service, current: Viewer):
    return app.materials(str(id_), current.id)


@router.post("/conversations/{id_}/materials", response_model=MaterialRead, status_code=201)
def upload_material(id_: UUID, app: Service, current: Viewer, file: UploadFile = File(...)):
    return app.add_material(str(id_), current.id, file.filename or "", file.file.read(MAX_MATERIAL_BYTES + 1))


@router.put("/conversations/{id_}/conditions", response_model=ConditionsRevision)
def save_conditions(id_: UUID, command: ConditionsCommand, app: Service, current: Viewer):
    return app.save_conditions(str(id_), current.id, command)


@router.post("/conversations/{id_}/turns", response_model=TurnRead)
def send(id_: UUID, command: TurnCreate, app: Service, current: Viewer):
    return app.send(str(id_), current.id, current.role.value == "admin", command)


@router.get("/conversations/{id_}/turns/{turn_id}/source", response_model=TurnAuditSource)
def turn_audit_source(id_: UUID, turn_id: UUID, app: Service, current: Viewer):
    return app.turn_audit_source(str(id_), str(turn_id), current.id, current.role.value == "admin")


@router.get("/conversations/{id_}/diagram/{turn_id}")
def diagram(id_: UUID, turn_id: UUID, app: Service, current: Viewer, download: bool = False):
    result = app.diagram(str(id_), str(turn_id), current.id, current.role.value == "admin", download)
    if download:
        return Response(result, media_type="application/xml",
                        headers={"Content-Disposition": 'attachment; filename="migration.drawio"'})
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
def apply_changes(id_: UUID, turn_id: UUID, command: ApplyChanges, app: Service, current: Analyst):
    return app.apply(str(id_), str(turn_id), current.id, current.role.value == "admin", command.expected_base_audit_id)
