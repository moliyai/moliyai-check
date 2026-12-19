"""Automated Onboarding System — настройки Django."""
import os
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")

DEBUG = os.getenv("DEBUG", "0") == "1"
SECRET_KEY = os.getenv("SECRET_KEY") or ("dev-only-insecure-key" if DEBUG else None)
if not SECRET_KEY:
    raise RuntimeError("SECRET_KEY is not set")

ALLOWED_HOSTS = [h.strip() for h in os.getenv("ALLOWED_HOSTS", "*").split(",") if h.strip()]
CSRF_TRUSTED_ORIGINS = [o.strip() for o in os.getenv("CSRF_TRUSTED_ORIGINS", "").split(",") if o.strip()]

LOGIN_URL = "login"
LOGIN_REDIRECT_URL = "portal:main"
LOGOUT_REDIRECT_URL = "login"

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "django.contrib.postgres",
    "apps.common",
    "apps.accounts",
    "apps.orgs",
    "apps.rules",
    "apps.checks",
    "apps.engine",
    "apps.audit",
    "apps.portal",
    "apps.api",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "apps.common.ui.LanguageMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
    "django.contrib.auth.middleware.LoginRequiredMiddleware",
]

ROOT_URLCONF = "aos.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
                "apps.common.context_processors.i18n",
            ],
            "builtins": ["apps.common.templatetags.aos"],
        },
    },
]

WSGI_APPLICATION = "aos.wsgi.application"

# В контейнере localhost — сам контейнер: база на хосте доступна как host.docker.internal
DB_HOST = os.getenv("DB_HOST") or "localhost"
if os.getenv("IN_DOCKER") == "1" and DB_HOST in ("localhost", "127.0.0.1"):
    DB_HOST = "host.docker.internal"

DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.postgresql",
        "NAME": os.getenv("DB_NAME", "aos"),
        "USER": os.getenv("DB_USER"),
        "PASSWORD": os.getenv("DB_PASSWORD"),
        "HOST": DB_HOST,
        "PORT": os.getenv("DB_PORT", "5432"),
    }
}

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

LANGUAGE_CODE = "ru"
TIME_ZONE = "Asia/Tashkent"
USE_I18N = True
USE_TZ = True

STATIC_URL = "/static/"
STATICFILES_DIRS = [BASE_DIR / "static"]
STATIC_ROOT = BASE_DIR / "staticfiles"
MEDIA_URL = "/media/"
MEDIA_ROOT = BASE_DIR / "media"

# Загрузка PDF КАТМ: до 15 МБ
DATA_UPLOAD_MAX_MEMORY_SIZE = 15 * 1024 * 1024
KATM_PDF_MAX_SIZE = 15 * 1024 * 1024

# Внешние сервисы. Секреты только здесь, в БД — URL и таймауты (таблица integrations)
MIB_URL = os.getenv("MIB_URL", "")
# KATM_URL и KATM_LOAD_URL — названия из tuyona-msfs, чтобы подходил её .env
KATM_EXTRACTOR_URL = os.getenv("KATM_EXTRACTOR_URL") or os.getenv("KATM_URL", "")
KATM_LOADER_URL = os.getenv("KATM_LOADER_URL") or os.getenv("KATM_LOAD_URL", "")
KATM_LOADER_API_KEY = os.getenv("KATM_LOADER_API_KEY", "")

# PDF КАТМ и персональные данные заявки удаляются через 30 дней
FILE_RETENTION_DAYS = int(os.getenv("FILE_RETENTION_DAYS", 30))

# Проверка, не завершённая за это время с начала (например, воркер не работал), получает ошибку internal
CHECK_TIMEOUT_SECONDS = int(os.getenv("CHECK_TIMEOUT_SECONDS", 15 * 60))

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {
        "masked": {
            "()": "apps.common.log.MaskedFormatter",
            "format": "[{asctime}] [{levelname}] {name}: {message}",
            "style": "{",
        },
    },
    "handlers": {"console": {"class": "logging.StreamHandler", "formatter": "masked"}},
    "root": {"handlers": ["console"], "level": "INFO"},
    "loggers": {"django": {"handlers": [], "level": "INFO"}},
}
