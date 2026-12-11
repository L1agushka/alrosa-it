"""Bounded text extraction and local retrieval for attached project material."""
from hashlib import sha256
from pathlib import PurePosixPath

from ..domain.errors import AuditError
from ..models.assistant import AssistantMaterial
from ..schemas.assistant import MaterialSource
from .material_ranking import rank_scores

MAX_MATERIAL_BYTES = 128 * 1024


def read_material(filename: str, data: bytes) -> tuple[str, str, str]:
    name = PurePosixPath(filename.replace("\\", "/")).name.strip()
    if len(name) > 160 or any(ord(char) < 32 for char in name) or not name.casefold().endswith((".txt", ".md")):
        raise AuditError("invalid_material_type", "Выберите документ TXT или Markdown", 422)
    if len(data) > MAX_MATERIAL_BYTES:
        raise AuditError("material_too_large", "Размер документа больше 128 КБ", 413)
    try:
        value = data.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise AuditError("invalid_material_encoding", "Сохраните документ в кодировке UTF-8", 422) from exc
    if not value.strip() or "\0" in value:
        raise AuditError("invalid_material_text", "В документе нет читаемого текста", 422)
    return name, sha256(data).hexdigest(), value


def find_sources(query: str, materials: list[AssistantMaterial]) -> list[MaterialSource]:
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
    return [MaterialSource(id=material.id, name=material.name, digest=material.digest, line=line, excerpt=text)
            for score, (material, line, text) in ranked[:3] if score > 0]
