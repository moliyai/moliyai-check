"""Админка стоп-факторов: организации, версии, правила, исключения, итоговые решения, источники,
общие значения, списки и журнал аудита.

su видит все организации, admin — только свою. Доступ к каждой версии проверяется по её организации.
"""
from functools import wraps

from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db import IntegrityError, transaction
from django.forms.models import model_to_dict
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_POST

from apps.accounts.models import Branch, can_edit_rules, can_view_audit, can_view_rules, is_org_admin, is_su, org_of, organizations_for
from apps.audit.models import AuditLog, record
from apps.common.choices import MIB_SOURCES, Channel, CheckMode, Source
from apps.common.i18n import localized
from apps.orgs.models import Organization

from . import diff as version_diff
from . import humanize
from . import ruleset_templates, simulation, versioning
from .forms import ExceptionForm, NewOrganizationForm, OrganizationForm, RuleForm, VerdictForm
from .models import (
    Dictionary, DictionaryItem, MetricDefinition, Parameter, Rule, RuleException, RulesetVersion, SimulationRun,
    SourcePolicy, VerdictPolicy,
)
from .services import create_default_version
from .validation import condition_errors, rule_errors, version_errors
from apps.common.ui import current_lang, js_texts, tr, tr_lazy

Status = RulesetVersion.Status
TABS = [("rules", tr_lazy("Стоп-факторы")), ("exceptions", tr_lazy("Исключения")), ("verdicts", tr_lazy("Итоговое решение")),
        ("sources", tr_lazy("Откуда данные")), ("params", tr_lazy("Общие значения")), ("dicts", tr_lazy("Списки")),
        ("compare", tr_lazy("Что изменилось")), ("simulate", tr_lazy("Проверка на прошлых заявках"))]
KINDS = {
    "rules": (Rule, RuleForm, "rule", tr_lazy("Правило")),
    "exceptions": (RuleException, ExceptionForm, "exception", tr_lazy("Исключение")),
    "verdicts": (VerdictPolicy, VerdictForm, "verdict", tr_lazy("Вердикт")),
}


# --- Доступ ------------------------------------------------------------------


def viewer(view):
    @wraps(view)
    def wrapper(request, *args, **kwargs):
        if not can_view_rules(request.user):
            raise PermissionDenied
        return view(request, *args, **kwargs)
    return wrapper


def editor(view):
    @wraps(view)
    def wrapper(request, *args, **kwargs):
        if not can_edit_rules(request.user):
            raise PermissionDenied
        return view(request, *args, **kwargs)
    return wrapper


def visible_org(user, code):
    """Организация, если пользователь с ней работает, иначе 404 (чужие организации не видны)"""
    organization = organizations_for(user).filter(code=code).first()
    if organization is None:
        raise Http404
    return organization


def visible_version(user, pk, related=("organization",)):
    version = get_object_or_404(RulesetVersion.objects.select_related(*related), pk=pk)
    if not is_org_admin(user, version.organization):
        raise Http404
    return version


def diff(before, after):
    return {k: [before.get(k), v] for k, v in after.items() if before.get(k) != v and k not in ("updated_at", "updated_by")}


def snapshot(obj):
    return {k: v for k, v in model_to_dict(obj).items() if not hasattr(v, "pk")}


def editable_version(user, pk):
    version = visible_version(user, pk)
    if version.status != Status.DRAFT:
        raise PermissionDenied(tr("Менять можно только черновик"))
    return version


def version_url(version, tab="rules"):
    return f"{reverse('rules:version', args=[version.pk])}?tab={tab}"


def name_of(texts):
    return localized(texts, current_lang())


# --- Организации -------------------------------------------------------------


@viewer
def index(request):
    if not is_su(request.user):
        return redirect("rules:organization", code=org_of(request.user).code)
    rows = []
    for organization in Organization.objects.all():
        versions = list(organization.versions.all())
        published = next((v for v in versions if v.status == Status.PUBLISHED), None)
        draft = next((v for v in versions if v.status in (Status.DRAFT, Status.PENDING_REVIEW)), None)
        rows.append({
            "organization": organization, "published": published, "draft": draft,
            "rules": Rule.objects.filter(version=published, is_enabled=True).count() if published else 0,
            "users": organization.members.count(), "branches": organization.branches.count(),
        })
    return render(request, "rules/index.html", {"rows": rows, "can_create": True})


