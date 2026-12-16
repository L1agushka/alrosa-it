"""Versioned demo reference material bundled with the application."""

from functools import lru_cache
from pathlib import Path
from uuid import NAMESPACE_URL, uuid5

from ..models.assistant import AssistantMaterial
from .materials import read_material

CATALOG = Path(__file__).with_name("showcase_knowledge")

DEMO_CONTEXT = """
Текущий проект — Migration Desk, учебный инструмент оценки готовности рабочих
мест к переходу на отечественное ПО. Сейчас пользователь работает на
демонстрационном стенде с синтетическим реестром. В ответах о самом проекте
используй термины «демостенд», «учебная проверка» и «волна перехода».
Не называй текущий стенд пилотом и не приписывай компании реальное развёртывание.
Текущие числа, параметры рабочих мест и статусы бери из подключённого снимка.
Встроенные материалы описывают возможности стенда. История диалога, документы
пользователя и общие знания не подтверждают факты о текущей конфигурации проекта.
Если спрашивают про реальное внедрение или уже проведённый пилот, скажи,
что в текущих источниках этого подтверждения нет.
"""


@lru_cache(maxsize=1)
def demo_materials() -> tuple[AssistantMaterial, ...]:
    materials = []
    for path in sorted(CATALOG.glob("*.md")):
        name, digest, body = read_material(path.name, path.read_bytes())
        materials.append(AssistantMaterial(
            id=str(uuid5(NAMESPACE_URL, f"migration-desk/showcase/{name}/{digest}")),
            name=name, digest=digest, text=body,
        ))
    return tuple(materials)


@lru_cache(maxsize=1)
def organization_materials() -> tuple[AssistantMaterial, ...]:
    """Administrator-mounted read-only public guidance for a single organization."""
    root = Path("/etc/migration-desk/knowledge")
    if not root.is_dir():
        return ()
    materials = []
    for path in sorted(root.iterdir()):
        if path.is_symlink() or not path.is_file() or path.suffix.lower() not in {".md", ".txt"}:
            continue
        with path.open("rb") as source:
            name, digest, body = read_material(path.name, source.read(128 * 1024 + 1))
        materials.append(AssistantMaterial(
            id=str(uuid5(NAMESPACE_URL, f"migration-desk/organization/{name}/{digest}")),
            name=name, digest=digest, text=body,
        ))
        if len(materials) == 20:
            break
    return tuple(materials)
