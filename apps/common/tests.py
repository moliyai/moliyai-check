import ast
import re

from django.conf import settings
from django.test import SimpleTestCase, TestCase

from apps.accounts.models import Role
from apps.rules import ruleset_templates
from apps.rules.models import Rule

from .icons import ICONS
from .status import STATUS_MAP, verdict_tone
from .testing import make_branch, make_org, make_user
from .ui import set_lang, to_cyrillic, tr
from .ui_texts import TEXTS

CYR = re.compile(r"[А-Яа-яЁё]")


def used_keys():
    """Все русские тексты интерфейса, которые проходят через перевод"""
    root = settings.BASE_DIR
    keys = set()
    for path in (root / "templates").rglob("*.html"):
        source = path.read_text()
        keys |= {a if a else b for a, b in re.findall(r"""\{%\s*tr\s+(?:"([^"]*)"|'([^']*)')""", source)}
        keys |= set(re.findall(r'\b(?:title|hint|caption)="([^"{}]+)"', source))
    for path in (root / "apps").rglob("*.py"):
        if "migrations" in path.parts or path.name.startswith("test"):
            continue
        for node in ast.walk(ast.parse(path.read_text())):
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in ("tr", "tr_lazy") \
                    and node.args and isinstance(node.args[0], ast.Constant):
                keys.add(node.args[0].value)
            if isinstance(node, ast.Assign) and any(getattr(t, "id", "") == "OP_PHRASES" for t in node.targets):
                keys |= {v.value for v in node.value.values}
    keys |= set(re.findall(r"T\('([^']+)'\)", (root / "static/js/rule-editor.js").read_text()))
    return {key for key in keys if CYR.search(key)}


class TranslationTableTests(SimpleTestCase):
    def test_every_text_has_uzbek(self):
        missing = sorted(used_keys() - set(TEXTS))
        self.assertEqual(missing, [], "Нет перевода в apps/common/ui_texts*.py")

    def test_translations_are_uzbek_latin(self):
        for ru, value in TEXTS.items():
            lat = value if isinstance(value, str) else value[0]
            if ru not in ("ЎЗ",):
                self.assertNotRegex(lat, CYR, ru)
            self.assertEqual(set(re.findall(r"\{\w*\}", ru)), set(re.findall(r"\{\w*\}", lat)), ru)

    def test_to_cyrillic(self):
        self.assertEqual(to_cyrillic("Qo'lda tekshirish"), "Қўлда текшириш")
        self.assertEqual(to_cyrillic("Ma'lumot yo'q"), "Маълумот йўқ")
        self.assertEqual(to_cyrillic("Eslatma: yetarli emas"), "Эслатма: етарли эмас")
        self.assertEqual(to_cyrillic("Simulyatsiya"), "Симуляция")
        self.assertEqual(to_cyrillic("G'aznachilik va shartnoma"), "Ғазначилик ва шартнома")
        # Подстановки, коды факторов и латинские аббревиатуры не трогаются
        self.assertEqual(to_cyrillic("{code} omili S-13, KATM PDF va API"), "{code} омили S-13, КАТМ PDF ва API")
        self.assertEqual(to_cyrillic("katm_upload usuli: POST dan keyin, results.* va X-API-Key"),
                         "katm_upload усули: POST дан кейин, results.* ва X-API-Key")

    def test_tr_by_language(self):
        set_lang("uz_lat")
        try:
            self.assertEqual(tr("Сохранить"), "Saqlash")
            self.assertEqual(tr("{code}: числа сохранены", code="S-2"), "S-2: raqamlar saqlandi")
        finally:
            set_lang("ru")
        set_lang("uz_cyr")
        try:
            self.assertEqual(tr("Сохранить"), "Сақлаш")
        finally:
            set_lang("ru")
        self.assertEqual(tr("Сохранить"), "Сохранить")


class PagesInUzbekTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        from apps.rules.versioning import create_draft

        cls.org = make_org("uz-bank")
        cls.admin = make_user("uz_admin", Role.ADMIN, cls.org)
        published = ruleset_templates.install(cls.org)
        cls.draft = create_draft(cls.org, cls.admin, base=published)

    def page(self, url, lang):
        self.client.force_login(self.admin)
        return self.client.get(f"{url}?lang={lang}").content.decode()

    def test_rules_page_latin(self):
        html = self.page(f"/rules/versions/{self.draft.pk}/", "uz_lat")
        self.assertIn("Stop-omillar", html)
        self.assertIn("Raqamlarni o&#x27;zgartirish", html)
        # Фраза правила S-6 по-узбекски: число перед словом сравнения
        self.assertIn("120 kun dan ko&#x27;p", html)
        self.assertNotIn("Изменить числа", html)

    def test_rules_page_cyrillic(self):
        html = self.page(f"/rules/versions/{self.draft.pk}/", "uz_cyr")
        self.assertIn("Стоп-омиллар", html)
        self.assertIn("Рақамларни ўзгартириш", html)
        self.assertIn("120 кун дан кўп", html)

    def test_rule_editor_and_team(self):
        rule = Rule.objects.get(version=self.draft, code="S-6")
        html = self.page(f"/rules/versions/{self.draft.pk}/rules/{rule.pk}/", "uz_lat")
        self.assertIn("Nimani tekshiramiz", html)
        self.assertIn("Kredit tarixi (KATM)", html)  # переводы для конструктора условий
        html = self.page("/team/", "uz_lat")
        self.assertIn("Foydalanuvchi qo&#x27;shish", html)


class LoginPageLanguageTests(TestCase):
    def test_switcher_and_languages(self):
        page = self.client.get("/login/?lang=ru&next=/rules/").content.decode()
        self.assertIn("Вход в систему", page)
        for lang in ("ru", "uz_lat", "uz_cyr"):
            self.assertIn(f'data-value="{lang}"', page)
        self.assertIn('name="next" value="/rules/"', page)
        page = self.client.get("/login/?lang=uz_cyr").content.decode()
        self.assertIn("Тизимга кириш", page)
        # Выбор запоминается в сессии
        page = self.client.get("/login/").content.decode()
        self.assertIn("Тизимга кириш", page)

    def test_error_in_chosen_language(self):
        self.client.get("/login/?lang=uz_lat")
        response = self.client.post("/login/", {"username": "nobody", "password": "x"})
        self.assertContains(response, "Login yoki parol noto&#x27;g&#x27;ri", status_code=401)


class DesignSystemTests(SimpleTestCase):
    """Вид страниц задают токены static/css/theme.css и компоненты static/css/ui.css"""

    @staticmethod
    def sources():
        root = settings.BASE_DIR
        files = [*(root / "templates").rglob("*.html"), *(root / "static/js").glob("*.js"), root / "static/css/ui.css"]
        return {f.relative_to(root): f.read_text() for f in files if not f.name.endswith(".min.js")}

    def test_no_hardcoded_look(self):
        emoji = re.compile("[\u2600-\u27bf\u2b00-\u2bff\ufe0f\U0001f000-\U0001faff]")
        color = re.compile(r"(?<![&\w])#[0-9a-fA-F]{3,8}\b|\brgba?\(|\b(?:bg|text|border)-(?:white|zinc|rose|emerald|amber|sky|blue)\b")
        external = re.compile(r"(?:src|href)=\"(?:https?:)?//|url\([\"']?(?:https?:)?//|@import")
        for path, source in self.sources().items():
            for pattern in (emoji, color, external):
                self.assertNotRegex(source, pattern, path)

    def test_icons_exist(self):
        names = set()
        for source in self.sources().values():
            names |= set(re.findall(r'\{% icon "([\w-]+)"', source)) | set(re.findall(r'icon_name="([\w-]+)"', source))
        self.assertEqual(names - set(ICONS), set())

    def test_status_tones(self):
        self.assertEqual(set(STATUS_MAP.values()), {"ok", "err", "warn", "info", "pur", "none"})
        # Передача андеррайтеру — не отказ, хотя в старых версиях шаблона msfs у неё красный цвет
        self.assertEqual(verdict_tone("underwriter", "rose"), "warn")
        self.assertEqual(verdict_tone("my_code", "rose"), "err")


class HeaderTests(TestCase):
    def test_sections_by_role(self):
        org = make_org("bank")
        branch = make_branch(org, "Чиланзар")
        users = {
            make_user("su", Role.SU): ["rules", "audit"],
            make_user("admin", Role.ADMIN, org): ["team", "rules", "audit"],
            make_user("moderator", Role.MODERATOR, branch=branch): [],
            make_user("auditor", Role.AUDITOR, org): ["audit"],
        }
        for user, sections in users.items():
            self.client.force_login(user)
            response = self.client.get("/profile/")
            self.assertEqual([item["code"] for item in response.context["nav_items"]], sections, user)
            self.assertContains(response, 'aria-current="page"')
        self.client.force_login(next(iter(users)))
        self.assertEqual(self.client.get("/team/bank/").context["nav_active"], "rules")
        self.assertEqual(self.client.get("/rules/audit/").context["nav_active"], "audit")