@viewer
def organization_create(request):
    """su после договора: организация, её первый администратор и стартовые стоп-факторы"""
    if not is_su(request.user):
        raise PermissionDenied
    form = NewOrganizationForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        from apps.accounts.team import create_member

        with transaction.atomic():
            organization = form.save(commit=False)
            organization.created_by = request.user
            organization.save()
            start = form.cleaned_data["start"]
            if start.startswith("template:"):
                ruleset_templates.install(organization, start.split(":", 1)[1], request.user)
            elif start.startswith("copy:"):
                source = Organization.objects.get(pk=start.split(":", 1)[1])
                base = source.versions.filter(status=Status.PUBLISHED).first()
                draft = versioning.create_draft(organization, request.user, base=base)
                versioning.submit(draft, request.user)
            else:
                create_default_version(organization, request.user)
            record("create", organization, user=request.user, organization=organization,
                   diff={"start": [None, start]})
            create_member(request.user, organization, form.admin_data())
        messages.success(request, tr("Организация «{name}» создана, администратор {admin_username} может входить", name=organization.name, admin_username=form.cleaned_data['admin_username']))
        return redirect("rules:organization", code=organization.code)
    return render(request, "rules/organization_form.html", {"form": form, "title": tr("Новая организация")})


@viewer
def organization_detail(request, code):
    organization = visible_org(request.user, code)
    form = None
    if is_su(request.user):
        form = OrganizationForm(request.POST or None, instance=organization)
        if request.method == "POST" and form.is_valid():
            before = snapshot(organization)
            form.save()
            record("update", organization, user=request.user, organization=organization,
                   diff=diff(before, snapshot(organization)))
            messages.success(request, tr("Настройки организации сохранены"))
            return redirect("rules:organization", code=code)
    versions = organization.versions.select_related("created_by", "published_by", "submitted_by").order_by("-number")
    return render(request, "rules/organization.html", {
        "organization": organization, "form": form, "versions": versions,
        "can_edit": can_edit_rules(request.user, organization), "draft": versioning.current_draft(organization),
        "mode_labels": [CheckMode(m).label for m in organization.ordered_check_modes()],
        "channel_labels": [Channel(c).label for c in organization.channels],
    })


@editor
@require_POST
def create_draft(request, code):
    organization = visible_org(request.user, code)
    base = None
    if request.POST.get("base"):
        base = visible_version(request.user, request.POST["base"])
    draft = versioning.create_draft(organization, request.user, base=base)
    return redirect(version_url(draft))


# --- Версии ------------------------------------------------------------------


