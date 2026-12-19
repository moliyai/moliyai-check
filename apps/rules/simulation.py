"""Симулятор: прогнать версию правил на прошлых проверках организации и сравнить с базовой версией.

Внешние сервисы не вызываются: используются сохранённые JSON отчёта КАТМ и ответы МИБ (они хранятся бессрочно).
"""
import datetime
from collections import Counter

from django.db import transaction
from django.utils import timezone

from apps.checks.models import Verification
from apps.engine import config as engine_config
from apps.engine import context as engine_context
from apps.engine.evaluator import evaluate

from .models import RulesetVersion, SimulationResult, SimulationRun

MAX_LIMIT = 2000
NO_VERDICT = "—"


def evaluate_with(verification, config):
    ctx = engine_context.build(verification, config)
    if ctx.katm is None:
        # Проверка закончилась после МИБ (досрочный отказ) или КАТМ нет: считаем то, на что хватает данных
        ctx.sources.discard("katm")
    return evaluate(ctx, config)


def outcome(evaluation):
    verdict = (evaluation.verdict or {}).get("code") or NO_VERDICT
    factors = {f["rule_code"]: (f["result"], f["exception_code"] or None) for f in evaluation.factors}
    return verdict, factors


def factor_diff(old, new):
    rows = []
    for code in sorted(set(old) | set(new)):
        if old.get(code) != new.get(code):
            rows.append({
                "code": code,
                "old": format_factor(old.get(code)),
                "new": format_factor(new.get(code)),
            })
    return rows


def format_factor(state):
    if state is None:
        return "—"  # фактора не было; на странице переводится фильтром factor_state
    result, exception = state
    return f"{result} {exception}" if exception else result


def sample(version, days=30, branch_id=None, limit=500):
    since = timezone.now() - datetime.timedelta(days=days)
    checks = (
        Verification.objects.filter(organization=version.organization, status=Verification.Status.DONE, created_at__gte=since)
        .order_by("-created_at")
    )
    if branch_id:
        checks = checks.filter(branch_id=branch_id)
    return checks[:min(limit, MAX_LIMIT)]


def default_baseline(version):
    published = RulesetVersion.objects.filter(organization=version.organization, status=RulesetVersion.Status.PUBLISHED).first()
    if published and published.pk != version.pk:
        return published
    return version.based_on


@transaction.atomic
def run(version, user, days=30, branch_id=None, limit=500, baseline=None):
    baseline = baseline or default_baseline(version)
    run = SimulationRun.objects.create(
        version=version, baseline_version=baseline, created_by=user,
        sample_filter={"days": days, "branch_id": branch_id, "limit": limit},
    )
    new_config = engine_config.load(version)
    old_config = engine_config.load(baseline) if baseline else None

    matrix, by_factor = Counter(), Counter()
    total = changed = 0
    results = []
    for verification in sample(version, days, branch_id, limit):
        new_verdict, new_factors = outcome(evaluate_with(verification, new_config))
        if old_config:
            old_verdict, old_factors = outcome(evaluate_with(verification, old_config))
        else:
            old_verdict, old_factors = verification.verdict_code or NO_VERDICT, {}
        total += 1
        matrix[(old_verdict, new_verdict)] += 1
        diff = factor_diff(old_factors, new_factors)
        for row in diff:
            by_factor[row["code"]] += 1
        if old_verdict != new_verdict or diff:
            changed += 1
            results.append(SimulationResult(run=run, verification=verification, old_verdict=old_verdict,
                                            new_verdict=new_verdict, factor_diff=diff))
    SimulationResult.objects.bulk_create(results)

    verdicts = sorted({v for pair in matrix for v in pair})
    run.status = SimulationRun.Status.DONE
    run.total, run.changed = total, changed
    run.summary = {
        "verdicts": verdicts,
        "matrix": [{"old": old, "new": new, "count": count} for (old, new), count in sorted(matrix.items())],
        "verdict_changed": sum(c for (old, new), c in matrix.items() if old != new),
        "by_factor": dict(by_factor.most_common()),
    }
    run.finished_at = timezone.now()
    run.save()
    return run


def matrix_table(run):
    """Таблица «было → стало» для шаблона: строки — было, столбцы — стало"""
    verdicts = run.summary.get("verdicts", [])
    counts = {(c["old"], c["new"]): c["count"] for c in run.summary.get("matrix", [])}
    return verdicts, [
        {"old": old, "cells": [{"count": counts.get((old, new), 0), "same": old == new} for new in verdicts],
         "total": sum(counts.get((old, new), 0) for new in verdicts)}
        for old in verdicts
    ]
