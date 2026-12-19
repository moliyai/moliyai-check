"""Ошибки проверки: код → (сообщение на 3 языках, можно ли повторить)."""


class CheckError(Exception):
    def __init__(self, code):
        super().__init__(code)
        self.code = code


def _msg(ru, uz_lat, uz_cyr):
    return {"ru": ru, "uz_lat": uz_lat, "uz_cyr": uz_cyr}


ERRORS = {
    "not_configured": (_msg(
        "Для организации не опубликованы правила",
        "Tashkilot uchun qoidalar e'lon qilinmagan",
        "Ташкилот учун қоидалар эълон қилинмаган",
    ), False),
    "mib_disabled": (_msg(
        "У организации выключены все проверки МИБ",
        "Tashkilotda barcha MIB tekshiruvlari o'chirilgan",
        "Ташкилотда барча МИБ текширувлари ўчирилган",
    ), False),
    "mib_unavailable": (_msg(
        "МИБ не ответил, а организация требует его данных",
        "MIB javob bermadi, tashkilot esa uning ma'lumotlarini talab qiladi",
        "МИБ жавоб бермади, ташкилот эса унинг маълумотларини талаб қилади",
    ), True),
    "katm_not_configured": (_msg(
        "Сервис КАТМ не настроен",
        "KATM xizmati sozlanmagan",
        "КАТМ хизмати созланмаган",
    ), False),
    "katm_unavailable": (_msg(
        "КАТМ не ответил вовремя или вернул не PDF",
        "KATM o'z vaqtida javob bermadi yoki PDF qaytarmadi",
        "КАТМ ўз вақтида жавоб бермади ёки PDF қайтармади",
    ), True),
    "katm_frozen": (_msg(
        "У клиента включена услуга Freeze, кредитная история закрыта",
        "Mijozda Freeze xizmati yoqilgan, kredit tarixi yopiq",
        "Мижозда Freeze хизмати ёқилган, кредит тарихи ёпиқ",
    ), True),
    "katm_rejected": (_msg(
        "Загрузчик КАТМ отклонил запрос, проверьте данные клиента",
        "KATM yuklovchisi so'rovni rad etdi, mijoz ma'lumotlarini tekshiring",
        "КАТМ юкловчиси сўровни рад этди, мижоз маълумотларини текширинг",
    ), False),
    "katm_parse_failed": (_msg(
        "Не удалось разобрать отчёт КАТМ",
        "KATM hisobotini o'qib bo'lmadi",
        "КАТМ ҳисоботини ўқиб бўлмади",
    ), True),
    "katm_report_expired": (_msg(
        "Отчёт КАТМ устарел",
        "KATM hisoboti eskirgan",
        "КАТМ ҳисоботи эскирган",
    ), True),
    "pinfl_mismatch": (_msg(
        "ПИНФЛ в отчёте КАТМ не совпал с указанным",
        "KATM hisobotidagi JShShIR ko'rsatilganiga mos emas",
        "КАТМ ҳисоботидаги ЖШШИР кўрсатилганига мос эмас",
    ), False),
    "no_pinfl_in_report": (_msg(
        "В отчёте КАТМ не найден ПИНФЛ",
        "KATM hisobotida JShShIR topilmadi",
        "КАТМ ҳисоботида ЖШШИР топилмади",
    ), False),
    "internal": (_msg(
        "Внутренняя ошибка, повторите проверку",
        "Ichki xatolik, tekshiruvni qaytaring",
        "Ички хатолик, текширувни қайтаринг",
    ), True),
}
