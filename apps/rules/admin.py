"""Служебный просмотр правил. Редактор правил для риск-админов — отдельная админка (этап 4)."""
from django.contrib import admin

from .models import (
    Dictionary, DictionaryItem, MetricDefinition, Parameter, Rule, RuleException, RulesetVersion, SimulationRun,
    SourcePolicy, VerdictPolicy,
)


@admin.register(RulesetVersion)
class RulesetVersionAdmin(admin.ModelAdmin):
    list_display = ("organization", "number", "status", "created_by", "created_at", "published_at")
    list_filter = ("organization", "status")


@admin.register(MetricDefinition)
class MetricDefinitionAdmin(admin.ModelAdmin):
    list_display = ("code", "source", "value_type", "is_deprecated")
    list_filter = ("source", "is_deprecated")


class VersionedAdmin(admin.ModelAdmin):
    list_filter = ("version__organization", "version")


@admin.register(Rule)
class RuleAdmin(VersionedAdmin):
    list_display = ("code", "version", "level", "is_enabled", "eval_order", "metric")
    list_editable = ("is_enabled",)


@admin.register(RuleException)
class RuleExceptionAdmin(VersionedAdmin):
    list_display = ("code", "version", "phase", "priority", "is_enabled")


@admin.register(VerdictPolicy)
class VerdictPolicyAdmin(VersionedAdmin):
    list_display = ("priority", "api_code", "version", "badge", "is_enabled")


@admin.register(SourcePolicy)
class SourcePolicyAdmin(VersionedAdmin):
    list_display = ("source", "version", "is_enabled", "on_failure", "timeout_ms")


@admin.register(Parameter)
class ParameterAdmin(VersionedAdmin):
    list_display = ("key", "value", "value_type", "version")


class DictionaryItemInline(admin.TabularInline):
    model = DictionaryItem
    extra = 0


@admin.register(Dictionary)
class DictionaryAdmin(VersionedAdmin):
    list_display = ("code", "version", "match_mode")
    inlines = [DictionaryItemInline]


@admin.register(SimulationRun)
class SimulationRunAdmin(admin.ModelAdmin):
    list_display = ("version", "status", "total", "changed", "created_at")
