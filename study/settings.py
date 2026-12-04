import ipaddress
import os
from pathlib import Path
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

from django.core.exceptions import ImproperlyConfigured
from django.core.validators import validate_email
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(os.getenv("SHIJU_DOTENV", BASE_DIR / ".env"))
WINDOWS_LOCAL = os.getenv("SHIJU_WINDOWS_LOCAL") == "1"
LOCAL_DIR = Path(os.getenv("LOCAL_DATA_ROOT", BASE_DIR / ".local"))
DEBUG = os.getenv("APP_MODE", "development") == "development"
if os.getenv("APP_MODE", "development") not in {"development", "production"}:
    raise ImproperlyConfigured("APP_MODE must be development or production")


def secret(name, default=""):
    filename = os.getenv(name + "_FILE")
    return Path(filename).read_text(encoding="utf-8").strip() if filename else os.getenv(name, default)


SECRET_KEY = secret("SECRET_KEY", "development-only-local-secret")
PUBLIC_BASE_URL = os.getenv("PUBLIC_BASE_URL", "http://127.0.0.1:8000").rstrip("/")
base = urlsplit(PUBLIC_BASE_URL)
if not base.hostname or base.username or base.password or base.query or base.fragment or base.path:
    raise ImproperlyConfigured("PUBLIC_BASE_URL must be an origin")
ALLOWED_HOSTS = [base.hostname] if not DEBUG else [base.hostname, "localhost", "127.0.0.1", "testserver"]
CSRF_TRUSTED_ORIGINS = [PUBLIC_BASE_URL]
TIME_ZONE = os.getenv("DEFAULT_TIME_ZONE", "Asia/Shanghai")
ZoneInfo(TIME_ZONE)
DEFAULT_DIGEST_TIME = os.getenv("DEFAULT_DIGEST_TIME", "07:30")
UPLOAD_MB = int(os.getenv("MAX_UPLOAD_MB", "20"))
if not 1 <= UPLOAD_MB <= 500:
    raise ImproperlyConfigured("MAX_UPLOAD_MB must be 1 to 500")
MAX_UPLOAD_BYTES = UPLOAD_MB * 1024 * 1024
MAIL_PROFILE = os.getenv("MAIL_PROFILE") or ("local" if DEBUG else "live")
if MAIL_PROFILE not in {"local", "live"}:
    raise ImproperlyConfigured("MAIL_PROFILE must be local or live")
if WINDOWS_LOCAL and MAIL_PROFILE == "local":
    SMTP_HOST, SMTP_PORT, SMTP_MODE = "127.0.0.1", 1025, "plain"
    SMTP_USER, SMTP_PASSWORD, MAIL_FROM = "", "", "desk@example.test"
else:
    SMTP_HOST = os.getenv("SMTP_HOST", "127.0.0.1" if MAIL_PROFILE == "local" else "").strip()
    SMTP_MODE = os.getenv("SMTP_MODE") or ("plain" if MAIL_PROFILE == "local" else "starttls")
    default_port = "1025" if MAIL_PROFILE == "local" else "465" if SMTP_MODE == "ssl" else "587"
    port_text = os.getenv("SMTP_PORT") or default_port
    SMTP_PORT = int(port_text) if port_text.isascii() and port_text.isdecimal() and len(port_text) <= 5 else 0
    SMTP_USER = os.getenv("SMTP_USER", "").strip()
    SMTP_PASSWORD = secret("SMTP_PASSWORD")
    MAIL_FROM = os.getenv("MAIL_FROM", "desk@example.test" if MAIL_PROFILE == "local" else "").strip()