@viewer
def version_detail(request, pk):
    version = visible_version(request.user, pk, ("organization", "based_on"))
    tab = request.GET.get("tab", "rules")
    if tab not in dict(TABS):
        tab = "rules"
    editable = version.status == Status.DRAFT and can_edit_rules(request.user, version.organization)
    context = {
        "version": version, "version_label": f"v{version.number}", "organization": version.organization, "tab": tab,
        "tabs": TABS, "editable": editable, "can_edit": can_edit_rules(request.user, version.organization),
        "errors": version_errors(version) if version.status in (Status.DRAFT, Status.PENDING_REVIEW) else [],
        "can_approve": (version.status == Status.PENDING_REVIEW and can_edit_rules(request.user, version.organization)
                        and version.submitted_by_id != request.user.pk),
    }
    namer = humanize.Namer.for_version(version)
    if tab == "rules":
        context["items"] = [
            {"obj": r, "title": name_of(r.title), "human": namer.rule(r), "slots": humanize.numeric_slots(r, namer),
             "level": humanize.LEVELS.get(r.level), "level_hint": humanize.LEVEL_HINTS.get(r.level)}
            for r in Rule.objects.filter(version=version).select_related("metric").order_by("eval_order", "code")
        ]
    elif tab == "exceptions":
        context["items"] = [{"obj": e, "title": name_of(e.title), "human": namer.exception(e)}
                            for e in sorted(RuleException.objects.filter(version=version),
                                            key=lambda e: (["rule", "post", "final"].index(e.phase), e.priority, e.code))]
    elif tab == "verdicts":
        context["items"] = [{"obj": v, "title": name_of(v.title), "human": namer.verdict(v)}
                            for v in VerdictPolicy.objects.filter(version=version).order_by("priority")]
    elif tab == "sources":
        context["policies"] = list(SourcePolicy.objects.filter(version=version).order_by("order_no"))
        context["mib_sources"] = [s for s in MIB_SOURCES]
        context["on_failure_choices"] = SourcePolicy.OnFailure.choices
    elif tab == "params":
        context["params"] = Parameter.objects.filter(version=version).order_by("key")
        context["param_types"] = Parameter.ValueType.choices
    elif tab == "dicts":
        context["dictionaries"] = [
            {"obj": d, "name": name_of(d.name),
             "text": "\n".join(item_line(i) for i in d.items.all().order_by("id"))}
            for d in Dictionary.objects.filter(version=version).prefetch_related("items").order_by("code")
        ]
        context["match_modes"] = Dictionary.MatchMode.choices
    elif tab == "compare":
        others = version.organization.versions.exclude(pk=version.pk).order_by("-number")
        default = simulation.default_baseline(version)
        other_id = request.GET.get("with") or (default.pk if default else None)
        other = RulesetVersion.objects.filter(pk=other_id).select_related("organization").first() if other_id else None
        context.update(others=list(others), other=other,
                       sections=version_diff.compare(other, version) if other else [])
        if version.based_on and version.based_on.organization_id != version.organization_id:
            context["others"].append(version.based_on)
    elif tab == "simulate":
        context["runs"] = version.simulations.select_related("baseline_version", "created_by")[:20]
        context["branches"] = Branch.objects.all()
        context["baseline"] = simulation.default_baseline(version)
    return render(request, "rules/version.html", context)


@editor
@require_POST
def simulate(request, pk):
    version = visible_version(request.user, pk)
    try:
        days = max(1, min(365, int(request.POST.get("days") or 30)))
        limit = max(1, min(simulation.MAX_LIMIT, int(request.POST.get("limit") or 500)))
    except ValueError:
        messages.error(request, "Период и количество — целые числа")
        return redirect(version_url(version, "simulate"))
    branch_id = request.POST.get("branch") or None
    result = simulation.run(version, request.user, days=days, branch_id=branch_id, limit=limit)
    record("simulate", result, user=request.user, organization=version.organization, version=version,
           diff={"checks": [None, result.total], "changed": [None, result.changed]})
    return redirect("rules:simulation", pk=result.pk)


@viewer
def simulation_detail(request, pk):
    run = get_object_or_404(SimulationRun.objects.select_related("version__organization", "baseline_version"), pk=pk)
    if not is_org_admin(request.user, run.version.organization):
        raise Http404
    verdicts, rows = simulation.matrix_table(run)
    results = run.results.select_related("verification__branch").order_by("-verification__created_at")
    page = Paginator(results, 50).get_page(request.GET.get("page"))
    return render(request, "rules/simulation.html", {
        "run": run, "version": run.version, "version_label": f"v{run.version.number}", "organization": run.version.organization, "verdicts": verdicts, "rows": rows,
        "page": page, "by_factor": run.summary.get("by_factor", {}) if run.summary else {},
    })


@editor
@require_POST
def version_action(request, pk):
    version = visible_version(request.user, pk)
    action = request.POST.get("action")
    try:
        if action == "submit":
            versioning.submit(version, request.user)
            messages.success(request, tr("Версия опубликована") if version.status == Status.PUBLISHED
                             else tr("Версия отправлена на подтверждение"))
        elif action == "approve":
            versioning.approve(version, request.user)
            messages.success(request, tr("Версия подтверждена и опубликована"))
        elif action == "reject":
            versioning.reject(version, request.user, request.POST.get("comment", ""))
            messages.success(request, tr("Версия возвращена в черновик"))
        elif action == "rollback":
            new = versioning.rollback(version, request.user)
            messages.success(request, tr("Создана версия {number} как копия v{number2}", number=new.number, number2=version.number))
            return redirect("rules:organization", code=version.organization.code)
        elif action == "delete":
            code = version.organization.code
            versioning.delete_draft(version, request.user)
            messages.success(request, tr("Черновик удалён"))
            return redirect("rules:organization", code=code)
        else:
            raise Http404
    except versioning.VersionError as e:
        messages.error(request, str(e))
        for error in e.errors[:10]:
            messages.error(request, error)
    return redirect(version_url(version))


