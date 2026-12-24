"""Settings shared by every environment. Secrets and hosts come from the environment."""

from pathlib import Path

import environ
from celery.schedules import crontab

BASE_DIR = Path(__file__).resolve().parents[2]

env = environ.Env()
environ.Env.read_env(BASE_DIR / ".env")

SECRET_KEY = env("DJANGO_SECRET_KEY", default="insecure-dev-key-change-me")
DEBUG = env.bool("DJANGO_DEBUG", default=False)
ALLOWED_HOSTS = env.list("DJANGO_ALLOWED_HOSTS", default=["localhost", "127.0.0.1"])

DJANGO_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
]
THIRD_PARTY_APPS = [
    "rest_framework",
    "rest_framework.authtoken",
]
LOCAL_APPS = [
    "apps.core",
    "apps.accounts",
    "apps.resumes",
    "apps.sources",
    "apps.jobs",
    "apps.matching",
    "apps.searches",
    "apps.phd",
]
INSTALLED_APPS = DJANGO_APPS + THIRD_PARTY_APPS + LOCAL_APPS

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "config.urls"
WSGI_APPLICATION = "config.wsgi.application"
ASGI_APPLICATION = "config.asgi.application"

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
            ],
        },
    },
]

DATABASES = {
    "default": env.db(
        "DATABASE_URL",
        default="postgres://positionfinder:positionfinder@localhost:5432/positionfinder",
    )
}
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

CACHES = {
    "default": {
        "BACKEND": "django.core.cache.backends.redis.RedisCache",
        "LOCATION": env("REDIS_CACHE_URL", default="redis://localhost:6379/1"),
    }
}

# --- Auth -------------------------------------------------------------------
AUTH_USER_MODEL = "accounts.User"
LOGIN_URL = "accounts:login"
LOGIN_REDIRECT_URL = "core:home"
LOGOUT_REDIRECT_URL = "core:home"

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

# --- I18N / time ------------------------------------------------------------
LANGUAGE_CODE = "en-us"
TIME_ZONE = "UTC"
USE_I18N = True
USE_TZ = True

# --- Static & media ---------------------------------------------------------
STATIC_URL = "static/"
STATICFILES_DIRS = [BASE_DIR / "static"]
STATIC_ROOT = BASE_DIR / "staticfiles"
# Uploaded resumes live here; they are never served publicly.
MEDIA_ROOT = BASE_DIR / "media"
MEDIA_URL = "media/"

# --- Django REST Framework --------------------------------------------------
REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": [
        # Token first so unauthenticated API calls get 401 (with WWW-Authenticate), not 403.
        "rest_framework.authentication.TokenAuthentication",
        "rest_framework.authentication.SessionAuthentication",
    ],
    "DEFAULT_PERMISSION_CLASSES": ["rest_framework.permissions.IsAuthenticated"],
    "DEFAULT_PAGINATION_CLASS": "rest_framework.pagination.PageNumberPagination",
    "PAGE_SIZE": 20,
    "DEFAULT_THROTTLE_CLASSES": [
        "rest_framework.throttling.AnonRateThrottle",
        "rest_framework.throttling.UserRateThrottle",
        "apps.core.throttling.WriteScopedRateThrottle",  # views with throttle_scope; POSTs only
    ],
    "DEFAULT_THROTTLE_RATES": {
        "anon": "30/min",
        "user": "300/min",
        "auth": "10/min",
        "search": "20/hour",
        "upload": "20/hour",
        "alert": "20/hour",
        "phd": "10/hour",
    },
}

# PhD finder (Step 11): optional free key from https://openalex.org/settings/api for a larger
# daily budget. Never put a user's email here.
OPENALEX_API_KEY = env("OPENALEX_API_KEY", default="")

# A less guessable admin path in production, e.g. DJANGO_ADMIN_URL=manage-7f3k/
ADMIN_URL = env("DJANGO_ADMIN_URL", default="admin/")