DEEPSEEK_API_KEY = secret("DEEPSEEK_API_KEY").strip()
DEEPSEEK_MODEL = os.getenv("DEEPSEEK_MODEL") or "deepseek-flash"
KIMI_API_KEY = secret("KIMI_API_KEY").strip()
KIMI_MODEL = os.getenv("KIMI_MODEL") or "kimi-k3"
KIMI_API_REGION = os.getenv("KIMI_API_REGION") or "cn"
OPENAI_API_KEY = secret("OPENAI_API_KEY").strip()
OPENAI_MODEL = os.getenv("OPENAI_MODEL") or "gpt-4.1-mini"
AI_ENDPOINT = os.getenv("AI_ENDPOINT", "")
AI_KEY = secret("AI_KEY")
AI_MODEL = os.getenv("AI_MODEL", "")
AI_TIMEOUT = float(os.getenv("AI_TIMEOUT") or "15")
CELERY_BROKER_URL = os.getenv("REDIS_URL", "memory://")
CELERY_TASK_ALWAYS_EAGER = DEBUG and CELERY_BROKER_URL == "memory://"
CELERY_TASK_IGNORE_RESULT = True
CELERY_WORKER_PREFETCH_MULTIPLIER = 1
CELERY_BROKER_CONNECTION_RETRY_ON_STARTUP = True
CELERY_BEAT_SCHEDULE = {"scan-due": {"task": "desk.tasks.tick", "schedule": 30.0}}
if not DEBUG:
    try:
        ip = ipaddress.IPv4Address(base.hostname)
        public = ip.is_global and not ip.is_multicast and base.netloc == str(ip)
    except ValueError:
        public = False
    if base.scheme != "https" or not public:
        raise ImproperlyConfigured("PUBLIC_BASE_URL must be https:// followed by the fixed public IPv4")
    if len(SECRET_KEY) < 50 or SECRET_KEY.startswith(("development-", "change-me", "django-insecure-")):
        raise ImproperlyConfigured("Set an independent SECRET_KEY with at least 50 characters")
    if not (MAIL_PROFILE == "live" and SMTP_HOST and SMTP_USER and SMTP_PASSWORD and MAIL_FROM and
            SMTP_MODE in {"ssl", "starttls"} and 0 < SMTP_PORT < 65536) or (
        SMTP_HOST in {"mailpit", "localhost", "127.0.0.1"} or MAIL_FROM.endswith(".test")
    ):
        raise ImproperlyConfigured("Set the encrypted SMTP submission credentials")
    validate_email(MAIL_FROM)
    password = secret("POSTGRES_PASSWORD")
    if not (os.getenv("POSTGRES_HOST") and password and password != "local-development-db" and os.getenv("REDIS_URL")):
        raise ImproperlyConfigured("Production requires PostgreSQL and Redis")

INSTALLED_APPS = [
    "django.contrib.auth", "django.contrib.contenttypes", "django.contrib.sessions",
    "django.contrib.messages", "django.contrib.staticfiles", "desk",
]
MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware", "whitenoise.middleware.WhiteNoiseMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware", "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware", "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware", "django.middleware.clickjacking.XFrameOptionsMiddleware",
    "desk.middleware.PrivatePages",
]
ROOT_URLCONF = "study.urls"
TEMPLATES = [{
    "BACKEND": "django.template.backends.django.DjangoTemplates",
    "DIRS": [BASE_DIR / "templates"],
    "APP_DIRS": True,
    "OPTIONS": {"context_processors": [
        "django.template.context_processors.request", "django.contrib.auth.context_processors.auth",
        "django.contrib.messages.context_processors.messages",
    ]},
}]
WSGI_APPLICATION = "study.wsgi.application"
if os.getenv("POSTGRES_HOST"):
    DATABASES = {"default": {
        "ENGINE": "django.db.backends.postgresql", "HOST": os.environ["POSTGRES_HOST"],
        "PORT": os.getenv("POSTGRES_PORT", "5432"), "NAME": os.getenv("POSTGRES_DB", "study"),
        "USER": os.getenv("POSTGRES_USER", "study"), "PASSWORD": secret("POSTGRES_PASSWORD"),
    }}
else:
    LOCAL_DIR.mkdir(parents=True, exist_ok=True)
    DATABASES = {"default": {
        "ENGINE": "django.db.backends.sqlite3", "NAME": LOCAL_DIR / "study.sqlite3",
        "OPTIONS": {"transaction_mode": "IMMEDIATE", "timeout": 20},
    }}
LANGUAGE_CODE = "zh-hans"
USE_I18N = True
USE_TZ = True
STATIC_URL = "/static/"
STATICFILES_DIRS = [BASE_DIR / "static"]
STATIC_ROOT = Path(os.getenv("STATIC_ROOT", LOCAL_DIR / "static"))
MEDIA_ROOT = Path(os.getenv("PRIVATE_MEDIA_ROOT", LOCAL_DIR / "private"))
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"
LOGIN_URL = "login"
LOGIN_REDIRECT_URL = "today"
LOGOUT_REDIRECT_URL = "login"
SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https") if not DEBUG else None
SECURE_SSL_REDIRECT = not DEBUG
SECURE_HSTS_SECONDS = 86400 if not DEBUG else 0
SESSION_COOKIE_SECURE = not DEBUG
CSRF_COOKIE_SECURE = not DEBUG
SECURE_CONTENT_TYPE_NOSNIFF = True
SECURE_REFERRER_POLICY = "same-origin"
X_FRAME_OPTIONS = "DENY"
DATA_UPLOAD_MAX_NUMBER_FIELDS = 6000
FILE_UPLOAD_PERMISSIONS = 0o600
AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator", "OPTIONS": {"min_length": 12}},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]