# --- Правила, исключения, вердикты -----------------------------------------


def editor_catalog(version):
    """Метрики, коды правил и параметры для редактора условий на странице"""
    return {
        "metrics": [
            {"code": m.code, "source": m.source, "name": localized(m.name, current_lang()), "type": m.value_type,
             "params": m.params_schema or {}}
            for m in MetricDefinition.objects.filter(is_deprecated=False).order_by("code")
        ],
        "params": list(Parameter.objects.filter(version=version).values_list("key", flat=True)),
        "param_values": {p.key: p.value for p in Parameter.objects.filter(version=version)},
        "labels": humanize.catalog_labels(),
        "rules": list(Rule.objects.filter(version=version).values_list("code", flat=True)),
        "dictionaries": list(Dictionary.objects.filter(version=version).values_list("code", flat=True)),
        "dictionary_names": {d.code: name_of(d.name) or d.code for d in Dictionary.objects.filter(version=version)},
        "texts": js_texts(),
    }


def item_errors(kind, obj):
    catalog = {m.code: m for m in MetricDefinition.objects.all()}
    if kind == "rules":
        return rule_errors(obj, catalog)
    return condition_errors(obj.condition, catalog, tr("Условие"))


@viewer
def item_edit(request, pk, kind, item_pk=None):
    if kind not in KINDS:
        raise Http404
    model, form_class, keyword, label = KINDS[kind]
    version = visible_version(request.user, pk)
    obj = get_object_or_404(model, pk=item_pk, version=version) if item_pk else None
    editable = version.status == Status.DRAFT and can_edit_rules(request.user, version.organization)
    form = form_class(request.POST or None, **{keyword: obj})
    errors = []
    if request.method == "POST":
        if not editable:
            raise PermissionDenied
        if form.is_valid():
            target = obj or model(version=version)
            before = snapshot(target) if obj else {}
            form.apply(target)
            if kind in ("rules", "exceptions"):
                target.updated_by = request.user
            errors = item_errors(kind, target)
            if not errors:
                try:
                    with transaction.atomic():
                        target.save()
                except IntegrityError:
                    errors = [tr("Код или приоритет уже занят в этой версии")]
                else:
                    record("update" if obj else "create", target, user=request.user, organization=version.organization,
                           version=version, diff=diff(before, snapshot(target)))
                    messages.success(request, tr("{label} сохранено", label=label))
                    return redirect(version_url(version, kind))
    return render(request, f"rules/{keyword}_form.html", {
        "version": version, "version_label": f"v{version.number}", "organization": version.organization, "form": form,
        "obj": obj, "kind": kind, "label": label,
        "editable": editable, "errors": errors, "catalog": editor_catalog(version),
        "initial_json": rule_editor_state(form, obj) if kind == "rules" else None,
        "human": human_of(kind, obj, version) if obj else None,
    })


def human_of(kind, obj, version):
    namer = humanize.Namer.for_version(version)
    return {"rules": namer.rule, "exceptions": namer.exception, "verdicts": namer.verdict}[kind](obj)


RULE_JSON_FIELDS = ("metric_params", "threshold_default", "threshold_cases", "outcomes", "guards")


def rule_editor_state(form, rule):
    """Начальное состояние редактора правила: из отправленной формы (после ошибки) или из правила"""
    if form.is_bound:
        state = {"metric": form.data.get("metric", "")}
        for name in RULE_JSON_FIELDS:
            try:
                state[name] = form.fields[name].to_python(form.data.get(name))
            except Exception:
                state[name] = form.fields[name].default
        return state
    if rule is None:
        return {"metric": "", "metric_params": {}, "threshold_default": None, "threshold_cases": [],
                "outcomes": [{"result": "reject", "when": {"all": [{"op": "gt", "value": 0}]}}], "guards": []}
    return {"metric": rule.metric_id or "", **{name: getattr(rule, name) for name in RULE_JSON_FIELDS}}


