
from types import SimpleNamespace as NS

import pytest

from app.services.audit_comparison import compare_audits
from app.models.enums import AssessmentStatus

def assessment(status, hardware=None, blockers=None):
    return NS(
        status=AssessmentStatus(status),
        target_os_name="Astra",
        hardware_issues=hardware or [],
        blockers=blockers or [],
    )


def workstation(
    workstation_id,
    status="ready",
    department="Office",
    ram=16,
    software=None,
    hardware=None,
    blockers=None,
):
    return NS(
        workstation_ext_id=workstation_id,
        department=department,
        current_os="Windows",
        ram_gb=ram,
        cpu_cores=4,
        disk_gb=256,
        installed_software=software or ["Chrome"],
        assessment=assessment(status, hardware, blockers),
    )


def audit(audit_id, workstations, version=3):
    return NS(
        id=audit_id,
        rules_version=version,
        target_os_name="Astra",
        workstations=workstations,
    )


def compare(current, source, **kwargs):
    defaults = {
        "kind": "all",
        "search": "",
        "offset": 0,
        "limit": 50,
    }
    defaults.update(kwargs)

    return compare_audits(
        current,
        source,
        **defaults,
    )


def test_worsening_status_is_detected():
    source = audit(1, [workstation("WS-1", "ready")])
    current = audit(2, [workstation("WS-1", "blocked")])

    result = compare(current, source)

    assert result.counts["worse"] == 1
    assert result.rows[0].kind == "worse"
    assert result.rows[0].status_before == "ready"
    assert result.rows[0].status_after == "blocked"


def test_improvement_status_is_detected():
    source = audit(1, [workstation("WS-1", "blocked")])
    current = audit(2, [workstation("WS-1", "ready")])

    result = compare(current, source)

    assert result.counts["improved"] == 1
    assert result.rows[0].kind == "improved"


def test_added_workstation_is_detected():
    source = audit(1, [])
    current = audit(2, [workstation("WS-NEW")])

    result = compare(current, source)

    assert result.counts["added"] == 1
    assert result.rows[0].workstation_id == "WS-NEW"


def test_removed_workstation_is_detected():
    source = audit(1, [workstation("WS-OLD")])
    current = audit(2, [])

    result = compare(current, source)

    assert result.counts["removed"] == 1
    assert result.rows[0].workstation_id == "WS-OLD"


def test_hardware_change_without_status_change_is_details():
    source = audit(1, [workstation("WS-1", ram=16)])
    current = audit(2, [workstation("WS-1", ram=32)])

    result = compare(current, source)

    assert result.counts["details"] == 1
    assert "ram_gb" in result.rows[0].changed_fields


def test_software_order_does_not_create_false_change():
    source = audit(
        1,
        [workstation("WS-1", software=["Chrome", "Telegram"])],
    )

    current = audit(
        2,
        [workstation("WS-1", software=["Telegram", "Chrome"])],
    )

    result = compare(current, source)

    assert result.unchanged == 1
    assert result.matching == 0


def test_software_change_is_detected():
    source = audit(
        1,
        [workstation("WS-1", software=["Chrome"])],
    )

    current = audit(
        2,
        [workstation("WS-1", software=["Firefox"])],
    )

    result = compare(current, source)

    assert result.counts["details"] == 1
    assert "installed_software" in result.rows[0].changed_fields


def test_unchanged_workstation_is_counted():
    row = workstation("WS-1")

    result = compare(
        audit(2, [row]),
        audit(1, [row]),
    )

    assert result.unchanged == 1
    assert result.matching == 0


def test_filter_by_change_kind():
    source = audit(
        1,
        [
            workstation("WS-1", "ready"),
            workstation("WS-2", "blocked"),
        ],
    )

    current = audit(
        2,
        [
            workstation("WS-1", "blocked"),
            workstation("WS-2", "ready"),
        ],
    )

    result = compare(
        current,
        source,
        kind="worse",
    )

    assert result.matching == 1
    assert result.rows[0].workstation_id == "WS-1"


def test_search_filters_by_workstation_or_department():
    source = audit(1, [workstation("WS-1"), workstation("WS-2")])

    current = audit(
        2,
        [
            workstation("WS-1", "blocked", department="Office"),
            workstation("WS-2", "blocked", department="Engineering"),
        ],
    )

    result = compare(
        current,
        source,
        search="engineering",
    )

    assert result.matching == 1
    assert result.rows[0].workstation_id == "WS-2"


def test_pagination_does_not_change_total_counts():
    source = audit(
        1,
        [
            workstation("WS-1"),
            workstation("WS-2"),
            workstation("WS-3"),
        ],
    )

    current = audit(
        2,
        [
            workstation("WS-1", "blocked"),
            workstation("WS-2", "blocked"),
            workstation("WS-3", "blocked"),
        ],
    )

    first_page = compare(
        current,
        source,
        offset=0,
        limit=2,
    )

    second_page = compare(
        current,
        source,
        offset=2,
        limit=2,
    )

    assert first_page.matching == 3
    assert second_page.matching == 3

    assert len(first_page.rows) == 2
    assert len(second_page.rows) == 1


def test_comparison_order_is_deterministic():
    source = audit(
        1,
        [
            workstation("ws-z"),
            workstation("WS-a"),
            workstation("WS-B"),
        ],
    )

    current = audit(
        2,
        [
            workstation("ws-z", "blocked"),
            workstation("WS-a", "blocked"),
            workstation("WS-B", "blocked"),
        ],
    )

    result = compare(current, source)

    ids = [row.workstation_id for row in result.rows]

    assert ids == ["WS-a", "WS-B", "ws-z"]


@pytest.mark.parametrize(
    ("kind", "expected"),
    [
        ("worse", 1),
        ("improved", 0),
        ("added", 0),
        ("removed", 0),
        ("details", 0),
    ],
)
def test_comparison_filter_returns_only_requested_kind(
    kind, expected
):
    source = audit(1, [workstation("WS-1", "ready")])
    current = audit(2, [workstation("WS-1", "blocked")])

    result = compare(current, source, kind=kind)

    assert len(result.rows) == expected
