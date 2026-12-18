import os
from pathlib import Path
from urllib.parse import urlsplit
from django.core.exceptions import ImproperlyConfigured
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parents[3]
load_dotenv(BASE_DIR / ".env", override=False)
SECRET_KEY = os.environ.get("SENIOR_SECRET_KEY", "")
if not SECRET_KEY:
    raise ImproperlyConfigured("SENIOR_SECRET_KEY is required")
ENV = os.environ.get("SENIOR_ENV", "local")
if ENV not in {"local", "production"}:
    raise ImproperlyConfigured("Invalid SENIOR_ENV")
PRODUCTION = ENV == "production"
DEBUG = False
_native_sessions = os.environ.get('SENIOR_NATIVE_SESSIONS', 'false')
if _native_sessions not in {'true', 'false'}:
    raise ImproperlyConfigured('Invalid SENIOR_NATIVE_SESSIONS')
SENIOR_NATIVE_SESSIONS = _native_sessions == 'true'
SITE_URL = os.environ.get("SENIOR_SITE_URL", "http://127.0.0.1:8784").rstrip("/")
origin = urlsplit(SITE_URL)
if (origin.scheme not in {"http", "https"} or not origin.hostname
    or origin.path or origin.query or origin.fragment or origin.username
    or (PRODUCTION and origin.scheme != "https")
    or (not PRODUCTION and origin.hostname not in {"localhost", "127.0.0.1", "::1"})):
    raise ImproperlyConfigured("SENIOR_SITE_URL must be a trusted origin; local is loopback only")
ALLOWED_HOSTS = [s.strip() for s in os.environ.get("SENIOR_ALLOWED_HOSTS", "127.0.0.1,localhost").split(",") if s.strip()]
if "*" in ALLOWED_HOSTS:
    raise ImproperlyConfigured("Wildcard hosts forbidden")
CSRF_TRUSTED_ORIGINS = [SITE_URL]
INSTALLED_APPS = ["django.contrib.auth", "django.contrib.contenttypes", "django.contrib.sessions", "django.contrib.messages", "django.contrib.staticfiles", "web.server.accounts", "allauth", "allauth.account"]
MIDDLEWARE = ["web.server.accounts.middleware.PrivacyHeadersMiddleware", "web.server.accounts.middleware.MailFailureMiddleware", "django.middleware.security.SecurityMiddleware", "django.contrib.sessions.middleware.SessionMiddleware", "django.middleware.common.CommonMiddleware", "django.middleware.csrf.CsrfViewMiddleware", "django.contrib.auth.middleware.AuthenticationMiddleware", "django.contrib.messages.middleware.MessageMiddleware", "allauth.account.middleware.AccountMiddleware"]
ROOT_URLCONF = "web.server.authsite.urls"
ASGI_APPLICATION = "web.server.authsite.asgi.application"
TEMPLATES = [{"BACKEND": "django.template.backends.django.DjangoTemplates", "DIRS": [BASE_DIR / "web/templates"], "APP_DIRS": True, "OPTIONS": {"context_processors": ["django.template.context_processors.request", "django.contrib.auth.context_processors.auth", "django.contrib.messages.context_processors.messages", "web.server.accounts.context_processors.auth_status"]}}]
DATABASES = {"default": {"ENGINE": "django.db.backends.sqlite3", "ATOMIC_REQUESTS": True, "NAME": os.environ.get("SENIOR_DB_PATH", str(BASE_DIR / "data/db/auth.sqlite3"))}}
CACHES = {"default": {"BACKEND": "django.core.cache.backends.db.DatabaseCache", "LOCATION": "auth_cache"}}
AUTH_USER_MODEL = "accounts.User"
AUTHENTICATION_BACKENDS = ["allauth.account.auth_backends.AuthenticationBackend"]
ACCOUNT_LOGIN_METHODS = {"email"}
ACCOUNT_SIGNUP_FIELDS = ["email*", "password1*", "password2*"]
ACCOUNT_USER_MODEL_USERNAME_FIELD = None
ACCOUNT_EMAIL_VERIFICATION = os.environ.get("SENIOR_EMAIL_VERIFICATION", "mandatory")
if ACCOUNT_EMAIL_VERIFICATION not in {"mandatory", "none"}:
    raise ImproperlyConfigured("Invalid SENIOR_EMAIL_VERIFICATION")