@editor
@require_POST
def rule_numbers(request, pk, item_pk):
    """Быстрая правка чисел правила без конструктора"""
    version = editable_version(request.user, pk)
    rule = get_object_or_404(Rule, pk=item_pk, version=version)
    namer = humanize.Namer.for_version(version)
    changes = {}
    for slot in humanize.numeric_slots(rule, namer):
        raw = (request.POST.get(slot["path"]) or "").replace(" ", "").replace(",", ".")
        if raw == "":
            continue
        try:
            number = float(raw)
        except ValueError:
            messages.error(request, tr("«{label}»: нужно число", label=slot['label']))
            return redirect(version_url(version, "rules") + f"#rule-{rule.pk}")
        number = int(number) if number.is_integer() else number
        if number != slot["value"]:
            humanize.set_path(rule, slot["path"], number)
            changes[slot["label"]] = [slot["value"], number]
    if changes:
        errors = item_errors("rules", rule)
        if errors:
            for e in errors:
                messages.error(request, e)
            return redirect(version_url(version, "rules") + f"#rule-{rule.pk}")
        rule.updated_by = request.user
        rule.save()
        record("update", rule, user=request.user, organization=version.organization, version=version, diff=changes)
        messages.success(request, tr("{code}: числа сохранены", code=rule.code))
    return redirect(version_url(version, "rules") + f"#rule-{rule.pk}")


@editor
@require_POST
def item_toggle(request, pk, kind, item_pk):
    model = KINDS[kind][0] if kind in KINDS else None
    if model is None:
        raise Http404
    version = editable_version(request.user, pk)
    obj = get_object_or_404(model, pk=item_pk, version=version)
    obj.is_enabled = not obj.is_enabled
    obj.save(update_fields=["is_enabled"])
    record("update", obj, user=request.user, organization=version.organization, version=version,
           diff={"is_enabled": [not obj.is_enabled, obj.is_enabled]})
    return redirect(version_url(version, kind))


@editor
@require_POST
def item_delete(request, pk, kind, item_pk):
    model = KINDS[kind][0] if kind in KINDS else None
    if model is None:
        raise Http404
    version = editable_version(request.user, pk)
    obj = get_object_or_404(model, pk=item_pk, version=version)
    record("delete", obj, user=request.user, organization=version.organization, version=version, diff={"code": [str(obj), None]})
    obj.delete()
    messages.success(request, tr("Удалено"))
    return redirect(version_url(version, kind))


# --- Источники, параметры, справочники --------------------------------------


@editor
@require_POST
def sources_save(request, pk):
    version = editable_version(request.user, pk)
    for policy in SourcePolicy.objects.filter(version=version):
        before = snapshot(policy)
        prefix = f"{policy.source}__"
        policy.is_enabled = request.POST.get(prefix + "enabled") == "on"
        if request.POST.get(prefix + "on_failure") in SourcePolicy.OnFailure.values:
            policy.on_failure = request.POST[prefix + "on_failure"]
        try:
            policy.timeout_ms = max(1000, int(request.POST.get(prefix + "timeout_ms", policy.timeout_ms)))
            policy.retries = max(0, min(5, int(request.POST.get(prefix + "retries", policy.retries))))
        except ValueError:
            messages.error(request, tr("{value}: таймаут и повторы — целые числа", value=policy.get_source_display()))
            return redirect(version_url(version, "sources"))
        settings = dict(policy.settings or {})
        if policy.source == Source.MIB_LOAN_HISTORY:
            if request.POST.get(prefix + "depends_on") == "on":
                settings["depends_on"] = Source.MIB_DEBT
            else:
                settings.pop("depends_on", None)
        if policy.source == Source.KATM_LOADER and request.POST.get(prefix + "report_id", "").isdigit():
            settings["report_id"] = int(request.POST[prefix + "report_id"])
        policy.settings = settings
        policy.save()
        if changes := diff(before, snapshot(policy)):
            record("update", policy, user=request.user, organization=version.organization, version=version, diff=changes)
    messages.success(request, tr("Источники сохранены"))
    return redirect(version_url(version, "sources"))


