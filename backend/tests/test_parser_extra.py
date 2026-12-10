
from io import BytesIO

import pytest
from openpyxl import Workbook

from app.services.parser import (
    ParserError,
    parse_audit_file,
)

from app.services.audit import (
    ImportAudit,
    parse_inventory,
)

from app.domain.errors import AuditError


HEADER = (
    "workstation_id,department,ram_gb,cpu_cores,"
    "disk_gb,installed_software\n"
)


def make_csv(row):
    return (HEADER + row + "\n").encode("utf-8")


def make_xlsx():
    workbook = Workbook()
    sheet = workbook.active

    sheet.append([
        "workstation_id",
        "department",
        "ram_gb",
        "cpu_cores",
        "disk_gb",
        "installed_software",
    ])

    sheet.append([
        "WS-XLSX-1",
        "Office",
        16,
        8,
        256,
        "Chrome;Telegram",
    ])

    buffer = BytesIO()
    workbook.save(buffer)
    return buffer.getvalue()


def test_csv_utf8_bom_is_supported():
    data = ("\ufeff" + HEADER + "WS-1,Office,8,4,120,Chrome\n").encode(
        "utf-8"
    )

    result = parse_audit_file(data, "inventory.csv")

    assert len(result) == 1
    assert result.iloc[0]["workstation_id"] == "WS-1"


def test_semicolon_csv_is_supported():
    data = (
        "workstation_id;department;ram_gb;cpu_cores;"
        "disk_gb;installed_software\n"
        "WS-1;Office;8;4;120;Chrome\n"
    ).encode()

    result = parse_audit_file(data, "inventory.csv")

    assert result.iloc[0]["department"] == "Office"


def test_valid_xlsx_is_supported():
    result = parse_audit_file(make_xlsx(), "inventory.xlsx")

    assert len(result) == 1
    assert result.iloc[0]["workstation_id"] == "WS-XLSX-1"


def test_corrupted_xlsx_is_rejected():
    with pytest.raises(ParserError):
        parse_audit_file(
            b"not a zip archive",
            "inventory.xlsx",
        )


@pytest.mark.parametrize(
    "filename",
    [
        "inventory.txt",
        "inventory.exe",
        "inventory.json",
        "inventory",
    ],
)
def test_unsupported_extensions_are_rejected(filename):
    with pytest.raises(ParserError, match="Неподдерживаемый"):
        parse_audit_file(b"content", filename)


@pytest.mark.parametrize(
    "data",
    [
        b"",
        b"workstation_id,department\n",
    ],
)
def test_empty_or_header_only_csv_is_rejected(data):
    with pytest.raises(ParserError):
        parse_audit_file(data, "inventory.csv")


def test_missing_required_column_is_rejected():
    data = (
        "workstation_id,department,ram_gb,cpu_cores\n"
        "WS-1,Office,8,4\n"
    ).encode()

    with pytest.raises(ParserError, match="отсутствуют"):
        parse_audit_file(data, "inventory.csv")


def test_too_many_columns_are_rejected():
    columns = [
        "workstation_id",
        "department",
        "ram_gb",
        "cpu_cores",
        "disk_gb",
        "installed_software",
    ] + [f"extra_{i}" for i in range(27)]

    data = (
        ",".join(columns)
        + "\n"
        + ",".join(["WS-1", "Office", "8", "4", "120", "Chrome"] + ["x"] * 27)
    ).encode()

    with pytest.raises(ParserError, match="32"):
        parse_audit_file(data, "inventory.csv")


def test_empty_workstation_id_is_rejected():
    data = make_csv(",Office,8,4,120,Chrome")

    with pytest.raises(ParserError, match="Идентификатор"):
        parse_audit_file(data, "inventory.csv")


def test_empty_department_is_replaced_with_default():
    data = make_csv("WS-1,,8,4,120,Chrome")

    result = parse_audit_file(data, "inventory.csv")

    assert result.iloc[0]["department"] == "Общий"


def test_zero_hardware_values_are_parsed():
    data = make_csv("WS-1,Office,0,0,0,Chrome")

    result = parse_audit_file(data, "inventory.csv")

    assert result.iloc[0]["ram_gb"] == 0
    assert result.iloc[0]["cpu_cores"] == 0
    assert result.iloc[0]["disk_gb"] == 0


@pytest.mark.parametrize(
    "filename",
    [
        "../inventory.csv",
        "folder/inventory.csv",
        "folder\\inventory.csv",
        "",
        "bad\nname.csv",
    ],
)
def test_import_rejects_unsafe_filename(filename):
    with pytest.raises(AuditError) as error:
        parse_inventory(
            ImportAudit(
                make_csv("WS-1,Office,8,4,120,Chrome"),
                filename,
                "Astra",
                1,
            )
        )

    assert error.value.code == "invalid_filename"


def test_import_rejects_file_larger_than_limit():
    with pytest.raises(AuditError) as error:
        parse_inventory(
            ImportAudit(
                b"x" * (10 * 1024 * 1024 + 1),
                "inventory.csv",
                "Astra",
                1,
            )
        )

    assert error.value.status_code == 413


def test_duplicate_software_names_are_removed_preserving_order():
    data = make_csv(
        "WS-1,Office,8,4,120,Chrome; Telegram; Chrome; Telegram"
    )

    result = parse_inventory(
        ImportAudit(data, "inventory.csv", "Astra", 1)
    )

    assert result[0].installed_software == (
        "Chrome",
        "Telegram",
    )


def test_optional_user_fullname_is_normalized():
    data = (
        "workstation_id,department,ram_gb,cpu_cores,"
        "disk_gb,installed_software,user_fullname\n"
        "WS-1,Office,8,4,120,Chrome,   \n"
    ).encode()

    result = parse_inventory(
        ImportAudit(data, "inventory.csv", "Astra", 1)
    )

    assert result[0].user_fullname is None
