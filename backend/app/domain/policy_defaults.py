"""Legacy defaults shared by policy management and audit import."""

DEFAULT_RULES = [
    {
        "id": "rule-torrent",
        "pattern": "torrent",
        "software_name": "BitTorrent / uTorrent",
        "category": "Системные утилиты",
        "status": "blocker",
        "alternative": "Удалить P2P-клиент",
        "note": "Пример политики ИБ, требует согласования в организации",
        "weight": 100,
        "severity": "blocker",
    },
    {
        "id": "rule-anydesk",
        "pattern": "anydesk",
        "software_name": "AnyDesk",
        "category": "Удалённый доступ",
        "status": "blocker",
        "alternative": "Согласованный удалённый доступ",
        "note": "Пример политики ИБ, требует согласования в организации",
        "weight": 100,
        "severity": "blocker",
    },
]
