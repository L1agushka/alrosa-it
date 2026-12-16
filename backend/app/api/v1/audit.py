"""HTTP mapping only. Use cases own transactions; repositories own SQL."""

from typing import Annotated

from fastapi import APIRouter, Depends, File, Form, UploadFile
from sqlalchemy.orm import Session

from ...core.database import get_db
from ...dependencies.auth import require_analyst, require_audit_revision, require_viewer
from ...models import User
from ...repositories.audit import AuditUnitOfWork
from ...schemas.audit import AuditAccessEventRead, AuditGrantCreate, AuditGrantRead, AuditRecheckRequest, AuditSessionListItem, AuditSessionRead, AuditUploadResponse
from ...schemas.audit_comparison import AuditComparison, ComparisonQuery
from ...schemas.assistant import InventoryUpdates
from ...schemas.errors import ErrorEnvelope
from pydantic import BaseModel, Field
from ...schemas.preparation import PlanUpdate, PlanView
from ...schemas.scenarios import Scenario, ScenarioResult, ScenarioEntry, ScenarioSummary
from ...services.audit import AuditService, ImportAudit, MAX_FILE_BYTES

router = APIRouter(
    responses={
        code: {"model": ErrorEnvelope}
        for code in (400, 401, 403, 404, 409, 413, 422, 500, 503)
    }
)


def get_audit_service(db: Annotated[Session, Depends(get_db)]) -> AuditService:
    return AuditService(AuditUnitOfWork(db))


Service = Annotated[AuditService, Depends(get_audit_service)]
Viewer = Annotated[User, Depends(require_viewer)]
Analyst = Annotated[User, Depends(require_analyst)]
InventoryEditor = Annotated[User, Depends(require_audit_revision)]


@router.post(
    "/upload", response_model=AuditUploadResponse, summary="Загрузить CSV/Excel"
)
def upload_audit_file(
    service: Service,
    current: InventoryEditor,
    file: UploadFile = File(...),
    target_os: str = Form("Astra Linux Special Edition 1.7"),
) -> AuditUploadResponse:
    # Sync pandas and SQLAlchemy run in FastAPI's worker thread.
    return service.import_audit(
        ImportAudit(
            file.file.read(MAX_FILE_BYTES + 1),
            file.filename or "",
            target_os,
            current.id,
        )
    )


@router.get("/latest", response_model=AuditSessionRead | None)
def get_latest_audit(service: Service, current: Viewer) -> AuditSessionRead | None:
    return service.latest(None if current.role.value == "admin" else current.id)


@router.get("/history", response_model=list[AuditSessionListItem])
def get_audit_history(service: Service, current: Viewer) -> list[AuditSessionListItem]:
    return service.history(None if current.role.value == "admin" else current.id)


@router.get("/history/{session_id}", response_model=AuditSessionRead)
def get_audit_session(session_id: int, service: Service, current: Viewer) -> AuditSessionRead:
    return service.get(session_id, None if current.role.value == "admin" else current.id, include_shared=True)


@router.get("/history/{session_id}/access", response_model=list[AuditGrantRead])
def list_audit_access(session_id: int, service: Service, current: Analyst):
    return service.grants(session_id, None if current.role.value == "admin" else current.id)


@router.get("/history/{session_id}/access/events", response_model=list[AuditAccessEventRead])
def audit_access_events(session_id: int, service: Service, current: Analyst):
    return service.access_events(session_id, None if current.role.value == "admin" else current.id)


@router.post("/history/{session_id}/access", response_model=AuditGrantRead, status_code=201)
def grant_audit_access(session_id: int, body: AuditGrantCreate, service: Service, current: Analyst):
    return service.grant_read(session_id, current.id, admin=current.role.value == "admin", email=body.email)


@router.delete("/history/{session_id}/access/{user_id}", status_code=204)
def revoke_audit_access(session_id: int, user_id: int, service: Service, current: Analyst) -> None:
    service.revoke_read(session_id, current.id, user_id, admin=current.role.value == "admin")


class StationHistoryQuery(BaseModel):
    station: str = Field(min_length=1, max_length=100)


@router.post("/history/{session_id}/station-history")
def station_history(session_id: int, command: StationHistoryQuery, service: Service, current: Viewer) -> list[dict]:
    return service.station_history(session_id, current.id, command.station)


@router.get("/history/{session_id}/plan")
def plan(session_id: int, service: Service, current: Viewer) -> PlanView:
    return service.plan(session_id, current.id, current.role.value == "admin")


@router.put("/history/{session_id}/plan")
def update_plan(session_id: int, change: PlanUpdate, service: Service, current: InventoryEditor) -> PlanView:
    return service.save_plan(session_id, None if current.role.value == "admin" else current.id, change)


class SoftwareImpactQuery(BaseModel):
    department: str = Field(min_length=1, max_length=255)
    software: str = Field(min_length=1, max_length=255)


@router.post("/history/{session_id}/software-impact")
def software_impact(session_id: int, query: SoftwareImpactQuery, service: Service, current: Viewer) -> dict:
    return service.software_impact(session_id, current.id, query.department, query.software)


@router.get("/history/{session_id}/scenarios")
def scenarios(session_id: int, service: Service, current: InventoryEditor) -> list[ScenarioSummary]:
    return service.scenarios(session_id, current.id)


@router.post("/history/{session_id}/scenarios")
def save_scenario(session_id: int, entry: ScenarioEntry, service: Service, current: InventoryEditor) -> list[ScenarioSummary]:
    return service.scenarios(session_id, current.id, entry)


@router.post("/history/{session_id}/restore", status_code=201)
def restore(session_id: int, service: Service, current: InventoryEditor) -> AuditUploadResponse:
    return service.restore(session_id, current.id)


@router.post("/history/{session_id}/scenario", response_model=ScenarioResult)
def scenario(session_id: int, command: Scenario, service: Service, current: InventoryEditor) -> ScenarioResult:
    return service.scenario(session_id, current.id, command)


@router.post("/history/{session_id}/recheck", response_model=AuditUploadResponse, status_code=201)
def recheck_audit(session_id: int, command: AuditRecheckRequest, service: Service, current: InventoryEditor) -> AuditUploadResponse:
    return service.recheck(session_id, current.id, admin=current.role.value == "admin", target_os=command.target_os)


@router.patch("/history/{session_id}/workstations/{workstation_id:path}", response_model=AuditUploadResponse, status_code=201)
def edit_workstation(session_id: int, workstation_id: str, updates: InventoryUpdates,
                     service: Service, current: InventoryEditor) -> AuditUploadResponse:
    return service.recheck(session_id, current.id, admin=current.role.value == "admin", target_os=None,
                           workstation_id=workstation_id, updates=updates)


@router.post("/history/{session_id}/comparison", response_model=AuditComparison)
def compare_audit(session_id: int, query: ComparisonQuery, service: Service, current: Viewer) -> AuditComparison:
    # Search text stays out of URLs and HTTP access logs.
    owner = None if current.role.value == "admin" else current.id
    return service.compare(session_id, owner, kind=query.kind, search=query.search, offset=query.offset, limit=query.limit)
