import logging
import re

# ПИНФЛ, телефон, паспорт и MRZ
PERSONAL_DATA = re.compile(r"[A-Z0-9<]{20,}|[A-Z]{2}\s?[0-9]{7}|[0-9]{7,}")


class MaskedFormatter(logging.Formatter):
    def format(self, record):
        return PERSONAL_DATA.sub("***", super().format(record))