# Rate limiting reads the client IP from X-Forwarded-For only when this is on.
TRUST_X_FORWARDED_FOR = env.bool("TRUST_X_FORWARDED_FOR", default=False)
# DRF throttles: 0 = use REMOTE_ADDR only; 1 = trust one proxy hop of X-Forwarded-For.
REST_FRAMEWORK["NUM_PROXIES"] = 1 if TRUST_X_FORWARDED_FOR else 0

# --- Celery -----------------------------------------------------------------
CELERY_BROKER_URL = env("CELERY_BROKER_URL", default="redis://localhost:6379/0")
CELERY_RESULT_BACKEND = env("CELERY_RESULT_BACKEND", default="redis://localhost:6379/0")
CELERY_TASK_SERIALIZER = "json"
CELERY_RESULT_SERIALIZER = "json"
CELERY_ACCEPT_CONTENT = ["json"]
CELERY_TIMEZONE = TIME_ZONE
CELERY_TASK_TIME_LIMIT = 5 * 60
# Long source fetches get their own queue so searches/alerts never wait behind them.
CELERY_TASK_ROUTES = {"apps.sources.tasks.fetch_source": {"queue": "ingest"}}
CELERY_WORKER_PREFETCH_MULTIPLIER = 1
CELERY_BEAT_SCHEDULE = {
    # Each source's own politeness interval decides whether it really fetches.
    "fetch-all-sources": {"task": "apps.sources.tasks.fetch_all_sources", "schedule": 30 * 60},
    "cleanup-jobs": {
        "task": "apps.jobs.tasks.cleanup_jobs",
        "schedule": crontab(hour=3, minute=30),
    },
    "send-due-alerts": {
        "task": "apps.searches.tasks.send_due_alerts",
        "schedule": crontab(minute=15),
    },
}

# --- Email ------------------------------------------------------------------
# Dev prints emails to the console (worker log); prod sets EMAIL_URL=smtp+tls://user:pass@host:587
EMAIL_CONFIG = env.email_url("EMAIL_URL", default="consolemail://")
vars().update(EMAIL_CONFIG)  # EMAIL_BACKEND, EMAIL_HOST, EMAIL_PORT, ...
DEFAULT_FROM_EMAIL = env("DEFAULT_FROM_EMAIL", default="positionFinder <noreply@localhost>")
SITE_URL = env("SITE_URL", default="http://localhost:8000").rstrip("/")  # links in emails

# --- Resumes ----------------------------------------------------------------
RESUME_MAX_UPLOAD_BYTES = 5 * 1024 * 1024
RESUME_MAX_DOCX_UNCOMPRESSED_BYTES = 50 * 1024 * 1024
RESUME_MAX_PDF_PAGES = 10
RESUME_MIN_TEXT_CHARS = 200

# --- Job sources ------------------------------------------------------------
# Optional URL where source operators can reach us; sent in the User-Agent.
SOURCES_CONTACT_URL = env("SOURCES_CONTACT_URL", default="")

# --- Job retention (cleanup task built in Step 9) ---------------------------
JOB_INACTIVE_AFTER_DAYS = env.int("JOB_INACTIVE_AFTER_DAYS", default=30)
JOB_DELETE_AFTER_DAYS = env.int("JOB_DELETE_AFTER_DAYS", default=90)

# Matching (Step 6): how many of the newest searchable jobs one search scores.
MATCH_MAX_CANDIDATES = env.int("MATCH_MAX_CANDIDATES", default=20000)
# Search (Step 7): a source whose last successful fetch is older than this is refreshed
# in the background when someone searches.
SEARCH_STALE_AFTER_HOURS = env.int("SEARCH_STALE_AFTER_HOURS", default=12)

# --- Logging ----------------------------------------------------------------
LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {
        "default": {"format": "%(asctime)s %(levelname)s %(name)s: %(message)s"},
    },
    "handlers": {"console": {"class": "logging.StreamHandler", "formatter": "default"}},
    "root": {"handlers": ["console"], "level": env("LOG_LEVEL", default="INFO")},
    # pdfminer logs a warning for every odd font/glyph in uploaded PDFs.
    "loggers": {"pdfminer": {"level": "ERROR"}},
}
