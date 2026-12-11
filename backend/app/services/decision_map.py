"""Draw.io pages built from the saved assessment, without a model call."""
from dataclasses import dataclass
from textwrap import wrap

from ..models import Workstation
from ..models.enums import BlockerSeverity
from ..schemas.migration_conditions import ConditionsRevision


BG, PANEL, BORDER = "#192225", "#233136", "#405257"
INK, MUTED, MINT, AMBER, CORAL = "#f0f6f2", "#becdc8", "#a7dbc5", "#f4cd91", "#f6a99e"
WIDTH = 930
STATUSES = {
    "ready": ("Готово по правилам", MINT),
    "upgrade_required": ("Нужна подготовка", AMBER),
    "blocked": ("Переход заблокирован", CORAL),
    "unassessed": ("Без оценки", MUTED),
}


@dataclass(frozen=True)
class Place:
    name: str
    department: str
    status: str
    target: str
    wave: int | None
    specs: tuple[int, int, int]
    hardware: tuple[str, ...]
    software: tuple[str, ...]
    other: tuple[str, ...]

    @classmethod
    def from_row(cls, row: Workstation) -> "Place":
        assessment = row.assessment
        blockers = sorted(assessment.blockers, key=lambda blocker: blocker.message) if assessment else []
        hardware = dict.fromkeys((assessment.hardware_issues or []) if assessment else [])
        for item in blockers:
            if item.severity == BlockerSeverity.hardware:
                hardware.setdefault(item.message)
        return cls(row.workstation_ext_id, row.department or "Подразделение не указано",
                   assessment.status.value if assessment else "unassessed",
                   assessment.target_os.name if assessment else "",
                   assessment.wave if assessment else None,
                   (row.cpu_cores, row.ram_gb, row.disk_gb), tuple(hardware),
                   tuple(item.message for item in blockers if item.severity == BlockerSeverity.software),
                   tuple(item.message for item in blockers if item.severity == BlockerSeverity.os))

    @property
    def reasons(self) -> set[str]:
        return set(self.hardware + self.software + self.other)


class Page:
    def __init__(self, suffix: str, title: str, subtitle: str, *, height: int = 608):
        self.id = "decision-" + suffix
        self.title = title
        self.height = height
        self.boxes: list[dict] = []
        self.edges: list[dict] = []
        self.text("heading", title, 30, 13, 870, size=34, bold=True)
        self.text("subtitle", subtitle, 30, 63, 870, size=19, color=MUTED)

    def box(self, id_, x, y, width, height, *, text="", color=INK, fill="none",
            stroke="none", size=21, bold=False, link=None, radius=8):
        box = dict(id=id_, text=text, x=x, y=y, width=width, height=height, color=color,
                   fill=fill, stroke=stroke, kind="detail", dashed=False, font_size=size,
                   bold=bold, radius=radius)
        if link:
            box["link_page"] = "decision-" + link
        self.boxes.append(box)

    def text(self, id_, content, x, y, width, *, size=21, color=INK, bold=False, lines=1):
        limit = max(8, int((width - 26) / (size * .59)))
        content = "\n".join(wrap(" ".join(str(content).split()), width=limit,
                                 max_lines=lines, placeholder="…"))
        self.box(id_, x, y, width, lines * (size + 6) + 20, text=content,
                 color=color, size=size, bold=bold)

    def panel(self, id_, title, content, x, y, width, height, *, accent=BORDER, size=22, lines=3):
        self.box(id_, x, y, width, height, fill=PANEL, stroke=accent)
        self.text(id_ + "-title", title, x + 8, y + 4, width - 16, size=19, bold=True, color=MUTED)
        self.text(id_ + "-value", content, x + 8, y + 41, width - 16, size=size, lines=lines)

    def link(self, dest, label, x, y, *, width=196):
        self.box("link-" + dest, x, y, width, 51, text=label, fill=PANEL, stroke=MINT,
                 color=MINT, size=18, bold=True, link=dest)

    def edge(self, source, target, points, color=MINT):
        self.edges.append(dict(id=f"route-{source}-{target}", source=source, target=target,
                               points=points, color=color, rule_id="", start_arrow="none",
                               end_arrow="open", dashed=False))

    def dump(self):
        return dict(id=self.id, title=self.title, width=WIDTH, height=self.height,
                    background=BG, boxes=self.boxes, edges=self.edges)


