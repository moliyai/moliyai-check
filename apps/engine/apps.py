from django.apps import AppConfig
from django.db.models.signals import post_migrate


def sync_metrics(sender, **kwargs):
    # У движка нет своих моделей, поэтому ждём миграций приложения правил
    if sender.label != "rules":
        return
    from .registry import sync_definitions

    sync_definitions()


class EngineConfig(AppConfig):
    name = "apps.engine"
    label = "engine"
    verbose_name = "Движок правил"

    def ready(self):
        # Каталог метрик в БД всегда совпадает с кодом
        post_migrate.connect(sync_metrics, dispatch_uid="engine_sync_metrics")
