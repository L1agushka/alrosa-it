"""Server-owned scene and draw.io adapter for the reused Sinoniks viewer contract."""
from xml.etree.ElementTree import Element, SubElement, tostring
from textwrap import wrap
from ..schemas.assistant import MigrationDiagram


def build_analysis_pages(context: dict) -> list[dict]:
    """Deterministic infographic: values never come from the model's prose."""
    colors = {"ready": "#9ad3be", "upgrade_required": "#c4c4ce", "blocked": "#85858f", "unassessed": "#55555e"}
    labels = {"ready": "Соответствуют правилам", "upgrade_required": "Требуют подготовки",
              "blocked": "Переход заблокирован", "unassessed": "Без оценки"}
    actions = {"ready": "Подтвердить рабочие сценарии перед переходом",
               "upgrade_required": "Устранить замечания и повторить проверку",
               "blocked": "Сначала устранить блокирующие факторы",
               "unassessed": "Выполнить проверку этих рабочих мест"}
    rows = context["distribution"]
    counts = {key: sum(row["count"] for row in rows if row["status"] == key) for key in colors}
    total = sum(counts.values())

    def text(boxes, id_, value, x, y, width=424, size=18, color="#e8e8ed", bold=False):
        lines = "\n".join(wrap(str(value), width=max(12, int(width / (size * .57)))))
        height = len(lines.splitlines()) * (size + 6) + 24
        boxes.append(dict(id=id_, text=lines, x=x, y=y, width=width, height=height,
                          kind="detail", fill="none", stroke="none", color=color,
                          dashed=False, font_size=size, bold=bold))
        return height

    def bar(boxes, id_, x, y, width, height, color):
        if width > 0:
            boxes.append(dict(id=id_, text="", x=x, y=y, width=width, height=height,
                              kind="detail", fill=color, stroke="none", color=color,
                              dashed=False, font_size=18, radius=0))

    def header(boxes, title, subtitle):
        text(boxes, "heading", title, 16, 8, 448, 24, bold=True)
        text(boxes, "source", subtitle, 16, 52, 448, 16, "#c4c4ce")

    boxes = []
    header(boxes, "Очереди перехода", f"Проверка №{context['audit_id']} · {total} рабочих мест")
    y = 112
    for key, count in counts.items():
        if key == "unassessed" and not count:
            continue
        text(boxes, "label:" + key, labels[key], 16, y, 324, 20, bold=True)
        text(boxes, "count:" + key, str(count), 366, y - 4, 98, 28, colors[key], True)
        bar(boxes, "track:" + key, 28, y + 48, 424, 8, "#38383f")
        bar(boxes, "bar:" + key, 28, y + 48, 424 * count / max(1, total), 8, colors[key])
        pct = round(count * 100 / total, 1) if total else 0
        text(boxes, "share:" + key, f"{pct:g}% реестра", 16, y + 60, 424, 16, "#c4c4ce")
        height = text(boxes, "action:" + key, actions[key], 16, y + 94, 424, 18)
        y += 94 + height + 20
    y += text(boxes, "note", "Статусы отражают заданные правила, а не подтверждённый переход.", 16, y, 448, 16, "#c4c4ce") + 16
    pages = [dict(id="queues", title="Очереди перехода", width=480, height=y, boxes=boxes, edges=[])]
    boxes = []
    header(boxes, "Что мешает переходу", f"Проверка №{context['audit_id']} · затронутые рабочие места")
    y = 112
    obstacles = context.get("obstacles", [])
    for index, obstacle in enumerate(obstacles):
        count = obstacle["workstations"]
        height = text(boxes, f"reason:{index}", obstacle["reason"], 16, y, 320, 18)
        text(boxes, f"affected:{index}", f"{count} мест", 346, y, 118, 18, "#c4c4ce", True)
        bar(boxes, f"obstacle:{index}", 28, y + height, 424 * count / max(1, total), 5, "#85858f")
        y += height + 24
    if not obstacles:
        y += text(boxes, "no-obstacles", "В сохранённой проверке препятствия ПО не зафиксированы.", 16, y, 424, 18, "#c4c4ce")
    note = "Показаны до 5 причин ПО. Одно место может иметь несколько причин. Статусы отражают заданные правила, а не подтверждённый переход."
    y += text(boxes, "note", note, 16, y + 8, 448, 16, "#c4c4ce") + 32
    pages.append(dict(id="obstacles", title="Препятствия ПО", width=480, height=y, boxes=boxes, edges=[]))
    groups = {}
    for row in rows:
        groups.setdefault(row["department"], {key: 0 for key in colors})[row["status"]] += row["count"]
    ordered = sorted(groups.items(), key=lambda item: (-sum(item[1].values()), item[0]))
    maximum = max((sum(values.values()) for _, values in ordered), default=1)
    for offset in range(0, min(24, len(ordered)), 6):
        boxes = []
        header(boxes, "Готовность подразделений", f"Проверка №{context['audit_id']} · длина полосы = число мест")
        y = 112
        for index, (name, values) in enumerate(ordered[offset:offset + 6]):
            subtotal = sum(values.values())
            y += text(boxes, f"group:{index}", f"{name} · {subtotal} мест", 16, y, 448, 20, bold=True)
            x = 28
            for key, count in values.items():
                width = 424 * count / max(1, maximum)
                bar(boxes, f"group:{index}:{key}", x, y, width, 16, colors[key])
                x += width
            y += 24
            detail = " · ".join(f"{labels[key]}: {count}" for key, count in values.items() if count)
            y += text(boxes, f"detail:{index}", detail, 16, y, 424, 16, "#c4c4ce") + 16
        y += text(boxes, "legend", "Мята — соответствуют правилам; светлый — подготовка; серый — блокировка; тёмный — без оценки.", 16, y, 448, 16, "#c4c4ce") + 16
        if len(ordered) > 24:
            y += text(boxes, "group-limit", f"Показаны 24 крупнейших подразделения из {len(ordered)}. Сводка учитывает все подразделения.", 16, y, 448, 16, "#c4c4ce") + 16
        pages.append(dict(id=f"departments-{offset}", title=f"Подразделения {offset + 1}–{min(offset + 6, len(ordered))}",
                          width=480, height=y, boxes=boxes, edges=[]))
    return pages


