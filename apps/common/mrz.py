"""MRZ документа по ICAO 9303: TD1 (ID-карта) и TD3 (паспорт)."""
import re

MRZ_FORMAT = re.compile(r"(?:[A-Z0-9<]{30}\n){2}[A-Z0-9<]{30}|[A-Z0-9<]{44}\n[A-Z0-9<]{44}")


def normalize_mrz(value):
    lines = (line.strip() for line in value.upper().splitlines())
    return "\n".join(line for line in lines if line)


def check_digit(text):
    values = (0 if char == "<" else int(char, 36) for char in text)
    return str(sum(value * (7, 3, 1)[i % 3] for i, value in enumerate(values)) % 10)


def mrz_error(mrz, document, pinfl):
    """Return the translation key of the first problem, or None"""
    if not MRZ_FORMAT.fullmatch(mrz):
        return "err_mrz_format"

    # Каждое поле заканчивается своей контрольной цифрой
    lines = mrz.split("\n")
    if len(lines) == 3:
        top, data, _ = lines
        number, personal = top[5:15], top[15:29]
        fields = [number, data[:7], data[8:15], top[5:] + data[:7] + data[8:15] + data[18:]]
    else:
        data = lines[1]
        number, personal = data[:10], data[28:42]
        fields = [number, data[13:20], data[21:28], data[:10] + data[13:20] + data[21:]]
        # У пустого личного номера вместо цифры может стоять <
        if data[28:43].strip("<"):
            fields.append(data[28:43])
    if any(check_digit(field[:-1]) != field[-1] for field in fields):
        return "err_mrz_check_digit"

    if number[:9] != document:
        return "err_mrz_document"
    if re.fullmatch("[0-9]{14}", personal) and personal != pinfl:
        return "err_mrz_pinfl"
    return None
