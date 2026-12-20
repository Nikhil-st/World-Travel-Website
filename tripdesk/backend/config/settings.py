"""
TripDesk settings.

12-factor: every environment-specific value comes from env vars, with safe
local defaults so `python manage.py runserver` works out of the box.
"""
import os
from datetime import timedelta
from pathlib import Path
from urllib.parse import urlparse

BASE_DIR = Path(__file__).resolve().parent.parent


def env(key, default=None):
    return os.environ.get(key, default)


def env_bool(key, default=False):
    return str(env(key, default)).lower() in {"1", "true", "yes", "on"}


SECRET_KEY = env("DJANGO_SECRET_KEY", "dev-only-insecure-key-change-me")
DEBUG = env_bool("DJANGO_DEBUG", True)
ALLOWED_HOSTS = [h.strip() for h in env("DJANGO_ALLOWED_HOSTS", "*").split(",") if h.strip()]
CSRF_TRUSTED_ORIGINS = [o.strip() for o in env("CSRF_TRUSTED_ORIGINS", "").split(",") if o.strip()]

# Hosting platforms (e.g. Render) expose the public hostname; trust it automatically.
PUBLIC_HOSTNAME = env("RENDER_EXTERNAL_HOSTNAME")
if PUBLIC_HOSTNAME:
    if "*" not in ALLOWED_HOSTS and PUBLIC_HOSTNAME not in ALLOWED_HOSTS:
        ALLOWED_HOSTS.append(PUBLIC_HOSTNAME)
    if f"https://{PUBLIC_HOSTNAME}" not in CSRF_TRUSTED_ORIGINS:
        CSRF_TRUSTED_ORIGINS.append(f"https://{PUBLIC_HOSTNAME}")

SITE_NAME = env("SITE_NAME", "TripDesk")
SITE_URL = env("SITE_URL", f"https://{PUBLIC_HOSTNAME}" if PUBLIC_HOSTNAME else "http://localhost:8000")
SUPPORT_PHONE = env("SUPPORT_PHONE", "+1 (800) 000-0000")
SUPPORT_EMAIL = env("SUPPORT_EMAIL", "help@tripdesk.example")

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "django.contrib.sitemaps",
    "rest_framework",
    "drf_spectacular",
    "apps.accounts",
    "apps.catalog",
    "apps.travel",
    "apps.crm",
    "apps.bookings",
    "apps.tours",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    # Serves /static/ (and the built React console) when no Nginx sits in front.
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
    "config.middleware.SecurityHeadersMiddleware",
]

ROOT_URLCONF = "config.urls"
WSGI_APPLICATION = "config.wsgi.application"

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
                "config.context_processors.site",
            ],
        },
    },
]


def _database_from_url(url):
    """postgres://user:pass@host:5432/db -> Django DATABASES entry."""
    p = urlparse(url)
    return {
        "ENGINE": "django.db.backends.postgresql",
        "NAME": p.path.lstrip("/"),
        "USER": p.username,
        "PASSWORD": p.password,
        "HOST": p.hostname,
        "PORT": p.port or 5432,
        "CONN_MAX_AGE": 60,
        "ATOMIC_REQUESTS": True,
    }


DATABASE_URL = env("DATABASE_URL")
DATABASES = {
    "default": _database_from_url(DATABASE_URL)
    if DATABASE_URL
    else {"ENGINE": "django.db.backends.sqlite3", "NAME": BASE_DIR / "db.sqlite3", "ATOMIC_REQUESTS": True}
}

REDIS_URL = env("REDIS_URL")
CACHES = {
    "default": {"BACKEND": "django.core.cache.backends.redis.RedisCache", "LOCATION": REDIS_URL}
    if REDIS_URL
    else {"BACKEND": "django.core.cache.backends.locmem.LocMemCache", "LOCATION": "tripdesk"}
}

AUTH_USER_MODEL = "accounts.User"
AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator", "OPTIONS": {"min_length": 10}},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
]

LANGUAGE_CODE = "en-us"
TIME_ZONE = "UTC"  # store UTC, render in user's zone on the client
USE_I18N = True
USE_TZ = True

STATIC_URL = "/static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
STATICFILES_DIRS = [BASE_DIR / "static"]
STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {"BACKEND": "whitenoise.storage.CompressedStaticFilesStorage"},
}
# Built React agent console (frontend/dist) is copied to console_build/console/ in the
# all-in-one image; WhiteNoise then serves it at /console/ with index.html fallback.
_CONSOLE_ROOT = BASE_DIR / "console_build"
if _CONSOLE_ROOT.is_dir():
    WHITENOISE_ROOT = _CONSOLE_ROOT
    WHITENOISE_INDEX_FILE = True