def build_scene(diagram: MigrationDiagram, context: dict | None = None) -> dict:
    if context and context.get("distribution"):
        scene = build_path_scene(diagram) if diagram.layout == "migration_path" else build_scene(diagram)
        scene["pages"] = [build_migration_map(context)] + build_analysis_pages(context) + scene["pages"]
        return scene
    if diagram.layout == "migration_path":
        return build_path_scene(diagram)
    columns = {"current": 0, "checks": 1, "preparation": 1, "target": 2}
    cursors = {name: 64 for name in columns}
    boxes = [{"id": "stage-" + name, "text": title, "x":24 + col * 280, "y":8,
              "width":240, "height":36, "kind":"detail", "fill":"none", "stroke":"none",
              "color":"#e8e8ed", "dashed":False, "font_size":18, "bold":True}
             for name, col, title in (("current",0,"Текущая среда"),("preparation",1,"Подготовка"),("target",2,"Целевая среда"))]
    positions = {}
    labels = {"known": "", "proposed": "Предложение: ", "unknown": "Уточнить: "}
    for node in diagram.nodes:
        x, y = 24 + columns[node.stage] * 280, cursors[node.stage]
        prefix = "" if node.label.casefold().startswith(("уточн", "предлож")) else labels[node.state]
        lines = wrap(prefix + node.label, width=23)
        height = max(96, len(lines) * 22 + 24)
        cursors[node.stage] += height + 36
        positions[node.id] = (x, y, height)
        boxes.append({"id": "node:" + node.id, "text": "\n".join(lines), "x": x, "y": y,
                      "width": 240, "height": height, "kind": "node",
                      "fill": "#303035", "stroke": "#9ad3be" if node.state == "known" else "#8e8e98",
                      "color": "#e8e8ed", "dashed": node.state != "known", "font_size": 16})
    edges = []
    for index, edge in enumerate(diagram.edges):
        a, b = positions[edge.source], positions[edge.target]
        edges.append({"id": f"edge:{index}", "source": "node:" + edge.source, "target": "node:" + edge.target,
                      "points": [[a[0] + 240, a[1] + a[2] / 2], [b[0], b[1] + b[2] / 2]], "color": "#9d9da8",
                      "rule_id": edge.label, "start_arrow": "none", "end_arrow": "open", "dashed": False})
    return {"schema_version": 1, "background": "#252528", "pages": [{"id": "migration",
            "title": diagram.title, "width": 864, "height": max(300, max(cursors.values()) + 24),
            "boxes": boxes, "edges": edges}]}


