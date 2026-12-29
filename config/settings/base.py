import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent.parent

SECRET_KEY = os.environ["DJANGO_SECRET_KEY"]  # fail fast when missing
DEBUG = os.environ.get("DJANGO_DEBUG", "0") == "1"
ALLOWED_HOSTS = [h for h in os.environ.get("DJANGO_ALLOWED_HOSTS", "").split(",") if h]

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "pages",
    "orders",  # after auth and contenttypes: their post_migrate receivers run first
]

# No LocaleMiddleware on purpose: the site and the admin stay Bulgarian whatever
# the browser's Accept-Language says.
MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "pages.ratelimit.RateLimitMiddleware",  # 429 before CSRF can say 403
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "config.urls"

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
                "pages.context_processors.site",
            ],
        },
    },
]

WSGI_APPLICATION = "config.wsgi.application"

DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.sqlite3",
        "NAME": os.environ.get(
            "DATABASE_PATH", BASE_DIR / "db.sqlite3"
        ),  # scratch DB for hand tests
    }
}

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": f"django.contrib.auth.password_validation.{n}"}
    for n in (
        "UserAttributeSimilarityValidator",
        "MinimumLengthValidator",
        "CommonPasswordValidator",
        "NumericPasswordValidator",
    )
]

LANGUAGE_CODE = "bg"
TIME_ZONE = "Europe/Sofia"
USE_I18N = True
USE_TZ = True

STATIC_URL = "static/"
STATICFILES_DIRS = [BASE_DIR / "static"]
STATIC_ROOT = BASE_DIR / "staticfiles"

# Photos are private: no URL route serves MEDIA_ROOT.
MEDIA_ROOT = Path(os.environ.get("MEDIA_ROOT", BASE_DIR / "media"))  # scratch dir for hand tests

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

MAILERS = {
    "default": {
        "BACKEND": "django.core.mail.backends.filebased.EmailBackend",
        "OPTIONS": {"file_path": str(BASE_DIR / ".tmp" / "mail")},
    }
}
if os.environ.get("EMAIL_HOST"):
    MAILERS["default"] = {
        "BACKEND": "django.core.mail.backends.smtp.EmailBackend",
        "OPTIONS": {
            "host": os.environ["EMAIL_HOST"],
            "port": int(os.environ.get("EMAIL_PORT", "587")),
            "username": os.environ.get("EMAIL_HOST_USER", ""),
            "password": os.environ.get("EMAIL_HOST_PASSWORD", ""),
            "use_tls": os.environ.get("EMAIL_USE_TLS", "true").lower() == "true",
            "timeout": int(
                os.environ.get("EMAIL_TIMEOUT", "10")
            ),  # default is none: a stuck server hangs the send
        },
    }
DEFAULT_FROM_EMAIL = os.environ.get("DEFAULT_FROM_EMAIL", "noreply@example.com")
SITE_URL = os.environ.get("SITE_URL", "http://localhost:8000")
# Alert recipients, comma-separated; empty = no alert email is sent.
COMPANY_ALERT_EMAIL = [
    a.strip() for a in os.environ.get("COMPANY_ALERT_EMAIL", "").split(",") if a.strip()
]

# Company data (name, contacts, social networks); read at start-up by pages.apps.
SITE_CONFIG_PATH = BASE_DIR / "site.toml"

CSRF_FAILURE_VIEW = "pages.views.csrf_failure"

# Order form uploads (batch 1.3)
UPLOAD_MAX_FILES = 30
UPLOAD_MAX_FILE_MB = 20
UPLOAD_MAX_PIXELS = 200_000_000  # 200 MP phone photos pass
DRAFT_RETENTION_HOURS = 24  # abandoned drafts are removed by `purge_orders --delete`
# PLACEHOLDER until the company or a lawyer decides: closed orders are removed this many days
# after closing by `purge_orders --delete` (never scheduled until N is decided).
CLOSED_ORDER_RETENTION_DAYS = int(os.environ.get("CLOSED_ORDER_RETENTION_DAYS", "90"))

# Per client IP, fixed window: path -> (scope, max POSTs, window seconds). Generous because
# mobile carriers and the shop's Wi-Fi share one IP. Same scope = shared counter.
RATE_LIMITS = {
    "/porachka/": ("upload", 30, 3600),
    "/porachka/pregled/": ("upload", 30, 3600),
    "/porachka/izprati/": ("send", 10, 3600),
    "/admin/login/": ("login", 10, 900),
}
