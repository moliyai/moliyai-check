"""Формы админки правил. JSON-поля (условия, исходы) приходят из редактора на странице и разбираются здесь."""
import json
import re

from django import forms

from apps.common.choices import Channel, CheckMode, ClientType
from apps.orgs.models import Organization
from apps.common.ui import tr, tr_lazy

INPUT = ("w-full h-10 rounded-md border border-zinc-200 bg-white px-3 py-2 text-sm placeholder:text-zinc-400 "
         "focus:outline-none focus:ring-2 focus:ring-zinc-950 focus:ring-offset-1 transition-all")
TEXTAREA = ("block w-full rounded-md border border-zinc-200 bg-white px-3 py-2 text-xs font-mono "
            "focus:outline-none focus:ring-2 focus:ring-zinc-950 focus:ring-offset-1 transition-all")
CHECK = "w-4 h-4 accent-zinc-900"


def styled(form):
    for field in form.fields.values():
        widget = field.widget
        if isinstance(widget, (forms.CheckboxInput, forms.CheckboxSelectMultiple)):
            widget.attrs.setdefault("class", CHECK)
        elif isinstance(widget, forms.Textarea):
            widget.attrs.setdefault("class", TEXTAREA)
            widget.attrs.setdefault("rows", 4)
        else:
            widget.attrs.setdefault("class", INPUT)
    return form


def parse_json(text, default):
    if text in (None, ""):
        return default
    try:
        return json.loads(text)
    except ValueError as e:
        raise forms.ValidationError(tr("Неверный JSON: {e}", e=e))


class JsonField(forms.CharField):
    def __init__(self, *args, default=None, **kwargs):
        self.default = default
        kwargs.setdefault("required", False)
        kwargs.setdefault("widget", forms.HiddenInput)
        super().__init__(*args, **kwargs)

    def prepare_value(self, value):
        return value if isinstance(value, str) else json.dumps(value if value is not None else self.default,
                                                                ensure_ascii=False)

    def to_python(self, value):
        return parse_json(value, self.default)


class I18nMixin:
    """Поля «<имя>_ru / _uz_lat / _uz_cyr» ↔ JSON {"ru": ..., ...}"""

    i18n_fields = ()

    def add_i18n(self, name, label, required=True, initial=None):
        initial = initial or {}
        for lang, suffix in (("ru", "RU"), ("uz_lat", "UZ"), ("uz_cyr", "ЎЗ")):
            self.fields[f"{name}_{lang}"] = forms.CharField(
                label=f"{label} ({suffix})", required=required and lang == "ru", initial=initial.get(lang, ""),
                max_length=500,
            )

    def i18n_value(self, name):
        return {lang: self.cleaned_data.get(f"{name}_{lang}", "") for lang in ("ru", "uz_lat", "uz_cyr")}


