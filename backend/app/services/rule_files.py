import csv
import io
import json

from pydantic import ValidationError

from ..schemas.group_policy import CustomRuleCreate


FIELDS = tuple(CustomRuleCreate.model_fields)
REQUIRED_FIELDS = {"pattern", "software_name"}
EMPTY_TEXT_FIELDS = {"category", "alternative", "note"}


def _escape(value: object) -> object:
    if isinstance(value, str) and (value.startswith(("'", "\t", "\r", "\n")) or value.lstrip().startswith(("=", "+", "-", "@"))):
        return "'" + value
    return value


def write_rule_csv(rules: list[dict]) -> str:
    buffer = io.StringIO(newline="")
    writer = csv.DictWriter(buffer, FIELDS, delimiter=";")
    writer.writeheader()
    for rule in rules:
        writer.writerow({field: _escape(rule.get(field, "")) for field in FIELDS})
    return "\ufeff" + buffer.getvalue()


def _decode_csv(text: str) -> list[tuple[int, dict]]:
    header = text.partition("\n")[0]
    delimiter = ";" if ";" in header else ","
    reader = csv.DictReader(io.StringIO(text, newline=""), delimiter=delimiter, strict=True)
    names = reader.fieldnames or []
    if not REQUIRED_FIELDS.issubset(names) or set(names) - set(FIELDS) or len(names) != len(set(names)):
        raise ValueError("Проверьте заголовки CSV по шаблону. Обязательные колонки: pattern и software_name.")
    rows = []
    for row in reader:
        line = reader.line_num
        if None in row or any(value is None for value in row.values()):
            raise ValueError(f"Строка {line}: число полей не совпадает с заголовком")
        rows.append((line, {key: value[1:] if value.startswith("'") and _escape(value[1:]) == value else value
                            for key, value in row.items() if value != "" or key in EMPTY_TEXT_FIELDS}))
    return rows


def read_rule_file(raw: bytes, suffix: str) -> list[CustomRuleCreate]:
    try:
        text = raw.decode("utf-8-sig")
        if suffix == ".csv":
            rows = _decode_csv(text)
        else:
            data = json.loads(text)
            if not isinstance(data, list):
                raise ValueError("Ожидается JSON-массив правил")
            rows = [(i, {k: v for k, v in item.items() if k != "id"} if isinstance(item, dict) else item)
                    for i, item in enumerate(data, 1)]
    except UnicodeError:
        raise ValueError("Сохраните файл с кодировкой UTF-8") from None
    except (csv.Error, json.JSONDecodeError):
        raise ValueError("Файл повреждён или не соответствует выбранному формату") from None

    result = []
    for line, values in rows:
        try:
            result.append(CustomRuleCreate.model_validate(values))
        except ValidationError as exc:
            field = ".".join(str(part) for part in exc.errors()[0]["loc"])
            raise ValueError(f"Запись {line}: проверьте поле {field or 'правила'} по шаблону") from None
    return result
