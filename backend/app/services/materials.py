"""Bounded text extraction and local retrieval for attached project material."""
import re
import subprocess
import sys
from hashlib import sha256
from pathlib import Path, PurePosixPath

from ..domain.errors import AuditError
from ..models.assistant import AssistantMaterial
from ..schemas.assistant import MaterialSource
from .material_ranking import rank_scores

MAX_MATERIAL_BYTES = 900 * 1024
MAX_TEXT_BYTES = 128 * 1024


def read_material(filename: str, data: bytes) -> tuple[str, str, str]:
    name = PurePosixPath(filename.replace("\\", "/")).name.strip()
    if len(name) > 160 or any(ord(char) < 32 for char in name) or not name.casefold().endswith((".txt", ".md", ".pdf", ".docx")):
        raise AuditError("invalid_material_type", "Выберите документ PDF, DOCX, TXT или Markdown", 422)
    digest = sha256(data).hexdigest()
    if len(data) > MAX_MATERIAL_BYTES:
        raise AuditError("material_too_large", "Размер файла больше 900 КБ", 413)
    if name.casefold().endswith((".pdf", ".docx")):
        try:
            result = subprocess.run(
                [sys.executable, "-I", str(Path(__file__).with_name("document_text.py")), Path(name).suffix.lower()],
                input=data, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=8, check=True, env={},
            )
            data = result.stdout
        except (subprocess.SubprocessError, OSError) as exc:
            raise AuditError("invalid_document", "Не удалось прочитать документ. Проверьте формат и защиту паролем", 422) from exc
    if len(data) > MAX_TEXT_BYTES:
        raise AuditError("material_too_large", "Объём текста больше 128 КБ", 413)
    try:
        value = data.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise AuditError("invalid_material_encoding", "Сохраните документ в кодировке UTF-8", 422) from exc
    if not value.strip() or "\0" in value:
        raise AuditError("invalid_material_text", "В документе нет читаемого текста", 422)
    return name, digest, value


def find_sources(query: str, materials: list[AssistantMaterial], *, selected: bool = False) -> list[MaterialSource]:
    # The Sinoniks approach ranks authorized fragments and keeps provenance on each hit.
    units = []
    for material in materials:
        current = []
        size, start = 0, 1
        for line, text in enumerate(material.text.splitlines(), 1):
            if not text.strip() or size + len(text) > 1100:
                if current:
                    units.append((material, start, "\n".join(current)))
                current, size = [], 0
            if text.strip():
                if len(text) > 1100:
                    units.extend((material, line, text[offset:offset + 1100]) for offset in range(0, len(text), 1100))
                    continue
                if not current:
                    start = line
                current.append(text)
                size += len(text) + 1
        if current:
            units.append((material, start, "\n".join(current)))
    ranked = sorted(zip(rank_scores(query, [text for _, _, text in units]), units), key=lambda row: -row[0])
    hits = [unit for score, unit in ranked if score > 0]
    overview = re.search(
        r"\b(сравни(?:ть|те)?|сопоставь|перескажи|обобщи|резюме|summarize|compare|о ч[её]м|краткое содержание)\b",
        query, re.I,
    )
    if selected and overview:
        # A broad request like "summarize this" may share no words with the file.
        # Include at least the best passage (or the opening) from each chosen version.
        first = {}
        for _, unit in ranked:
            first.setdefault(unit[0].id, unit)
        hits = [*first.values(), *(unit for unit in hits if unit not in first.values())]
    return [MaterialSource(id=material.id, name=material.name, digest=material.digest, line=line, excerpt=text)
            for material, line, text in hits[:5 if selected else 3]]
