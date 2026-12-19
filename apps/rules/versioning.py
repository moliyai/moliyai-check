"""Жизненный цикл версии правил: черновик → (на подтверждении) → опубликована → архив.

Опубликованные и архивные версии не меняются: на них ссылаются проверки. Любая правка — в черновике,
откат — новая версия, скопированная со старой.
"""
from django.db import transaction
from django.utils import timezone

from apps.audit.models import record

from .models import VERSIONED_MODELS, Dictionary, DictionaryItem, RulesetVersion
from .validation import version_errors
from apps.common.ui import tr

Status = RulesetVersion.Status


class VersionError(Exception):
    def __init__(self, message, errors=()):
        super().__init__(message)
        self.errors = list(errors)


def next_number(organization):
    last = RulesetVersion.objects.filter(organization=organization).order_by("-number").values_list("number", flat=True).first()
    return (last or 0) + 1


def current_draft(organization):
    return RulesetVersion.objects.filter(organization=organization, status__in=(Status.DRAFT, Status.PENDING_REVIEW)).first()


def copy_contents(source, target):
    for model in VERSIONED_MODELS:
        rows = list(model.objects.filter(version=source))
        for row in rows:
            row.pk = None
            row.version = target
        model.objects.bulk_create(rows)
    for dictionary in Dictionary.objects.filter(version=source).prefetch_related("items"):
        items = list(dictionary.items.all())
        dictionary.pk = None
        dictionary.version = target
        dictionary.save()
        DictionaryItem.objects.bulk_create(
            DictionaryItem(dictionary=dictionary, value=i.value, label=i.label, attrs=i.attrs) for i in items
        )


@transaction.atomic
def create_draft(organization, user, base=None, comment=""):
    """Черновик организации: копия base (любой версии, в том числе другой организации) или опубликованной.
    У организации один черновик: если он уже есть, возвращается он"""
    existing = current_draft(organization)
    if existing:
        return existing
    if base is None:
        base = RulesetVersion.objects.filter(organization=organization, status=Status.PUBLISHED).first()
    draft = RulesetVersion.objects.create(
        organization=organization, number=next_number(organization), status=Status.DRAFT, based_on=base, created_by=user,
        comment=comment or (tr("Копия v{number} ({code})", number=base.number, code=base.organization.code) if base else tr("Пустая версия")),
    )
    if base:
        copy_contents(base, draft)
    record("create", draft, user=user, organization=organization, version=draft,
           diff={"based_on": [None, base and f"{base.organization.code} v{base.number}"]})
    return draft


def ensure_editable(version):
    if version.status != Status.DRAFT:
        raise VersionError(tr("Менять можно только черновик"))


def _publish(version, user):
    errors = version_errors(version)
    if errors:
        raise VersionError(tr("Версию нельзя опубликовать"), errors)
    previous = RulesetVersion.objects.filter(organization=version.organization, status=Status.PUBLISHED).exclude(pk=version.pk)
    for old in previous:
        old.status = Status.ARCHIVED
        old.save(update_fields=["status"])
    version.status = Status.PUBLISHED
    version.published_by = user
    version.published_at = timezone.now()
    version.save()
    record("publish", version, user=user, organization=version.organization, version=version)
    return version


@transaction.atomic
def submit(version, user):
    """Отправить черновик. Без подтверждения публикуется сразу, иначе ждёт другого риск-админа"""
    ensure_editable(version)
    version.submitted_by, version.submitted_at = user, timezone.now()
    version.review_comment = ""
    if not version.organization.require_review:
        return _publish(version, user)
    errors = version_errors(version)
    if errors:
        raise VersionError(tr("Версию нельзя отправить на подтверждение"), errors)
    version.status = Status.PENDING_REVIEW
    version.save()
    record("submit", version, user=user, organization=version.organization, version=version)
    return version


@transaction.atomic
def approve(version, user):
    if version.status != Status.PENDING_REVIEW:
        raise VersionError(tr("Версия не ждёт подтверждения"))
    if version.submitted_by_id == user.pk:
        raise VersionError(tr("Подтвердить может только другой пользователь"))
    return _publish(version, user)


@transaction.atomic
def reject(version, user, comment):
    if version.status != Status.PENDING_REVIEW:
        raise VersionError(tr("Версия не ждёт подтверждения"))
    version.status = Status.DRAFT
    version.review_comment = comment
    version.save()
    record("reject", version, user=user, organization=version.organization, version=version, diff={"comment": [None, comment]})
    return version


@transaction.atomic
def rollback(version, user):
    """Вернуть старую версию: её копия публикуется как новая"""
    if version.status not in (Status.ARCHIVED, Status.PUBLISHED):
        raise VersionError(tr("Вернуть можно только опубликованную ранее версию"))
    if current_draft(version.organization):
        raise VersionError(tr("Сначала опубликуйте или удалите текущий черновик"))
    copy = create_draft(version.organization, user, base=version, comment=tr("Откат к v{number}", number=version.number))
    copy.submitted_by, copy.submitted_at = user, timezone.now()
    record("rollback", copy, user=user, organization=version.organization, version=copy, diff={"to": [None, version.number]})
    if version.organization.require_review:
        copy.status = Status.PENDING_REVIEW
        copy.save()
        return copy
    return _publish(copy, user)


@transaction.atomic
def delete_draft(version, user):
    if version.status not in (Status.DRAFT, Status.PENDING_REVIEW):
        raise VersionError(tr("Удалить можно только черновик"))
    record("delete", version, user=user, organization=version.organization, diff={"number": [version.number, None]})
    version.delete()
