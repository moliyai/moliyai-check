"""Переводы интерфейса: русский текст → узбекский (латиница).

Кириллица получается из латиницы автоматически (ui.to_cyrillic). Если транслитерация даёт не то,
вместо строки укажите пару ("латиница", "кириллица"). Проверка полноты — apps/common/tests.py.
"""
from .ui_texts_rules import RULES
from .ui_texts_system import SYSTEM
from .ui_texts_team import TEAM

LAYOUT = {
    # Вход
    "Вход": "Kirish",
    "Вход в систему": "Tizimga kirish",
    "Проверка клиентов по КАТМ и МИБ": "Mijozlarni KATM va MIB bo'yicha tekshirish",
    "Ошибка входа": "Kirishda xatolik",
    "Неверный логин или пароль. Попробуйте ещё раз.": "Login yoki parol noto'g'ri. Qaytadan urinib ko'ring.",
    "Логин": "Login",
    "ваш логин": "loginingiz",
    "Пароль": "Parol",
    "Войти": "Kirish",
    # Шапка и навигация
    "Правила — Automated Onboarding": "Qoidalar — Automated Onboarding",
    "Журнал действий": "Harakatlar jurnali",
    "Стоп-факторы и настройки": "Stop-omillar va sozlamalar",
    "Портал": "Portal",
    "Стоп-факторы": "Stop-omillar",
    "Аудит": "Audit",
    "Организации": "Tashkilotlar",
    "Правила": "Qoidalar",
    "Отмена": "Bekor qilish",
    "Поле": "Maydon",
    "Тип": "Turi",
    "Описание": "Tavsif",
    # Журнал
    "Организация:": "Tashkilot:",
    "система": "tizim",
    "Записей нет": "Yozuvlar yo'q",
    "Страница": "Sahifa",
    "из": "/",
    "Назад": "Orqaga",
    "Вперёд": "Oldinga",
    # Список организаций
    "Организации-клиенты": "Mijoz tashkilotlar",
    "Банки, МФО и BNPL, подключённые к платформе. У каждой — свои филиалы, пользователи и стоп-факторы.":
        "Platformaga ulangan banklar, MMTlar va BNPL. Har birining o'z filiallari, foydalanuvchilari va stop-omillari bor.",
    "Подключить организацию": "Tashkilotni ulash",
    "договор": "shartnoma",
    "от": "sanasi",
    "филиал. ·": "filial ·",
    "польз. ·": "foyd. ·",
    "стоп-факторы v": "stop-omillar v",
    "включено": "yoqilgan",
    "стоп-факторы не опубликованы": "stop-omillar e'lon qilinmagan",
    "отключена": "o'chirilgan",
    "Организаций пока нет": "Hozircha tashkilotlar yo'q",
    # Страница организации
    "Филиалы, пользователи и API-ключи вашей организации, а также её стоп-факторы.":
        "Tashkilotingizning filiallari, foydalanuvchilari, API kalitlari va stop-omillari.",
    "Версии стоп-факторов": "Stop-omillar versiyalari",
    "Открыть черновик v": "Qoralamani ochish v",
    "Изменить стоп-факторы": "Stop-omillarni o'zgartirish",
    "· опубликовал": "· e'lon qildi",
    "· создал": "· yaratdi",
    "Отклонено:": "Rad etildi:",
    "Опубликовать копию версии {n}?": "{n}-versiyaning nusxasini e'lon qilasizmi?",
    "Вернуть": "Qaytarish",
    "Организация": "Tashkilot",
    "Филиалы и пользователи": "Filiallar va foydalanuvchilar",
    "Договор": "Shartnoma",
    "Режимы": "Usullar",
    "Каналы": "Kanallar",
    "Публикация с подтверждением": "Tasdiq bilan e'lon qilish",
    "да": "ha",
    "нет": "yo'q",
    "Договор, способы проверки и каналы меняет платформа (su).":
        "Shartnoma, tekshirish usullari va kanallarni platforma (su) o'zgartiradi.",
    "Первый администратор организации": "Tashkilotning birinchi administratori",
    "Он войдёт под этим логином, настроит стоп-факторы, добавит филиалы и модераторов. Передайте ему логин и пароль после подписания договора.":
        "U shu login bilan kiradi, stop-omillarni sozlaydi, filiallar va moderatorlarni qo'shadi. Shartnoma imzolangach, login va parolni unga bering.",
    # Версия
    "Опубликована": "E'lon qilingan",
    "Черновик": "Qoralama",
    "На подтверждении": "Tasdiqlashda",
    "В архиве": "Arxivda",
    "Только просмотр: менять можно черновик, а у вас должна быть роль риск-администратора.":
        "Faqat ko'rish: faqat qoralamani o'zgartirish mumkin va sizda risk-administrator roli bo'lishi kerak.",
    "· основана на": "· asosi:",
    "Черновик не влияет на проверки, пока не опубликован.": "Qoralama e'lon qilinmaguncha tekshiruvlarga ta'sir qilmaydi.",
    "Публикацию подтверждает другой риск-администратор.": "E'lon qilishni boshqa risk-administrator tasdiqlaydi.",
    "Ждёт подтверждения. Отправил": "Tasdiqni kutmoqda. Yubordi:",
    ". Перед решением посмотрите": ". Qaror qilishdan oldin ko'ring:",
    "сравнение": "taqqoslash",
    "и": "va",
    "симуляцию": "simulyatsiya",
    "Опубликованные версии не меняются: правки делаются в новом черновике.":
        "E'lon qilingan versiyalar o'zgarmaydi: tuzatishlar yangi qoralamada qilinadi.",
    "Есть ошибки": "Xatolar bor",
    "На подтверждение": "Tasdiqlashga",
    "Опубликовать": "E'lon qilish",
    "Подтвердить и опубликовать": "Tasdiqlash va e'lon qilish",
    "Причина": "Sabab",
    "Удалить черновик?": "Qoralamani o'chirasizmi?",
    "Удалить черновик": "Qoralamani o'chirish",
    "Перед публикацией нужно исправить:": "E'lon qilishdan oldin tuzatish kerak:",
    "Как это работает — коротко": "Qanday ishlaydi — qisqacha",
    "проверяют клиента по отчёту КАТМ и данным МИБ. Каждый даёт «пройдено», «отказ» или «ручная проверка».":
        "mijozni KATM hisoboti va MIB ma'lumotlari bo'yicha tekshiradi. Har biri «o'tdi», «rad etish» yoki «qo'lda tekshirish» natijasini beradi.",
    "фактор отказывает без исключений. По": "omil istisnosiz rad etadi.",
    "второстепенному": "Ikkinchi darajali",
    "отказ может смягчить исключение.": "omil bo'yicha rad etishni istisno yumshatishi mumkin.",
    "Исключения": "Istisnolar",
    "заменяют результат фактора, например для постоянных клиентов.":
        "omil natijasini almashtiradi, masalan doimiy mijozlar uchun.",
    "Итоговое решение": "Yakuniy qaror",
    "— первое подходящее по списку на вкладке «Итоговое решение».":
        "— «Yakuniy qaror» bo'limidagi ro'yxatdan birinchi mos keladigani.",
    "Все правки делаются в": "Barcha tuzatishlar",
    "черновике": "qoralamada",
    "и начинают работать только после кнопки «Опубликовать». Перед публикацией загляните во вкладку «Проверка на прошлых заявках».":
        "qilinadi va faqat «E'lon qilish» tugmasidan keyin ishlay boshlaydi. E'lon qilishdan oldin «O'tgan arizalarda sinash» bo'limiga qarang.",
    # Карточки на вкладках
    "Каждый стоп-фактор проверяет одну вещь о клиенте и даёт результат:":
        "Har bir stop-omil mijoz haqida bitta narsani tekshiradi va natija beradi:",
    "пройдено": "o'tdi",
    "отказ": "rad etish",
    "или": "yoki",
    "ручная проверка": "qo'lda tekshirish",
    ". Выключенный фактор не проверяется. Числа можно поменять прямо здесь — кнопка «Изменить числа».":
        ". O'chirilgan omil tekshirilmaydi. Raqamlarni shu yerning o'zida o'zgartirish mumkin — «Raqamlarni o'zgartirish» tugmasi.",
    "Исключения смягчают результат: например, старому клиенту с давно погашенной просрочкой отказ по S-6 заменяется на «исключение».":
        "Istisnolar natijani yumshatadi: masalan, muddati o'tgan qarzini ancha oldin to'lagan eski mijozga S-6 bo'yicha rad etish «istisno»ga almashtiriladi.",
    "Итоговое решение по клиенту выбирается сверху вниз: берётся первое подходящее. Последнее — «во всех остальных случаях».":
        "Mijoz bo'yicha yakuniy qaror yuqoridan pastga tanlanadi: birinchi mos keladigani olinadi. Oxirgisi — «qolgan barcha hollarda».",
    "Добавить стоп-фактор": "Stop-omil qo'shish",
    "Добавить исключение": "Istisno qo'shish",
    "Добавить решение": "Qaror qo'shish",
    "подробнее": "batafsil",
    "Изменить числа": "Raqamlarni o'zgartirish",
    "Сохранить числа": "Raqamlarni saqlash",
    "Выключить": "O'chirish",
    "Включить": "Yoqish",
    "Включено": "Yoqilgan",
    "Выключено": "O'chirilgan",
    "Открыть конструктор": "Konstruktorni ochish",
    "Настроить": "Sozlash",
    "Удалить «{name}»?": "«{name}» o'chirilsinmi?",
    "открыть": "ochish",
    "Пока пусто": "Hozircha bo'sh",
}

TEXTS = {**LAYOUT, **RULES, **TEAM, **SYSTEM}
