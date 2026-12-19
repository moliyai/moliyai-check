from gunicorn.glogging import Logger

from apps.common.log import PERSONAL_DATA

timeout = 120
graceful_timeout = 120
accesslog = "-"
# Строка запроса не пишется: в поиске по истории там ПИНФЛ
access_log_format = '%(h)s %(t)s "%(m)s %(U)s" %(s)s %(b)s %(L)ss'


class MaskedLogger(Logger):
    def atoms(self, resp, req, environ, request_time):
        atoms = super().atoms(resp, req, environ, request_time)
        atoms["U"] = PERSONAL_DATA.sub("***", atoms["U"])
        return atoms


logger_class = MaskedLogger
