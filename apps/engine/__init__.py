"""Движок правил: точки входа для пайплайна проверки.

- stop_after_mib(verification): после МИБ, до КАТМ. Если правило с досрочным отказом (short_circuit) отказало,
  возвращает Evaluation по правилам, которым хватает уже полученных данных, иначе None.
- evaluate(verification): после сбора всех данных — факторы и вердикт.
"""


def _prepare(verification):
    from . import config as config_module
    from . import context

    config = config_module.load(verification.ruleset_version)
    return context.build(verification, config), config


def stop_after_mib(verification):
    from apps.common.choices import CheckMode

    from .evaluator import evaluate as run, has_short_circuit_reject

    if verification.check_mode != CheckMode.KATM_LOADER:
        # В «КАТМ PDF» отчёт уже получен, в «Только МИБ» дальше только расчёт
        return None
    ctx, config = _prepare(verification)
    ctx.sources.discard("katm")
    if not has_short_circuit_reject(ctx, config):
        return None
    return run(ctx, config)


def evaluate(verification):
    from .evaluator import evaluate as run

    ctx, config = _prepare(verification)
    return run(ctx, config)
