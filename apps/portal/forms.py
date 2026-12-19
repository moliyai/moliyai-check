"""Проверка полей формы портала. Функции возвращают ключ перевода ошибки или None."""
import datetime
import re

from django.conf import settings
from django.utils import timezone

from apps.common.choices import CheckMode, ClientType
from apps.common.mrz import mrz_error, normalize_mrz

PINFL = re.compile(r"[0-9]{14}")


def loader_fields(post):
    """Реквизиты для загрузчика КАТМ в том виде, в каком их ждёт загрузчик"""
    return {
        "pinfl": (post.get("pinfl") or "").strip(),
        "doc_series": (post.get("passport_series") or "").strip().upper(),
        "doc_number": (post.get("passport_number") or "").strip(),
        "mrz": normalize_mrz(post.get("mrz") or ""),
        "phone": (post.get("phone_number") or "").strip().lstrip("+").strip(),
        "address": (post.get("address") or "").strip(),
        "amount": (post.get("credit_amount") or "").strip(),
        "credit_end_date": (post.get("credit_end_date") or "").strip(),
    }


def loader_error(data):
    if not PINFL.fullmatch(data["pinfl"]):
        return "err_pinfl_length"
    if not all(data.values()):
        return "err_credentials_required"
    if not re.fullmatch(r"[A-Z]{2}", data["doc_series"]):
        return "err_passport_series"
    if not re.fullmatch(r"[0-9]{7}", data["doc_number"]):
        return "err_passport_number"
    if key := mrz_error(data["mrz"], data["doc_series"] + data["doc_number"], data["pinfl"]):
        return key
    if not re.fullmatch(r"998[0-9]{9}", data["phone"]):
        return "err_phone_number"
    if not 3 <= len(data["address"]) <= 255:
        return "err_address"
    if not re.fullmatch(r"[1-9][0-9]{0,11}(\.[0-9]{1,2})?", data["amount"]):
        return "err_credit_amount"
    try:
        if datetime.date.fromisoformat(data["credit_end_date"]) < timezone.localdate():
            return "err_credit_end_date"
    except ValueError:
        return "err_credit_end_date"
    return None


def pdf_error(upload):
    if not upload:
        return "err_no_file"
    if upload.size > settings.KATM_PDF_MAX_SIZE:
        return "err_file_too_large"
    head = upload.read(5)
    upload.seek(0)
    if head != b"%PDF-":
        return "err_not_pdf"
    return None


def validate(mode, post, files):
    """Вернуть (данные, ключ ошибки). Данные: client_type, pinfl, applicant, pdf"""
    client_type = (post.get("client_type") or "").strip()
    if client_type not in ClientType.values:
        return None, "err_client_type_required"

    data = {"client_type": client_type, "pinfl": "", "applicant": None, "pdf": None}
    if mode == CheckMode.KATM_UPLOAD:
        upload = files.get("katm_pdf")
        if error := pdf_error(upload):
            return None, error
        data["pdf"] = upload
    elif mode == CheckMode.KATM_LOADER:
        fields = loader_fields(post)
        if error := loader_error(fields):
            return None, error
        data["pinfl"] = fields.pop("pinfl")
        data["applicant"] = fields
    elif mode == CheckMode.MIB_ONLY:
        pinfl = (post.get("pinfl") or "").strip()
        if not PINFL.fullmatch(pinfl):
            return None, "err_pinfl_length"
        data["pinfl"] = pinfl
    else:
        return None, "err_mode_forbidden"
    return data, None
