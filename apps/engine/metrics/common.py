def n(ru, uz_lat, uz_cyr=None):
    from apps.common.ui import to_cyrillic

    return {"ru": ru, "uz_lat": uz_lat, "uz_cyr": uz_cyr or to_cyrillic(uz_lat)}


CONTRACT_FILTER = {
    "type": "string",
    "enum": ["all", "open", "retail", "non_retail", "open_non_retail", "own"],
    "title": "Какие договоры",
}
KIND = {"type": "string", "enum": ["principal", "interest"], "title": "Основной долг или проценты"}
PERIOD = {"type": "integer", "minimum": 1, "title": "Период, дней"}