def _issues(page, id_, title, items, x, *, width=275, y=164, accent=BORDER):
    if not items:
        page.panel(id_, title, "Замечаний нет", x, y, width, 232, accent=accent)
        return
    page.panel(id_, title, "", x, y, width, 232, accent=accent)
    for n, issue in enumerate(items[:2]):
        page.text(f"{id_}-{n}", issue, x + 8, y + 41 + 70 * n, width - 16, size=17, lines=2)
    if len(items) > 2:
        page.text(f"{id_}-extra", f"Ещё замечаний: {len(items) - 2}", x + 8, y + 181,
                  width - 16, size=16, color=MUTED)


def _overview(context, place, compare, has_plan):
    audit = context["audit_id"]
    counts = {key: 0 for key in STATUSES}
    for row in context["distribution"]:
        counts[row["status"]] += row["count"]
    total = sum(counts.values())
    page = Page("overview", "Карта решений", f"Проверка №{audit}  ·  {total} рабочих мест")
    x = 42
    for key, (label, color) in STATUSES.items():
        count = counts[key]
        page.box(key, x, 123, 201, 132, fill=PANEL, stroke=BORDER)
        page.text(key + "-count", count, x + 7, 125, 180, size=35, color=color, bold=True)
        page.text(key + "-caption", label, x + 7, 184, 186, size=19, lines=2)
        x += 215
    x = 42
    for key, count in counts.items():
        width = 846 * count / total if total else 0
        if width:
            page.box("bar-" + key, x, 268, width, 10, fill=STATUSES[key][1], radius=0)
            x += width
    label, color = STATUSES[place.status]
    page.panel("example", f"Рабочее место  ·  {place.name}",
               f"{label}  ·  {place.department}", 42, 315, 846, 127, accent=color, lines=2)
    page.link("graph", "Граф решений →", 42, 469)
    page.link("place", "Карточка места →", 258, 469)
    if compare:
        page.link("compare", "До и после →", 474, 469)
    page.link("plan", "План →" if has_plan else "Статус плана →", 690 if compare else 474, 469)
    page.text("note", "Статусы рассчитаны по правилам проверки. Фактический переход подтверждается отдельно.",
              42, 542, 846, size=17, color=MUTED)
    return page


def _graph(audit, place):
    label, color = STATUSES[place.status]
    page = Page("graph", "Граф решений", f"Проверка №{audit}  ·  {place.name}", height=746)
    page.panel("registry", "Рабочее место", place.name, 310, 119, 310, 106, lines=1, accent=MINT)
    branches = [
        ("hardware", "Оборудование", place.hardware, 42, AMBER),
        ("software", "Совместимость ПО", place.software, 328, CORAL),
        ("system", "Условия ОС", place.other, 614, MINT),
    ]
    for id_, title, reasons, x, tone in branches:
        center = x + 137
        summary = "Оценки нет" if place.status == "unassessed" else (
            f"Замечания · {len(reasons)}" if reasons else "Замечаний нет"
        )
        page.panel(id_, title, summary, x, 286, 274, 144, lines=1, accent=tone if reasons else BORDER)
        if reasons:
            example = reasons[0].split(" · ", 1)[0] if id_ == "software" else reasons[0]
            page.text(id_ + "-example", example, x + 8, 357, 258, size=17, color=MUTED, lines=2)
        page.edge("registry", id_, [[465,225],[465,256],[center,256],[center,286]], tone if reasons else MUTED)
        page.edge(id_, "outcome", [[center,430],[center,459],[465,459],[465,486]], tone if reasons else MUTED)
    page.panel("outcome", "Результат проверки", label, 286, 486, 358, 110, accent=color, lines=1)
    action = {
        "ready": "Дальше: проверить рабочие сценарии на целевой системе.",
        "upgrade_required": "Дальше: устранить замечания и повторить проверку.",
        "blocked": "Дальше: проверить условия снятия блокировки и повторить расчёт.",
        "unassessed": "Дальше: запустить проверку рабочего места.",
    }
    page.text("next", action[place.status], 42, 609, 846, size=19, color=MUTED)
    page.link("overview", "← Сводка", 42, 667)
    page.link("place", "Разобрать причины →", 258, 667, width=218)
    page.link("plan", "К плану →", 692, 667)
    return page