# Without Nginx (single-container hosting), let Django serve uploaded media.
SERVE_MEDIA = env_bool("SERVE_MEDIA", False)
MEDIA_URL = "/media/"
MEDIA_ROOT = Path(env("MEDIA_ROOT", BASE_DIR / "media"))
FILE_UPLOAD_MAX_MEMORY_SIZE = 5 * 1024 * 1024
DATA_UPLOAD_MAX_MEMORY_SIZE = 6 * 1024 * 1024
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# --- REST API -----------------------------------------------------------------
REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": [
        "rest_framework_simplejwt.authentication.JWTAuthentication",
        "rest_framework.authentication.SessionAuthentication",
    ],
    "DEFAULT_PERMISSION_CLASSES": ["rest_framework.permissions.IsAuthenticated"],
    "DEFAULT_PAGINATION_CLASS": "rest_framework.pagination.PageNumberPagination",
    "PAGE_SIZE": 25,
    "DEFAULT_THROTTLE_CLASSES": [
        "rest_framework.throttling.AnonRateThrottle",
        "rest_framework.throttling.UserRateThrottle",
    ],
    "DEFAULT_THROTTLE_RATES": {
        "anon": env("THROTTLE_ANON", "60/min"),
        "user": env("THROTTLE_USER", "600/min"),
        "leads": env("THROTTLE_LEADS", "5/hour"),
        "search": env("THROTTLE_SEARCH", "30/min"),
        "suggest": env("THROTTLE_SUGGEST", "240/min"),
    },
    "DEFAULT_SCHEMA_CLASS": "drf_spectacular.openapi.AutoSchema",
    "EXCEPTION_HANDLER": "config.exceptions.api_exception_handler",
}

SIMPLE_JWT = {
    "ACCESS_TOKEN_LIFETIME": timedelta(minutes=30),
    "REFRESH_TOKEN_LIFETIME": timedelta(days=7),
    "ROTATE_REFRESH_TOKENS": True,
    "UPDATE_LAST_LOGIN": True,
}

SPECTACULAR_SETTINGS = {
    "TITLE": "TripDesk API — World Travel",
    "DESCRIPTION": "Flight search, lead CRM, agent-assisted booking and payment-link APIs.",
    "VERSION": "1.0.0",
    "ENUM_NAME_OVERRIDES": {
        "LeadStatusEnum": "apps.crm.models.Lead.Status",
        "BookingStatusEnum": "apps.bookings.models.Booking.Status",
        "PaymentStatusEnum": "apps.bookings.models.Payment.Status",
    },
}

# --- Business configuration ---------------------------------------------------
TRAVEL_PROVIDERS = [p for p in env("TRAVEL_PROVIDERS", "mock_gds").split(",") if p]
AMADEUS_CLIENT_ID = env("AMADEUS_CLIENT_ID")
AMADEUS_CLIENT_SECRET = env("AMADEUS_CLIENT_SECRET")
AMADEUS_BASE_URL = env("AMADEUS_BASE_URL", "https://test.api.amadeus.com")
SEARCH_CACHE_TTL = int(env("SEARCH_CACHE_TTL", 300))
PROVIDER_TIMEOUT_SECONDS = float(env("PROVIDER_TIMEOUT_SECONDS", 8))

LEAD_SLA_MINUTES = int(env("LEAD_SLA_MINUTES", 15))
BOOKING_HOLD_MINUTES = int(env("BOOKING_HOLD_MINUTES", 60))
PAYMENT_LINK_MAX_AGE = int(env("PAYMENT_LINK_MAX_AGE", 60 * 60 * 24))

PAYMENT_GATEWAY = env("PAYMENT_GATEWAY", "mock")  # mock | stripe | razorpay
PAYMENT_WEBHOOK_SECRET = env("PAYMENT_WEBHOOK_SECRET", "whsec_dev_only")
PAYMENT_WEBHOOK_TOLERANCE = int(env("PAYMENT_WEBHOOK_TOLERANCE", 300))

SMS_BACKEND = env("SMS_BACKEND", "apps.crm.notifications.ConsoleSMSBackend")
EMAIL_BACKEND = env("EMAIL_BACKEND", "django.core.mail.backends.console.EmailBackend")
DEFAULT_FROM_EMAIL = env("DEFAULT_FROM_EMAIL", "bookings@worldtravel.example")
SERVER_EMAIL = DEFAULT_FROM_EMAIL
ADMINS = [("Bookings desk", a) for a in env("ADMIN_EMAILS", "ops@worldtravel.example").split(",") if a]
LOGIN_URL = "/admin/login/"
NUM_PROXIES = int(env("NUM_PROXIES", 0))  # set to 1 behind Nginx so rate limits see the real client IP

# --- Security hardening (on automatically when DEBUG is off) -------------------
if not DEBUG:
    SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
    SECURE_SSL_REDIRECT = env_bool("SECURE_SSL_REDIRECT", True)
    SECURE_REDIRECT_EXEMPT = [r"^healthz$"]  # platform health checks call plain HTTP
    SESSION_COOKIE_SECURE = True
    CSRF_COOKIE_SECURE = True
    SECURE_HSTS_SECONDS = 60 * 60 * 24 * 365
    SECURE_HSTS_INCLUDE_SUBDOMAINS = True
    SECURE_HSTS_PRELOAD = True
SECURE_CONTENT_TYPE_NOSNIFF = True
X_FRAME_OPTIONS = "DENY"

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {"plain": {"format": "%(asctime)s %(levelname)s %(name)s %(message)s"}},
    "handlers": {"console": {"class": "logging.StreamHandler", "formatter": "plain"}},
    "root": {"handlers": ["console"], "level": env("LOG_LEVEL", "INFO")},
}
