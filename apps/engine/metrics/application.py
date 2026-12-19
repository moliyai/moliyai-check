"""Данные заявки."""
from ..registry import Missing, metric
from .common import n


def field(ctx, name):
    value = ctx.application.get(name)
    if value in (None, ""):
        raise Missing("no_data")
    return value


@metric("application.client_type", source="application", value_type="string",
        name=n("Тип клиента", "Mijoz turi"))
def client_type(ctx):
    return field(ctx, "client_type")


@metric("application.check_mode", source="application", value_type="string",
        name=n("Способ проверки", "Tekshirish usuli"))
def check_mode(ctx):
    return field(ctx, "check_mode")


@metric("application.channel", source="application", value_type="string", name=n("Канал заявки", "Ariza kanali"))
def channel(ctx):
    return field(ctx, "channel")