ACCOUNT_CONFIRM_EMAIL_ON_GET = False
ACCOUNT_LOGIN_ON_EMAIL_CONFIRMATION = True
ACCOUNT_LOGIN_ON_PASSWORD_RESET = False
ACCOUNT_PREVENT_ENUMERATION = True
ACCOUNT_EMAIL_UNKNOWN_ACCOUNTS = False
ACCOUNT_ADAPTER = "web.server.accounts.adapter.AccountAdapter"
ACCOUNT_FORMS = {"signup": "web.server.accounts.forms.SignupForm", "reset_password": "web.server.accounts.forms.ResetPasswordForm"}
LOGIN_URL = "account_login"
LOGIN_REDIRECT_URL = "/home/"
ACCOUNT_LOGOUT_REDIRECT_URL = "/"
ACCOUNT_EMAIL_CONFIRMATION_AUTHENTICATED_REDIRECT_URL = "/home/"
ACCOUNT_EMAIL_CONFIRMATION_ANONYMOUS_REDIRECT_URL = "/accounts/login/"
AUTH_PASSWORD_VALIDATORS = [{"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator", "OPTIONS": {"min_length": 8}}]
PASSWORD_RESET_TIMEOUT = 3600
LANGUAGE_CODE = "ko"
TIME_ZONE = "Asia/Seoul"
USE_TZ = True
STATIC_URL = "/static/"
STATICFILES_DIRS = [BASE_DIR / "web/static"]
STATIC_ROOT = BASE_DIR / "data/static"
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"
# Accommodate 30 maximum-length Korean worksheet steps, including escaped JSON.
DATA_UPLOAD_MAX_MEMORY_SIZE = 128*1024
FILE_UPLOAD_HANDLERS = ['django.core.files.uploadhandler.MemoryFileUploadHandler']
FILE_UPLOAD_MAX_MEMORY_SIZE = 9*1024*1024
DATA_UPLOAD_MAX_NUMBER_FILES = 1
EMAIL_BACKEND = "django.core.mail.backends.smtp.EmailBackend"
EMAIL_HOST = "smtp.resend.com"
EMAIL_PORT = 465
EMAIL_USE_SSL = True
EMAIL_USE_TLS = False
EMAIL_HOST_USER = "resend"
EMAIL_HOST_PASSWORD = os.environ.get("RESEND_API_KEY", "")
DEFAULT_FROM_EMAIL = os.environ.get("SENIOR_FROM_EMAIL", "")
EMAIL_TIMEOUT = 10
AUTH_MAIL_READY = bool(EMAIL_HOST_PASSWORD and DEFAULT_FROM_EMAIL)
SESSION_COOKIE_NAME = "senior_instructor_sessionid"
CSRF_COOKIE_NAME = "senior_instructor_csrftoken"
SESSION_COOKIE_PATH = "/"
CSRF_COOKIE_PATH = "/"
SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SAMESITE = "Lax"
CSRF_COOKIE_HTTPONLY = True
CSRF_COOKIE_SAMESITE = "Lax"
SESSION_COOKIE_SECURE = PRODUCTION
CSRF_COOKIE_SECURE = PRODUCTION
# The backend is loopback-only; the owned HTTPS proxy overwrites this header.
SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
SECURE_SSL_REDIRECT = PRODUCTION
SECURE_HSTS_SECONDS = 31536000 if PRODUCTION else 0
SECURE_CONTENT_TYPE_NOSNIFF = True
SECURE_REFERRER_POLICY = "same-origin"
X_FRAME_OPTIONS = "DENY"