def build_path_scene(diagram: MigrationDiagram) -> dict:
    """A readable single migration route; no model-generated spaghetti layout."""
    stages = [("current","Текущая среда"),("checks","Проверки совместимости"),
              ("preparation","Подготовка к переходу"),("target","Целевая среда")]
    by_stage = {node.stage:node for node in diagram.nodes}
    boxes, edges = [], []
    y, previous = 20, None
    for stage, title in stages:
        node = by_stage[stage]
        lines = wrap(node.label, width=38)
        height = max(100, 54 + len(lines) * 24)
        node_id = "node:" + node.id
        boxes.append({"id":node_id,"text":"", "x":28,"y":y,"width":424,"height":height,
                      "kind":"zone","fill":"#303035","stroke":"#9ad3be" if stage == "current" else "#8e8e98",
                      "color":"#e8e8ed","dashed":node.state == "unknown","font_size":18})
        boxes.append({"id":"title:"+node.id,"text":title,"x":40,"y":y+4,"width":400,"height":30,
                      "kind":"detail","fill":"none","stroke":"none","color":"#e8e8ed",
                      "dashed":False,"font_size":18,"bold":True})
        boxes.append({"id":"body:"+node.id,"text":"\n".join(lines),"x":40,"y":y+34,
                      "width":400,"height":height-40,"kind":"detail","fill":"none","stroke":"none",
                      "color":"#c4c4ce","dashed":False,"font_size":18})
        if previous:
            edges.append({"id":"edge:"+stage,"source":previous[0],"target":node_id,
                          "points":[[240,previous[1]],[240,y]],"color":"#9ad3be","rule_id":"Следующий этап",
                          "start_arrow":"none","end_arrow":"open","dashed":False})
        previous = (node_id, y + height)
        y += height + 36
    return {"schema_version":1,"background":"#252528","pages":[{"id":"migration","title":diagram.title,
            "width":480,"height":y-12,"boxes":boxes,"edges":edges}]}


def build_migration_map(context: dict) -> dict:
    """An explicit branching route, with audit-owned counts and planned target."""
    boxes, edges = [], []
    rows = context["distribution"]
    total = sum(row["count"] for row in rows)

    def node(id_, title, body, x, y, width, height, *, planned=False, accent=False):
        boxes.append(dict(id="node:" + id_, text="", x=x, y=y, width=width, height=height,
            kind="zone", fill="#303035", stroke="#9ad3be" if accent else "#85858f",
            color="#e8e8ed", dashed=planned, font_size=20, radius=8))
        for prefix, value, offset, size, bold, color in (
            ("title:", title, 6, 22, True, "#e8e8ed"),
            ("body:", body, 44, 18, False, "#c4c4ce")):
            lines = "\n".join(wrap(value, width=max(12, int((width - 40) / (size * .57)))))
            boxes.append(dict(id=prefix + id_, text=lines, x=x+8, y=y+offset, width=width-16,
                height=height-offset-6, kind="detail", fill="none", stroke="none",
                color=color, dashed=False, font_size=size, bold=bold))

    def edge(id_, source, target, points):
        edges.append(dict(id="edge:" + id_, source="node:"+source, target="node:"+target,
            points=points, color="#9ad3be", rule_id="", start_arrow="none", end_arrow="open", dashed=False))

    departments = len({row['department'] for row in rows})
    node("inventory", f"Реестр · {total} мест", f"Все подразделения: {departments}. Сохранённая проверка №{context['audit_id']}",
         240, 24, 480, 130, accent=True)
    lanes = [("ready", "По правилам готовы", "Проверить сценарии", "Проверить документы, интеграции и периферию"),
             ("upgrade_required", "Нужна подготовка", "Устранить замечания", "Выполнить подготовку по результатам проверки"),
             ("blocked", "Есть блокировки", "Снять блокировки", "Проверить замену ПО и ограничения рабочих задач")]
    for index, (status, label, action, detail) in enumerate(lanes):
        count = sum(row["count"] for row in rows if row["status"] == status)
        x, center = 24 + index * 312, 168 + index * 312
        node(status, f"{count} мест", label, x, 226, 288, 112, accent=status == "ready")
        edge("split:"+status, "inventory", status, [[480,154],[480,190],[center,190],[center,226]])
        node("action:"+status, action, detail, x, 394, 288, 150, planned=True)
        edge("action:"+status, status, "action:"+status, [[center,338],[center,394]])
        edge("join:"+status, "action:"+status, "verify", [[center,544],[center,594],[480,594],[480,650]])
    node("verify", "Контрольная проверка", "Повторно проверить правила и подтвердить рабочие сценарии каждого подразделения",
         240, 650, 480, 140, planned=True)
    targets = context.get("target_os_breakdown", [])
    if targets:
        target_label = " · ".join(f"{item['name'][:64]} ({item['count']} АРМ)" for item in targets[:3])
        if len(targets) > 3:
            target_label += f"; ещё {len(targets) - 3} в реестре ответа"
    else:
        target_label = context.get("target_os", "не указана")
    node("target", "Целевые ОС по сохранённой проверке", target_label, 120, 850, 720, 154, planned=True, accent=True)
    edge("target", "verify", "target", [[480,790],[480,850]])
    missing = sum(row["count"] for row in rows if row["status"] == "unassessed")
    note = f"Проверка №{context['audit_id']}. Сплошные блоки — результаты правил; пунктир — предстоящие действия. Переход ещё не выполнен."
    if missing:
        note += f" Без оценки: {missing} мест — не включены в три ветки, требуется проверка."
    boxes.append(dict(id="map-note", text="\n".join(wrap(note, 88)), x=24, y=1028, width=912, height=112,
        kind="detail", fill="none", stroke="none", color="#c4c4ce", dashed=False, font_size=18))
    return dict(id="migration-map", title="Карта миграции", width=960, height=1156, boxes=boxes, edges=edges)


