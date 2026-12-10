"""Regression, atomicity and query-budget tests on real PostgreSQL."""

from dataclasses import replace
from io import BytesIO
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from conftest import browser_client
from sqlalchemy import event, select, func
from sqlalchemy.exc import SQLAlchemyError, IntegrityError

from app.core.database import SessionLocal, engine
from app.domain.audit import (
    CatalogRule,
    GroupPolicy,
    InventoryItem,
    LocalRule,
    TargetOS,
    Weights,
    evaluate,
)
from app.main import app
from app.models import AuditSession, GroupPolicy as PolicyRow
from app.services.parser import ParserError, parse_audit_file
from app.repositories.audit import AuditRepository, AuditUnitOfWork
from app.services.audit import AuditService, ImportAudit


TARGET = TargetOS(1, "test", 4, 2, 30)
POLICY = GroupPolicy(None, None, None, 20, Weights(30, 25, 20, 100, 5), ())
ITEM = InventoryItem("0001", "test", 8, 4, 120, ("Known",))


def test_domain_v1_precedence_and_os_floor():
    catalog = {"known": CatalogRule(False, None, None)}
    assert evaluate(ITEM, TARGET, POLICY, catalog).wave == 1
    assert (
        evaluate(
            replace(ITEM, ram_gb=2), TARGET, replace(POLICY, min_ram=1), catalog
        ).wave
        == 2
    )
    local = LocalRule("known", "blocker", "Replace", "Reason", 0)
    result = evaluate(ITEM, TARGET, replace(POLICY, rules=(local,)), catalog)
    assert result.wave == 3 and result.score == 0
    exception = LocalRule("known", "native_ready", "", "Approved", 0)
    assert (
        evaluate(
            ITEM,
            TARGET,
            replace(POLICY, rules=(exception,)),
            {"known": CatalogRule(True, None, None)},
        ).wave
        == 1
    )


def test_domain_longest_pattern_and_legacy_unknown_boundary():
    rules = (
        LocalRule("app", "blocker", "", "", 100),
        LocalRule("app-pro", "manual_check", "Check", "", 0),
    )
    assert (
        evaluate(
            replace(ITEM, installed_software=("app-pro",)),
            TARGET,
            replace(POLICY, rules=rules),
            {},
        ).wave
        == 2
    )
    # Characterize known v1 limitations; v2 must explicitly replace this contract.
    assert evaluate(replace(ITEM, installed_software=()), TARGET, POLICY, {}, version=1).wave == 1
    catalog = {name: CatalogRule(False, None, None) for name in ("a", "b", "c", "d")}
    at_limit = replace(ITEM, installed_software=("a", "b", "c", "d", "unknown"))
    assert evaluate(at_limit, TARGET, POLICY, catalog, version=1).wave == 1
    assert evaluate(at_limit, TARGET, POLICY, catalog).wave == 2
    assert evaluate(replace(ITEM, installed_software=()), TARGET, POLICY, {}).wave == 2


@pytest.mark.parametrize("status", ["alternative_available", "web_alternative"])
def test_catalog_replacement_requires_preparation(status):
    result = evaluate(ITEM, TARGET, POLICY, {"known": CatalogRule(False, "Replacement", None, status)})
    assert result.wave == 2
    assert result.software_issues[0].alternative == "Replacement"


@pytest.fixture
def import_case():
    name = "test_arch_" + uuid4().hex
    yield name
    with SessionLocal.begin() as db:
        for audit in db.scalars(
            select(AuditSession).where(AuditSession.filename == name + ".csv")
        ):
            db.delete(audit)
        for policy in db.scalars(select(PolicyRow).where(PolicyRow.group_name == name)):
            db.delete(policy)


def command(name, count=1):
    header = "workstation_id,department,ram_gb,cpu_cores,disk_gb,installed_software\n"
    rows = "\n".join(
        f"{i:04d},{name},8,4,120,Яндекс Браузер;Unlisted App" for i in range(count)
    )
    return ImportAudit(
        (header + rows).encode(), name + ".csv", "Astra Linux Special Edition 1.7", None
    )


