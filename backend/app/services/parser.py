"""
Парсинг входных файлов (CSV / Excel) в pandas DataFrame.
Отдельный слой — чтобы scoring.py не знал, откуда пришли данные.
"""
import io
from zipfile import ZipFile, BadZipFile
from typing import List

import pandas as pd

MAX_COLUMNS = 32

REQUIRED_COLUMNS: List[str] = [
    "workstation_id",
    "department",
    "ram_gb",
    "cpu_cores",
    "disk_gb",
    "installed_software",
]
TEXT_COLUMNS = dict.fromkeys(("workstation_id", "department", "user_fullname", "current_os", "installed_software"), str)


class ParserError(ValueError):
    """Ошибка парсинга входного файла."""


def parse_audit_file(file_bytes: bytes, filename: str) -> pd.DataFrame:
    """
    Читает CSV или Excel в DataFrame.
    Поддерживает автоопределение разделителя для CSV.
    """
    if not filename:
        raise ParserError("Имя файла не указано.")

    lower = filename.lower()

    try:
        if lower.endswith(".csv"):
            df = pd.read_csv(
                io.BytesIO(file_bytes),
                sep=None,
                engine="python",
                encoding="utf-8-sig",
                dtype=TEXT_COLUMNS,
                keep_default_na=False,
            )
        elif lower.endswith(".xlsx"):
            # Compressed upload limits alone do not bound XLSX expansion.
            try:
                with ZipFile(io.BytesIO(file_bytes)) as archive:
                    if sum(info.file_size for info in archive.infolist()) > 64 * 1024 * 1024:
                        raise ParserError("Распакованный XLSX превышает лимит 64 МиБ.")
            except BadZipFile as exc:
                raise ParserError("Файл XLSX повреждён.") from exc
            df = pd.read_excel(io.BytesIO(file_bytes), dtype=TEXT_COLUMNS, keep_default_na=False)
        else:
            raise ParserError(
                "Неподдерживаемый формат файла. Допустимы CSV и Excel (.xlsx)."
            )
    except ParserError:
        raise
    except UnicodeError:
        message = "Сохраните CSV в кодировке UTF-8." if lower.endswith(".csv") else "Файл XLSX повреждён."
        raise ParserError(message) from None
    except pd.errors.EmptyDataError:
        raise ParserError("Файл пустой или не содержит данных.") from None
    except Exception:
        raise ParserError("Не удалось прочитать файл. Сверьте формат и колонки с шаблоном.") from None

    if df.empty:
        raise ParserError("Файл пустой или не содержит данных.")

    if not isinstance(df.index, pd.RangeIndex):
        raise ParserError("Число полей в строке CSV не совпадает с заголовком. Проверьте разделители и кавычки.")

    if len(df.columns) > MAX_COLUMNS:
        raise ParserError(
            f"Слишком много столбцов: разрешено не более {MAX_COLUMNS}"
        )

    missing = [col for col in REQUIRED_COLUMNS if col not in df.columns]
    if missing:
        raise ParserError(
            f"В файле отсутствуют обязательные колонки: {', '.join(missing)}"
        )

    if len(df) > 20000:
        raise ParserError("Лимит одного аудита: 20 000 рабочих мест.")
    for column in ("ram_gb", "cpu_cores", "disk_gb"):
        values = pd.to_numeric(df[column], errors="coerce")
        invalid = values.isna() | (values < 0) | (values > 1048576) | (values % 1 != 0)
        if invalid.any():
            raise ParserError(f"{column}: нужны целые неотрицательные значения (строка {int(invalid.to_numpy().nonzero()[0][0]) + 2})")
        df[column] = values.astype(int)
    df["workstation_id"] = df["workstation_id"].fillna("").astype(str).str.strip()
    if (df["workstation_id"].str.len() == 0).any() or (df["workstation_id"].str.len() > 100).any():
        raise ParserError("Идентификатор рабочего места должен содержать 1–100 символов.")
    if df["workstation_id"].duplicated().any():
        raise ParserError("Идентификаторы рабочих мест в одном аудите должны быть уникальными.")
    df["department"] = df["department"].fillna("Общий").astype(str).str.strip().replace("", "Общий")
    if (df["department"].str.len() > 255).any():
        raise ParserError("Название группы длиннее 255 символов.")
    return df