def _place(audit, place, compare):
    page = Page("place", "Карточка рабочего места", f"Проверка №{audit}  ·  {place.name}  ·  {place.department}")
    cpu, ram, disk = place.specs
    detail = f"{cpu} ядер CPU  ·  {ram} ГБ ОЗУ  ·  диск {disk} ГБ"
    if place.target:
        detail += f"  ·  Целевая ОС: {place.target}"
    page.text("specs", detail, 42, 102, 846, size=19, bold=True, lines=2)
    if place.status == "unassessed":
        page.panel("not-assessed", "Без оценки", "В этой проверке для рабочего места нет результата.",
                   42, 177, 846, 120)
    else:
        _issues(page, "hardware", "Оборудование", place.hardware, 42, accent=AMBER if place.hardware else BORDER)
        _issues(page, "software", "Совместимость ПО", place.software, 328, accent=CORAL if place.software else BORDER)
        _issues(page, "system", "Условия ОС", place.other, 614)
    label, color = STATUSES[place.status]
    summary = f"{label}  ·  Расчётная волна: {place.wave}" if place.wave else label
    page.text("result", summary, 42, 416, 846, size=23, color=color, bold=True)
    page.link("overview", "← Сводка", 42, 500)
    page.link("graph", "← Граф решений", 258, 500)
    if compare:
        page.link("compare", "До и после →", 474, 500)
    page.link("plan", "К плану →", 692, 500)
    return page


def _compare(audit, source, place, previous):
    page = Page("compare", "До и после проверки", f"Рабочее место {place.name}  ·  Проверка №{source} → №{audit}")
    for id_, row, x in (("before", previous, 42), ("after", place, 478)):
        label, color = STATUSES[row.status]
        cpu, ram, disk = row.specs
        page.panel(id_, ("До" if id_ == "before" else "После") + f"  ·  {label}",
                   f"{cpu} ядер CPU  ·  {ram} ГБ ОЗУ  ·  диск {disk} ГБ", x, 124, 410, 126,
                   accent=color, size=20, lines=2)
    cleared, added = sorted(previous.reasons - place.reasons), sorted(place.reasons - previous.reasons)
    for id_, title, reasons, x in (("cleared", "Снятые замечания", cleared, 42),
                                    ("added", "Новые замечания", added, 478)):
        _issues(page, id_, title, reasons, x, y=266, width=410)
    page.link("overview", "← Сводка", 42, 520)
    page.link("place", "Карточка места →", 258, 520)
    page.link("plan", "К плану →", 692, 520)
    return page


def _plan(audit, conditions):
    steps = conditions.conditions.steps if conditions else []
    subtitle = f"Проверка №{audit}"
    if steps:
        subtitle += f"  ·  Версия плана {conditions.revision}  ·  {len(steps)} шагов"
    page = Page("plan", "Сохранённый план", subtitle, height=685)
    if not steps:
        page.panel("empty", "Шагов пока нет",
                   "Добавьте и сохраните шаги в разделе «Шаги и условия». Они появятся на этом листе.",
                   42, 144, 846, 166)
    for n, step in enumerate(steps[:3]):
        status = {"planned": "Запланирован", "working": "В работе", "done": "Выполнен"}[step.status]
        y = 115 + n * 147
        page.box(f"step-{n}", 42, y, 846, 133, fill=PANEL, stroke=BORDER)
        page.text(f"title-{n}", f"{n + 1}. {step.title}", 50, y + 2, 820, size=20, bold=True, lines=1)
        page.text(f"owner-{n}", f"{status}  ·  {step.owner or 'Ответственный не назначен'}", 50, y + 39, 820,
                  size=17, color=MINT)
        page.text(f"rule-{n}", step.criteria or "Критерий завершения не задан", 50, y + 70, 820, size=17, lines=2)
    if len(steps) > 3:
        page.text("remaining", f"Первые 3 шага из {len(steps)}. Весь план доступен в разделе «Шаги и условия».",
                  42, 557, 846, size=17, color=MUTED)
    page.link("overview", "← Сводка", 42, 610)
    page.link("graph", "← Граф решений", 258, 610)
    return page


def decision_pages(context: dict, rows, previous_rows, source_id: int | None,
                   conditions: ConditionsRevision | None) -> list[dict]:
    if not rows:
        return []
    pairs = [(Place.from_row(row), Place.from_row(previous_rows[row.workstation_ext_id])
              if row.workstation_ext_id in previous_rows else None) for row in rows]
    place, previous = max(pairs, key=lambda pair: (
        bool(pair[1] and (pair[0].reasons != pair[1].reasons or pair[0].specs != pair[1].specs)),
        pair[0].status == "blocked",
        bool(pair[0].hardware and pair[0].software),
    ))
    audit = context["audit_id"]
    pages = [_overview(context, place, previous is not None, bool(conditions and conditions.conditions.steps)),
             _graph(audit, place), _place(audit, place, previous is not None)]
    if previous is not None:
        pages.append(_compare(audit, source_id, place, previous))
    pages.append(_plan(audit, conditions))
    return [page.dump() for page in pages]