def test_failed_import_rolls_back_results_and_new_policy(import_case, monkeypatch):
    original = AuditRepository.save

    def fail_after_writes(self, *args, **kwargs):
        original(self, *args, **kwargs)
        raise RuntimeError("simulated failure after inserts")

    monkeypatch.setattr(AuditRepository, "save", fail_after_writes)
    with SessionLocal() as db:
        with pytest.raises(RuntimeError, match="after inserts"):
            AuditService(AuditUnitOfWork(db)).import_audit(command(import_case))
        assert (
            db.scalar(
                select(func.count())
                .select_from(AuditSession)
                .where(AuditSession.filename == import_case + ".csv")
            )
            == 0
        )
        assert (
            db.scalar(
                select(func.count())
                .select_from(PolicyRow)
                .where(PolicyRow.group_name == import_case)
            )
            == 0
        )
        assert db.scalar(select(1)) == 1  # session is reusable after rollback


def test_batch_insert_preserves_correlations_and_unknown_names(import_case):
    with SessionLocal() as db:
        service = AuditService(AuditUnitOfWork(db))
        result = service.import_audit(command(import_case, 501))
        report = service.get(result.id)
        assert result.summary.total == len(report.workstations) == 501
        assert {row.workstation_ext_id for row in report.workstations} == {
            f"{i:04d}" for i in range(501)
        }
        assert all(
            row.installed_software == ["Яндекс Браузер", "Unlisted App"]
            for row in report.workstations
        )
        assert all(row.assessment.wave == 2 for row in report.workstations)


def test_commit_failure_rolls_back_import(import_case, monkeypatch):
    with SessionLocal() as db:

        def fail():
            raise SQLAlchemyError("simulated commit failure")

        monkeypatch.setattr(db, "commit", fail)
        with pytest.raises(SQLAlchemyError):
            AuditService(AuditUnitOfWork(db)).import_audit(command(import_case))
        assert (
            db.scalar(
                select(func.count())
                .select_from(AuditSession)
                .where(AuditSession.filename == import_case + ".csv")
            )
            == 0
        )


def test_import_query_count_does_not_grow_per_workstation(import_case):
    counts = []
    for size in (10, 100):
        queries = []

        def record(*args):
            queries.append(args[2])

        event.listen(engine, "before_cursor_execute", record)
        try:
            with SessionLocal() as db:
                AuditService(AuditUnitOfWork(db)).import_audit(
                    command(import_case, size)
                )
        finally:
            event.remove(engine, "before_cursor_execute", record)
        counts.append(len(queries))
    assert counts[1] <= counts[0] + 2, counts
    assert counts[1] < 20, counts


def test_serialized_history_has_no_lazy_loads(import_case):
    with SessionLocal() as db:
        service = AuditService(AuditUnitOfWork(db))
        result = service.import_audit(command(import_case, 10))
        report = service.get(result.id)
    # DTO remains usable after the session is closed.
    assert report.model_dump(mode="json")["workstations"][0]["assessment"]["wave"] == 2


def test_safe_error_contract_and_unauthenticated_request(client, monkeypatch):
    bad = client.post("/api/v1/audit/upload", files={"file": ("bad.txt", b"bad")})
    assert bad.status_code == 400
    assert bad.json()["error"]["code"] == "invalid_inventory"
    assert bad.json()["error"]["request_id"] == bad.headers["X-Request-ID"]
    missing = client.get("/api/v1/audit/history/2147483647")
    assert (
        missing.status_code == 404
        and missing.json()["error"]["code"] == "audit_not_found"
    )
    anonymous = TestClient(app).get("/api/v1/audit/history")
    assert anonymous.status_code == 401
    assert anonymous.json()["detail"] == "Не удалось проверить токен"

    def fail(*args, **kwargs):
        raise RuntimeError("private password=do-not-expose")

    monkeypatch.setattr(AuditRepository, "history", fail)
    with browser_client(raise_server_exceptions=False) as http:
        http.cookies.update(client.cookies)
        failed = http.get("/api/v1/audit/history", headers=dict(client.headers))
    assert failed.status_code == 500
    assert "do-not-expose" not in failed.text
    assert failed.json()["error"]["code"] == "internal_error"