class OrganizationForm(forms.ModelForm):
    check_modes = forms.MultipleChoiceField(label=tr_lazy("Способы проверки"), choices=CheckMode.choices,
                                            widget=forms.CheckboxSelectMultiple)
    channels = forms.MultipleChoiceField(label=tr_lazy("Каналы"), choices=Channel.choices, widget=forms.CheckboxSelectMultiple,
                                         help_text=tr_lazy("Портал — проверки сотрудниками, API — из системы заявок"))

    class Meta:
        model = Organization
        fields = ["name", "code", "type", "contract_number", "contract_date", "require_review", "is_active"]
        widgets = {"contract_date": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d")}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if self.instance.pk:
            self.fields["code"].disabled = True
            self.initial.setdefault("check_modes", self.instance.check_modes)
            self.initial.setdefault("channels", self.instance.channels)
        else:
            self.initial.setdefault("check_modes", list(CheckMode.values))
            self.initial.setdefault("channels", list(Channel.values))
        styled(self)

    def save(self, commit=True):
        organization = super().save(commit=False)
        organization.check_modes = [m for m in CheckMode.values if m in self.cleaned_data["check_modes"]]
        organization.channels = [c for c in Channel.values if c in self.cleaned_data["channels"]]
        if commit:
            organization.save()
        return organization


class NewOrganizationForm(OrganizationForm):
    """Организация + её первый администратор"""

    start = forms.ChoiceField(label=tr_lazy("Стоп-факторы на старте"), choices=[
        ("template:msfs", tr_lazy("Готовый набор (правила tuyona-msfs) — администратор потом поменяет под себя")),
        ("empty", tr_lazy("Пустой набор — администратор настроит с нуля")),
    ])
    admin_username = forms.CharField(label=tr_lazy("Логин администратора"), max_length=150)
    admin_password = forms.CharField(label=tr_lazy("Пароль администратора"), widget=forms.PasswordInput(render_value=True),
                                     min_length=8)
    admin_first_name = forms.CharField(label=tr_lazy("Имя"), max_length=150, required=False)
    admin_last_name = forms.CharField(label=tr_lazy("Фамилия"), max_length=150, required=False)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for organization in Organization.objects.all():
            self.fields["start"].choices.append((f"copy:{organization.pk}", tr("Копия стоп-факторов «{organization}»", organization=organization)))
        styled(self)

    def clean_admin_username(self):
        from django.contrib.auth import get_user_model

        username = self.cleaned_data["admin_username"].strip()
        if get_user_model().objects.filter(username__iexact=username).exists():
            raise forms.ValidationError(tr("Такой логин уже есть"))
        return username

    def admin_data(self):
        data = self.cleaned_data
        return {"username": data["admin_username"], "password": data["admin_password"],
                "first_name": data["admin_first_name"], "last_name": data["admin_last_name"],
                "role": "admin", "branch": None}


RESULT_CHOICES = [("pass", tr_lazy("Пройдено")), ("reject", tr_lazy("Отказ")), ("manual", tr_lazy("Ручная проверка"))]


class RuleForm(I18nMixin, forms.Form):
    code = forms.CharField(label=tr_lazy("Код"), max_length=32)
    level = forms.TypedChoiceField(label=tr_lazy("Уровень"), choices=[("", "—"), ("1", "1"), ("2", "2")], required=False,
                                   coerce=int, empty_value=None)
    tags = forms.CharField(label=tr_lazy("Теги (через запятую)"), required=False,
                           help_text=tr_lazy("hard — отказ этого правила даёт вердикт «Отказ» в шаблоне msfs"))
    eval_order = forms.IntegerField(label=tr_lazy("Порядок"), initial=100)
    is_enabled = forms.BooleanField(label=tr_lazy("Включено"), required=False, initial=True)
    short_circuit = forms.BooleanField(label=tr_lazy("Досрочный отказ после МИБ"), required=False)
    default_result = forms.ChoiceField(label=tr_lazy("Если ни один исход не подошёл"), choices=RESULT_CHOICES)
    on_missing = forms.ChoiceField(label=tr_lazy("Если нет данных"), choices=[*RESULT_CHOICES, ("skip", tr_lazy("Пропустить"))],
                                   initial="manual")
    client_types = forms.MultipleChoiceField(label=tr_lazy("Тип клиента"), choices=ClientType.choices, required=False,
                                             widget=forms.CheckboxSelectMultiple, help_text=tr_lazy("Пусто — все"))
    check_modes = forms.MultipleChoiceField(label=tr_lazy("Режимы"), choices=CheckMode.choices, required=False,
                                            widget=forms.CheckboxSelectMultiple, help_text=tr_lazy("Пусто — все"))
    channels = forms.MultipleChoiceField(label=tr_lazy("Каналы"), choices=Channel.choices, required=False,
                                         widget=forms.CheckboxSelectMultiple, help_text=tr_lazy("Пусто — все"))
    # Из редактора на странице
    metric = forms.CharField(required=False, widget=forms.HiddenInput)
    metric_params = JsonField(default={})
    threshold_default = JsonField(default=None)
    threshold_cases = JsonField(default=[])
    outcomes = JsonField(default=[])
    guards = JsonField(default=[])
    display = forms.CharField(label=tr_lazy("Отображение (JSON)"), required=False, widget=forms.Textarea(attrs={"rows": 5}),
                              help_text=tr_lazy('format, threshold, true/false, zero, label, extra — см. docs/ARCHITECTURE.md'))

    def __init__(self, *args, rule=None, **kwargs):
        super().__init__(*args, **kwargs)
        rule_title = rule.title if rule else None
        self.add_i18n("title", tr("Название"), initial=rule_title)
        if rule and not self.is_bound:
            scope = rule.applies_to or {}
            self.initial.update(
                code=rule.code, level=rule.level, tags=", ".join(rule.tags or []), eval_order=rule.eval_order,
                is_enabled=rule.is_enabled, short_circuit=rule.short_circuit, default_result=rule.default_result,
                on_missing=rule.on_missing, client_types=scope.get("client_types", []),
                check_modes=scope.get("check_modes", []), channels=scope.get("channels", []),
                metric=rule.metric_id or "", metric_params=rule.metric_params, threshold_default=rule.threshold_default,
                threshold_cases=rule.threshold_cases, outcomes=rule.outcomes, guards=rule.guards,
                display=json.dumps(rule.display or {}, ensure_ascii=False, indent=2),
            )
        styled(self)
        for name in ("default_result", "on_missing"):
            self.fields[name].widget.attrs["class"] = "text-sm py-1.5 px-2 rounded-lg border border-zinc-200 bg-white"
        self.fields["title_ru"].label = tr("Название (как увидит оператор)") + " (RU)"
        self.fields["code"].label = tr("Короткий код")
        self.fields["code"].help_text = tr("Например S-13")

    def clean_display(self):
        value = parse_json(self.cleaned_data["display"], {})
        if not isinstance(value, dict):
            raise forms.ValidationError(tr("Ожидается объект"))
        return value

    def clean_tags(self):
        return [t.strip() for t in self.cleaned_data["tags"].split(",") if t.strip()]

    def clean_code(self):
        code = self.cleaned_data["code"].strip()
        if not re.fullmatch(r"[A-Za-z0-9_.\-]+", code):
            raise forms.ValidationError(tr("Латинские буквы, цифры, точка, дефис и подчёркивание"))
        return code

    def apply(self, rule):
        data = self.cleaned_data
        rule.code = data["code"]
        rule.title = self.i18n_value("title")
        rule.level = data["level"]
        rule.tags = data["tags"]
        rule.eval_order = data["eval_order"]
        rule.is_enabled = data["is_enabled"]
        rule.short_circuit = data["short_circuit"]
        rule.default_result = data["default_result"]
        rule.on_missing = data["on_missing"]
        rule.applies_to = {key: data[key] for key in ("client_types", "check_modes", "channels") if data[key]}
        rule.metric_id = data["metric"] or None
        rule.metric_params = data["metric_params"] or {}
        rule.threshold_default = data["threshold_default"]
        rule.threshold_cases = data["threshold_cases"] or []
        rule.outcomes = data["outcomes"] or []
        rule.guards = data["guards"] or []
        rule.display = data["display"]
        return rule


class ExceptionForm(I18nMixin, forms.Form):
    code = forms.CharField(label=tr_lazy("Код"), max_length=32)
    phase = forms.ChoiceField(label=tr_lazy("Этап"), choices=[
        ("rule", tr_lazy("Сразу у правила")), ("post", tr_lazy("После всех правил")), ("final", tr_lazy("После проверок данных"))])
    priority = forms.IntegerField(label=tr_lazy("Приоритет"), initial=10, help_text=tr_lazy("Меньше — раньше"))
    is_enabled = forms.BooleanField(label=tr_lazy("Включено"), required=False, initial=True)
    rule_codes = forms.CharField(label=tr_lazy("Правила (коды через запятую)"), required=False)
    levels = forms.MultipleChoiceField(label=tr_lazy("Или уровни"), choices=[("1", "1"), ("2", "2")], required=False,
                                       widget=forms.CheckboxSelectMultiple)
    exception_codes = forms.CharField(label=tr_lazy("Только факторы с исключением"), required=False)
    from_results = forms.MultipleChoiceField(label=tr_lazy("Из результатов"), choices=[
        ("reject", tr_lazy("Отказ")), ("manual", tr_lazy("Ручная проверка")), ("exception", tr_lazy("Исключение")), ("pass", tr_lazy("Пройдено"))],
        widget=forms.CheckboxSelectMultiple, initial=["reject"])
    to_result = forms.ChoiceField(label=tr_lazy("Итог"), choices=[
        ("exception", tr_lazy("Исключение")), ("pass", tr_lazy("Пройдено")), ("manual", tr_lazy("Ручная проверка")), ("reject", tr_lazy("Отказ"))])
    condition = JsonField(default={})

    def __init__(self, *args, exception=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.add_i18n("title", tr("Название"), initial=exception.title if exception else None)
        self.add_i18n("annotation", tr("Пояснение в результате"), required=False,
                      initial=exception.annotation if exception else None)
        if exception and not self.is_bound:
            target = exception.target or {}
            self.initial.update(
                code=exception.code, phase=exception.phase, priority=exception.priority,
                is_enabled=exception.is_enabled, rule_codes=", ".join(target.get("rule_codes", [])),
                levels=[str(level) for level in target.get("levels", [])],
                exception_codes=", ".join(target.get("exception_codes", [])),
                from_results=exception.from_results, to_result=exception.to_result, condition=exception.condition,
            )
        styled(self)

    @staticmethod
    def codes(text):
        return [c.strip() for c in (text or "").split(",") if c.strip()]

    def apply(self, exception):
        data = self.cleaned_data
        target = {}
        if codes := self.codes(data["rule_codes"]):
            target["rule_codes"] = codes
        if data["levels"]:
            target["levels"] = [int(level) for level in data["levels"]]
        if codes := self.codes(data["exception_codes"]):
            target["exception_codes"] = codes
        exception.code = data["code"].strip()
        exception.title = self.i18n_value("title")
        exception.annotation = {k: v for k, v in self.i18n_value("annotation").items() if v} or {}
        exception.phase = data["phase"]
        exception.priority = data["priority"]
        exception.is_enabled = data["is_enabled"]
        exception.target = target
        exception.from_results = data["from_results"]
        exception.to_result = data["to_result"]
        exception.condition = data["condition"] or {}
        return exception


class VerdictForm(I18nMixin, forms.Form):
    priority = forms.IntegerField(label=tr_lazy("Приоритет"), help_text=tr_lazy("Выбирается первый подходящий по возрастанию"))
    code = forms.CharField(label=tr_lazy("Код"), max_length=64)
    api_code = forms.CharField(label=tr_lazy("Код в API"), max_length=64)
    badge = forms.ChoiceField(label=tr_lazy("Цвет"), choices=[
        ("rose", tr_lazy("Красный")), ("amber", tr_lazy("Жёлтый")), ("blue", tr_lazy("Синий")), ("emerald", tr_lazy("Зелёный")), ("zinc", tr_lazy("Серый"))])
    is_enabled = forms.BooleanField(label=tr_lazy("Включено"), required=False, initial=True)
    condition = JsonField(default={})

    def __init__(self, *args, verdict=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.add_i18n("title", tr("Название"), initial=verdict.title if verdict else None)
        if verdict and not self.is_bound:
            self.initial.update(priority=verdict.priority, code=verdict.code, api_code=verdict.api_code,
                                badge=verdict.badge, is_enabled=verdict.is_enabled, condition=verdict.condition)
        styled(self)

    def apply(self, verdict):
        data = self.cleaned_data
        verdict.priority, verdict.code, verdict.api_code = data["priority"], data["code"].strip(), data["api_code"].strip()
        verdict.badge, verdict.is_enabled = data["badge"], data["is_enabled"]
        verdict.title = self.i18n_value("title")
        verdict.condition = data["condition"] or {}
        return verdict