def parse_param(raw, value_type):
    raw = (raw or "").strip()
    if value_type == "bool":
        return raw.lower() in ("1", "true", "да", "ha", "ҳа", "yes", "on")
    if value_type in ("number", "money", "days"):
        number = float(raw.replace(" ", "").replace(",", "."))
        return int(number) if number.is_integer() else number
    if value_type == "list":
        return [v.strip() for v in raw.split(",") if v.strip()]
    return raw


@editor
@require_POST
def params_save(request, pk):
    version = editable_version(request.user, pk)
    action = request.POST.get("action")
    try:
        if action == "delete":
            param = get_object_or_404(Parameter, pk=request.POST.get("id"), version=version)
            record("delete", param, user=request.user, organization=version.organization, version=version,
                   diff={param.key: [param.value, None]})
            param.delete()
        else:
            key = request.POST.get("key", "").strip().upper()
            value_type = request.POST.get("value_type", "number")
            if not key:
                raise ValueError(tr("Укажите ключ"))
            value = parse_param(request.POST.get("value"), value_type)
            param, created = Parameter.objects.get_or_create(
                version=version, key=key, defaults={"value": value, "value_type": value_type})
            old = None if created else param.value
            param.value, param.value_type = value, value_type
            param.description = request.POST.get("description", param.description)
            param.save()
            record("create" if created else "update", param, user=request.user, organization=version.organization,
                   version=version, diff={key: [old, value]})
        messages.success(request, tr("Параметры сохранены"))
    except ValueError as e:
        messages.error(request, tr("Параметр: {e}", e=e))
    return redirect(version_url(version, "params"))


def item_line(item):
    attrs = " ".join(f"{k}={v}" for k, v in (item.attrs or {}).items())
    return f"{item.value} | {attrs}" if attrs else item.value


def parse_items(text):
    items = []
    for line in (text or "").splitlines():
        if not line.strip():
            continue
        value, _, attrs = line.partition(" | ")
        parsed = dict(part.split("=", 1) for part in attrs.split() if "=" in part)
        items.append((value.strip(), parsed))
    return items


@editor
@require_POST
def dictionary_save(request, pk):
    version = editable_version(request.user, pk)
    code = request.POST.get("code", "").strip()
    if not code:
        messages.error(request, "Укажите код справочника")
        return redirect(version_url(version, "dicts"))
    dictionary, created = Dictionary.objects.get_or_create(
        version=version, code=code, defaults={"name": {"ru": request.POST.get("name") or code}})
    if request.POST.get("action") == "delete":
        record("delete", dictionary, user=request.user, organization=version.organization, version=version,
               diff={"code": [code, None]})
        dictionary.delete()
        messages.success(request, tr("Справочник удалён"))
        return redirect(version_url(version, "dicts"))
    old = [item_line(i) for i in dictionary.items.all().order_by("id")]
    if request.POST.get("match_mode") in Dictionary.MatchMode.values:
        dictionary.match_mode = request.POST["match_mode"]
        dictionary.save(update_fields=["match_mode"])
    items = parse_items(request.POST.get("items"))
    with transaction.atomic():
        dictionary.items.all().delete()
        seen = set()
        for value, attrs in items:
            if value not in seen:
                DictionaryItem.objects.create(dictionary=dictionary, value=value, attrs=attrs)
                seen.add(value)
    record("create" if created else "update", dictionary, user=request.user, organization=version.organization,
           version=version, diff={"значения": [old, [item_line(i) for i in dictionary.items.all().order_by("id")]]})
    messages.success(request, tr("Справочник {code} сохранён", code=code))
    return redirect(version_url(version, "dicts"))


# --- Аудит -------------------------------------------------------------------


def audit(request):
    if not can_view_audit(request.user):
        raise PermissionDenied
    entries = AuditLog.objects.select_related("actor", "organization", "version")
    organizations = organizations_for(request.user)
    if not is_su(request.user):
        # admin и аудитор видят только журнал своей организации
        entries = entries.filter(organization__in=organizations)
    if request.GET.get("org"):
        entries = entries.filter(organization__code=request.GET["org"])
    page = Paginator(entries, 50).get_page(request.GET.get("page"))
    return render(request, "rules/audit.html", {"page": page, "organizations": organizations,
                                                "selected": request.GET.get("org", "")})