def test_import_optional_strings_are_validated_before_sql(client):
    csv = (
        "workstation_id,department,ram_gb,cpu_cores,disk_gb,installed_software,user_fullname\n"
        + "WS,Office,8,4,120,Known,"
        + "x" * 256
        + "\n"
    )
    response = client.post("/api/v1/audit/upload", files={"file": ("invalid.csv", csv)})
    assert response.status_code == 400
    assert "user_fullname" in response.json()["detail"]


@pytest.mark.parametrize("extension", ["csv", "xlsx"])
def test_import_preserves_literal_labels_and_only_defaults_blank_departments(extension):
    fields = ["workstation_id", "department", "ram_gb", "cpu_cores", "disk_gb", "installed_software"]
    rows = [["NA", "001", 8, 4, 120, "NULL"], ["0007", "NA", 8, 4, 120, "0009"], ["08", "", 8, 4, 120, ""]]
    if extension == "csv":
        data = "\n".join(",".join(map(str, row)) for row in [fields, *rows]).encode()
    else:
        from openpyxl import Workbook

        workbook = Workbook()
        for row in [fields, *rows]:
            workbook.active.append(row)
        output = BytesIO()
        workbook.save(output)
        data = output.getvalue()

    parsed = parse_audit_file(data, "identity." + extension)
    assert parsed["workstation_id"].to_list() == ["NA", "0007", "08"]
    assert parsed["department"].to_list() == ["001", "NA", "Общий"]
    assert parsed["installed_software"].to_list() == ["NULL", "0009", ""]


def test_import_rejects_shifted_csv_rows():
    data = b"workstation_id,department,ram_gb,cpu_cores,disk_gb,installed_software\nEXTRA,WS-1,Office,8,4,120,Known\n"
    with pytest.raises(ParserError, match="Число полей"):
        parse_audit_file(data, "shifted.csv")


@pytest.mark.parametrize(
    "error,expected,code",
    [
        (SQLAlchemyError("private-db-details"), 503, "database_unavailable"),
        (
            IntegrityError("private-sql", {}, Exception("private-constraint")),
            409,
            "data_conflict",
        ),
    ],
)
def test_database_error_contract(client, monkeypatch, error, expected, code):
    def fail(*args, **kwargs):
        raise error

    monkeypatch.setattr(AuditRepository, "history", fail)
    response = client.get("/api/v1/audit/history")
    assert response.status_code == expected
    assert response.json()["error"]["code"] == code
    assert "private" not in response.text


def test_v3_native_exception_does_not_hide_blocked_variant():
    exception = LocalRule("known", "native_ready", "", "Exact exception", 0)
    policy = replace(POLICY, rules=(exception,))
    item = replace(ITEM, installed_software=("Known Viewer",))
    catalog = {"known viewer": CatalogRule(True, None, None, "blocker")}
    assert evaluate(item, TARGET, policy, catalog, version=2).wave == 1
    assert evaluate(item, TARGET, policy, catalog).wave == 3
    assert evaluate(ITEM, TARGET, policy, {}).wave == 1


def test_import_rejects_case_variant_without_creating_policy(import_case):
    from app.domain.errors import AuditError

    name = import_case
    with SessionLocal.begin() as db:
        db.add(PolicyRow(group_name=name, settings={}, rules=[]))
    with SessionLocal() as db:
        service = AuditService(AuditUnitOfWork(db))
        with pytest.raises(AuditError, match="Похожие названия"):
            service.import_audit(replace(command(name.upper()), filename=name + ".csv"))
        assert db.scalar(select(PolicyRow).where(PolicyRow.group_name == name.upper())) is None


def test_production_requires_registered_groups_even_after_policy_lookup(import_case, monkeypatch):
    from app.core.config import settings
    from app.domain.errors import AuditError
    from app.services.group_policy import get_policy

    monkeypatch.setattr(settings, "deployment_mode", "production")
    with SessionLocal() as db:
        assert get_policy(db, import_case).group_name == import_case
        db.commit()
        with pytest.raises(AuditError, match="Подразделения без политики"):
            AuditService(AuditUnitOfWork(db)).import_audit(command(import_case))