def export_drawio(diagram: MigrationDiagram, context: dict | None = None,
                  decision_pages: list[dict] | None = None) -> str:
    root = Element("mxfile", host="Migration Desk")
    for scene in (decision_pages or []) + build_scene(diagram, context)["pages"]:
        export_page(root, scene)
    return tostring(root, encoding="unicode")


def export_page(root: Element, scene: dict) -> None:
    page = SubElement(root, "diagram", name=scene["title"], id=scene["id"])
    graph = SubElement(page, "mxGraphModel", page="1", background=scene.get("background", "#252528"),
                       pageWidth=str(scene["width"]), pageHeight=str(scene["height"]))
    cells = SubElement(graph, "root")
    SubElement(cells, "mxCell", id="0")
    SubElement(cells, "mxCell", id="1", parent="0")
    boxes_by_id = {box["id"]:box for box in scene["boxes"]}
    for box in scene["boxes"]:
        parent, x, y = "1", box["x"], box["y"]
        if box["id"].startswith(("title:", "body:")):
            parent = "node:" + box["id"].split(":",1)[1]
            x -= boxes_by_id[parent]["x"]
            y -= boxes_by_id[parent]["y"]
        style = (f"rounded=1;whiteSpace=wrap;html=0;fillColor={box['fill']};strokeColor={box['stroke']};"
                 f"fontColor={box['color']};fontSize={box['font_size']};align=left;verticalAlign=top;spacing=12;"
                 + ("fontStyle=1;" if box.get("bold") else "") + ("dashed=1;" if box["dashed"] else ""))
        if target := box.get("link_page"):
            link = SubElement(cells, "object", id=box["id"], label=box["text"], link=f"data:page/id,{target}")
            cell = SubElement(link, "mxCell", vertex="1", parent=parent, style=style)
        else:
            cell = SubElement(cells, "mxCell", id=box["id"], value=box["text"], vertex="1", parent=parent, style=style)
        SubElement(cell, "mxGeometry", x=str(x), y=str(y), width=str(box["width"]), height=str(box["height"]), attrib={"as": "geometry"})
    for index, edge in enumerate(scene["edges"]):
        style = f"endArrow=open;html=0;strokeColor={edge['color']};"
        if edge["id"].startswith("route-"):
            style += "exitX=0.5;exitY=1;entryX=0.5;entryY=0;"
        cell = SubElement(cells, "mxCell", id=f"edge:{index}", value=edge["rule_id"], edge="1", parent="1",
                          source=edge["source"], target=edge["target"], style=style)
        geometry = SubElement(cell, "mxGeometry", relative="1", attrib={"as": "geometry"})
        if edge["points"][1:-1]:
            points = SubElement(geometry, "Array", attrib={"as": "points"})
            for x, y in edge["points"][1:-1]:
                SubElement(points, "mxPoint", x=str(x), y=str(y))
