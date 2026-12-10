"""Offline dialogue and explicit, scoped hardware edit commands."""
import re

from ..schemas.assistant import DiagramNode, InventoryChange, InventorySelector, InventoryUpdates, MigrationAnswer, MigrationDiagram, PlanProposal, ProposedCondition, ProposedPlanStep, Question

EDIT = re.compile(
    r'(?:установи|измени)\s+(ОЗУ|диск|ядра)\s+(?:на\s+)?([0-9]{1,7})(?:\s+ГБ)?\s+'
    r'(?:для|в)\s+(подразделени[яеи]|места)\s+[«"]([^»"\r\n]{1,255})[»"]\.?', re.IGNORECASE,
)


def offline_answer(message: str, context: dict) -> MigrationAnswer:
    has_audit = bool(context.get("audit_id"))
    targets = context.get("target_os_breakdown", [])
    target_label = context.get("target_os") or "Уточните целевую ОС и офисное ПО"
    if len(targets) == 1:
        target_label = targets[0]["name"]
    elif len(targets) > 1:
        target_label = "В проверке несколько целевых ОС. Сверьте целевую среду каждого подразделения."
    diagram = MigrationDiagram(title="План проверки", layout="migration_path", nodes=[
        DiagramNode(id="current", stage="current", label="Сохранённый реестр рабочих мест" if has_audit else "Подключите реестр для расчёта", state="known" if has_audit else "unknown"),
        DiagramNode(id="checks", stage="checks", label="Подтвердите версии приложений, рабочие сценарии и периферию", state="proposed"),
        DiagramNode(id="preparation", stage="preparation", label="Устраните замечания и проверьте выбранные замены", state="proposed"),
        DiagramNode(id="target", stage="target", label=target_label[:160], state="proposed"),
    ])
    command = message.strip()
    step = re.fullmatch(r'Добавь шаг [«"]([^"»\r\n]{1,120})[»"](?:\. Ответственный: ([^\r\n]{1,100})\. Критерий: ([^\r\n]{1,280}))?', command, re.IGNORECASE)
    condition = re.fullmatch(r'Уточни (ПО|сценарии|периферию|интеграции|целевую среду): ([^\r\n]{1,400})', command, re.IGNORECASE)
    if has_audit and step:
        title, owner, criteria = step.groups()
        return MigrationAnswer(message="Подготовил шаг плана. Проверьте его перед сохранением.", diagram=diagram,
            plan_proposal=PlanProposal(step=ProposedPlanStep(title=title, owner=owner or "", criteria=criteria or "")))
    if has_audit and condition:
        fields = {"по":"software", "сценарии":"workflows", "периферию":"peripherals",
                  "интеграции":"integrations", "целевую среду":"target"}
        field, detail = condition.groups()
        return MigrationAnswer(message="Подготовил условие со статусом «Нужно проверить».", diagram=diagram,
            plan_proposal=PlanProposal(condition=ProposedCondition(field=fields[field.casefold()], detail=detail)))
    match = EDIT.fullmatch(command)
    if match and has_audit:
        field, value, scope, name = match.groups()
        columns = {"озу": "ram_gb", "диск": "disk_gb", "ядра": "cpu_cores"}
        if int(value) <= 1048576 and name.strip():
            selector = InventorySelector(workstation_ids=[name]) if scope.casefold() == "места" else InventorySelector(department=name)
            return MigrationAnswer(message="Подготовил правку оборудования. Сверьте изменяемые строки перед пересчётом.", diagram=diagram,
                changes=[InventoryChange(reason="Уточнение конфигурации оборудования", selector=selector,
                    updates=InventoryUpdates(**{columns[field.casefold()]: int(value)}))])
    if message.startswith(("Ответы на уточнения:", "Какие программы и версии", "Какое оборудование и интеграции")):
        return MigrationAnswer(message="Ответы сохранены в диалоге. Используйте их как список проверок перед переходом.", diagram=diagram,
            actions=["Сверить указанные версии и рабочие сценарии с целевой ОС", "Проверить периферию и интеграции на тестовом рабочем месте"])
    if match or re.search(r"(?:измен|установи)", message, re.IGNORECASE):
        guidance = 'Для правки используйте команду целиком, например «Установи ОЗУ 16 ГБ для подразделения "Бухгалтерия"». Можно указать диск или ядра, а вместо подразделения — номер места.'
        return MigrationAnswer(message=guidance if has_audit else "Для правки сначала загрузите реестр.", diagram=diagram)
    conditions = context.get("confirmed_conditions")
    if conditions:
        checks = {
            "software": "Какие программы и версии критичны для работы?",
            "workflows": "Какие документы и рабочие операции нужно проверить?",
            "peripherals": "Какую периферию нужно проверить?",
            "integrations": "Какие интеграции нужно проверить?",
            "target": "Какую версию ОС и офиса нужно проверить?",
        }
        questions = [Question(id=key, text=question, condition=key) for key, question in checks.items()
                     if conditions[key]["status"] != "confirmed" and not conditions[key]["detail"]][:3]
        return MigrationAnswer(
            message="План учитывает сохранённые условия перехода. Проверьте оставшиеся пункты в разделе «План»." if questions
            else "Все условия заполнены. Проверьте пункты со статусом «Нужно проверить» перед переходом.",
            diagram=diagram, questions=questions,
        )
    return MigrationAnswer(message="Построил план проверки на основе сохранённого реестра." if has_audit else "Подготовил порядок проверки. Загрузите реестр, чтобы увидеть цифры и ветки перехода.", diagram=diagram,
        questions=[Question(id="software", text="Какие программы и версии критичны для работы?", condition="software"),
                   Question(id="peripherals", text="Какую периферию нужно проверить?", condition="peripherals")])
