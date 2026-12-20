"""
Settings shared by every environment (dev and prod).

Secrets and anything that differs between your laptop and the live server are read
from the .env file (or the server's environment variables), never written here.
"""
from datetime import timedelta
from importlib.util import find_spec
from pathlib import Path

import environ
from django.contrib.messages import constants as message_constants

# config/settings/base.py -> up 3 levels = the job-portal folder
BASE_DIR = Path(__file__).resolve().parent.parent.parent

env = environ.Env()
if (BASE_DIR / ".env").exists():
    environ.Env.read_env(str(BASE_DIR / ".env"))

# ---------------------------------------------------------------------------
# Core security settings (values come from .env)
# ---------------------------------------------------------------------------
SECRET_KEY = env("DJANGO_SECRET_KEY", default="")
DEBUG = env.bool("DJANGO_DEBUG", default=False)
ALLOWED_HOSTS = env.list("DJANGO_ALLOWED_HOSTS", default=[])
CSRF_TRUSTED_ORIGINS = env.list("DJANGO_CSRF_TRUSTED_ORIGINS", default=[])

# ---------------------------------------------------------------------------
# Applications: one app per CareerBridge module (see PROJECT_STRUCTURE.md)
# ---------------------------------------------------------------------------
INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "axes",
]

# Google and Microsoft sign-in use django-allauth (only its "socialaccount" part: CareerBridge keeps its own
# email/password login and registration pages). If the package is missing, the site still runs without those buttons.
SOCIAL_LOGIN_INSTALLED = find_spec("allauth") is not None
if SOCIAL_LOGIN_INSTALLED:
    INSTALLED_APPS += [
        "allauth",
        "allauth.account",
        "allauth.socialaccount",
        "allauth.socialaccount.providers.google",
        "allauth.socialaccount.providers.microsoft",
    ]

INSTALLED_APPS += [
    "apps.core",            # shared pieces: home page, dashboards, decorators, form styling
    "apps.accounts",        # Module 1: Account and Access
    "apps.jobs",            # Module 2: Job Recruitment
    "apps.applications",    # Module 3: Application Tracking
    "apps.career_fairs",    # Module 4: Career Fair Management
    "apps.ai_tools",        # Module 5: AI Resume and Career Tools
    "apps.administration",  # Module 6: Administration
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
    "axes.middleware.AxesMiddleware",
]
if SOCIAL_LOGIN_INSTALLED:
    MIDDLEWARE.append("allauth.account.middleware.AccountMiddleware")

ROOT_URLCONF = "config.urls"
WSGI_APPLICATION = "config.wsgi.application"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "templates"],  # shared templates: base.html, error pages, includes
        "APP_DIRS": True,                  # each app's own templates/<app>/ folder
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
                "apps.core.context_processors.site",   # sign-in options, support contact, footer
            ],
        },
    },
]

# ---------------------------------------------------------------------------
# Database: SQLite on your laptop. Set DATABASE_URL in .env to use another database.
# ---------------------------------------------------------------------------
if env("DATABASE_URL", default=""):
    DATABASES = {"default": env.db("DATABASE_URL")}
else:
    DATABASES = {"default": {"ENGINE": "django.db.backends.sqlite3", "NAME": BASE_DIR / "db.sqlite3"}}

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# ---------------------------------------------------------------------------
# Users, login and passwords
# ---------------------------------------------------------------------------
AUTH_USER_MODEL = "accounts.User"

AUTHENTICATION_BACKENDS = [
    "axes.backends.AxesStandaloneBackend",          # counts failed logins (SR_004)
    "django.contrib.auth.backends.ModelBackend",
]
AXES_FAILURE_LIMIT = 5                           # lock after 5 wrong passwords ...
AXES_COOLOFF_TIME = timedelta(minutes=15)        # ... for 15 minutes
AXES_LOCKOUT_PARAMETERS = [["username", "ip_address"]]
AXES_USERNAME_CALLABLE = "apps.accounts.services.login_attempt_username"  # our login form uses "email"
AXES_RESET_ON_SUCCESS = True
AXES_LOCKOUT_TEMPLATE = "429.html"
AXES_HTTP_RESPONSE_CODE = 429

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator", "OPTIONS": {"min_length": 8}},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

# Password reset links (F02 extension) work once and expire after 1 hour.
PASSWORD_RESET_TIMEOUT = 60 * 60

LOGIN_URL = "accounts:login"
LOGIN_REDIRECT_URL = "core:dashboard"
LOGOUT_REDIRECT_URL = "accounts:login"

# Sessions end when the browser closes, and after 2 hours without activity.
SESSION_EXPIRE_AT_BROWSER_CLOSE = True
SESSION_COOKIE_AGE = 60 * 60 * 2
SESSION_SAVE_EVERY_REQUEST = True

# Sensitive account changes (password, sign-in methods) need a sign-in within the last 15 minutes.
RECENT_AUTH_SECONDS = 15 * 60

# ---------------------------------------------------------------------------
# Google and Microsoft sign-in (django-allauth). Each button only appears when its keys are set in .env.
# ---------------------------------------------------------------------------
GOOGLE_CLIENT_ID = env("GOOGLE_CLIENT_ID", default="")
GOOGLE_CLIENT_SECRET = env("GOOGLE_CLIENT_SECRET", default="")
MICROSOFT_CLIENT_ID = env("MICROSOFT_CLIENT_ID", default="")
MICROSOFT_CLIENT_SECRET = env("MICROSOFT_CLIENT_SECRET", default="")
# "common" = personal Microsoft accounts and work/school accounts; "organizations" = work/school only;
# "consumers" = personal only; or a tenant ID to allow one organisation (e.g. a university) only.
MICROSOFT_TENANT = env("MICROSOFT_TENANT", default="common")

SOCIALACCOUNT_PROVIDERS = {
    "google": {
        "APPS": [{"client_id": GOOGLE_CLIENT_ID, "secret": GOOGLE_CLIENT_SECRET, "key": ""}]
        if GOOGLE_CLIENT_ID and GOOGLE_CLIENT_SECRET else [],
        "SCOPE": ["openid", "profile", "email"],          # identity only: no Gmail, contacts, calendar or Drive
        "AUTH_PARAMS": {"access_type": "online", "prompt": "select_account"},
        "OAUTH_PKCE_ENABLED": True,
    },
    "microsoft": {
        "APPS": [{"client_id": MICROSOFT_CLIENT_ID, "secret": MICROSOFT_CLIENT_SECRET,
                  "settings": {"tenant": MICROSOFT_TENANT}}]
        if MICROSOFT_CLIENT_ID and MICROSOFT_CLIENT_SECRET else [],
        "SCOPE": ["User.Read"],                            # sign-in and basic profile only: no mail, files or calendar
        "AUTH_PARAMS": {"prompt": "select_account"},
        "OAUTH_PKCE_ENABLED": True,
    },
}
ACCOUNT_ADAPTER = "apps.accounts.social.AccountAdapter"
SOCIALACCOUNT_ADAPTER = "apps.accounts.social.SocialAccountAdapter"
SOCIALACCOUNT_FORMS = {"signup": "apps.accounts.social.SocialSignupForm"}
ACCOUNT_USER_MODEL_USERNAME_FIELD = None           # CareerBridge users log in with their email
ACCOUNT_LOGIN_METHODS = {"email"}
ACCOUNT_SIGNUP_FIELDS = ["email*", "password1*"]
ACCOUNT_UNIQUE_EMAIL = True
ACCOUNT_EMAIL_VERIFICATION = "none"                # Google confirms the email; see SocialAccountAdapter
SOCIALACCOUNT_AUTO_SIGNUP = False                  # always show "One more step" to choose Job Seeker or Employer
SOCIALACCOUNT_EMAIL_REQUIRED = True
SOCIALACCOUNT_QUERY_EMAIL = True
SOCIALACCOUNT_EMAIL_AUTHENTICATION = False         # never sign in to an existing account just because emails match
SOCIALACCOUNT_EMAIL_AUTHENTICATION_AUTO_CONNECT = False
SOCIALACCOUNT_STORE_TOKENS = False                 # provider tokens are not kept
SOCIALACCOUNT_LOGIN_ON_GET = False                 # the buttons send a POST with a CSRF token

# ---------------------------------------------------------------------------
# Email (password reset links, support messages)
# On a laptop the email is printed in the terminal. On the live server set EMAIL_BACKEND in the environment:
#   apps.core.mail.BrevoAPIBackend          Brevo's HTTPS API (works on Render's free plan, which blocks SMTP ports)
#   django.core.mail.backends.smtp.EmailBackend   any SMTP server (EMAIL_HOST, EMAIL_PORT, EMAIL_HOST_USER, ...)
# ---------------------------------------------------------------------------
EMAIL_BACKEND = env("EMAIL_BACKEND", default="") or "django.core.mail.backends.console.EmailBackend"
DEFAULT_FROM_EMAIL = env("DEFAULT_FROM_EMAIL", default="CareerBridge <no-reply@localhost>")
EMAIL_HOST = env("EMAIL_HOST", default="localhost")
EMAIL_PORT = env.int("EMAIL_PORT", default=587)
EMAIL_HOST_USER = env("EMAIL_HOST_USER", default="")
EMAIL_HOST_PASSWORD = env("EMAIL_HOST_PASSWORD", default="")
EMAIL_USE_TLS = env.bool("EMAIL_USE_TLS", default=True)
EMAIL_TIMEOUT = env.int("EMAIL_TIMEOUT", default=20)
BREVO_API_KEY = env("BREVO_API_KEY", default="")

# The public address of the site, used in links inside emails (e.g. https://careerbridge-lj68.onrender.com).
# Empty: the address the request came to (fine on a laptop).
SITE_URL = env("SITE_URL", default="").rstrip("/")

# Optional public contact address shown on Contact and Support. Leave empty if there isn't one:
# messages sent with the support form are then read by the Admin in CareerBridge.
SUPPORT_EMAIL = env("SUPPORT_EMAIL", default="")

# ---------------------------------------------------------------------------
# Messages: Django calls errors "error"; Bootstrap's red alert is "danger"
# ---------------------------------------------------------------------------
MESSAGE_TAGS = {message_constants.ERROR: "danger"}

# ---------------------------------------------------------------------------
# Language and time
# ---------------------------------------------------------------------------
LANGUAGE_CODE = "en-us"
TIME_ZONE = "Asia/Kuala_Lumpur"
USE_I18N = True
USE_TZ = True

# ---------------------------------------------------------------------------
# Static files (CSS, images) and uploaded files (resumes, logos)
# ---------------------------------------------------------------------------
STATIC_URL = "static/"
STATICFILES_DIRS = [BASE_DIR / "static"]
STATIC_ROOT = BASE_DIR / "staticfiles"

MEDIA_URL = "media/"
MEDIA_ROOT = BASE_DIR / "media"

# Upload limits (REQ_F014, REQ_F020)
RESUME_MAX_BYTES = 5 * 1024 * 1024
LOGO_MAX_BYTES = 2 * 1024 * 1024
DATA_UPLOAD_MAX_MEMORY_SIZE = 6 * 1024 * 1024

# ---------------------------------------------------------------------------
# AI (Module 5): Google Gemini API
# ---------------------------------------------------------------------------
AI_PROVIDER = env("AI_PROVIDER", default="gemini")          # "gemini" or "offline"
GEMINI_API_KEY = env("GEMINI_API_KEY", default="")
GEMINI_MODEL = env("GEMINI_MODEL", default="gemini-2.5-flash")
GEMINI_TIMEOUT_SECONDS = env.int("GEMINI_TIMEOUT_SECONDS", default=60)
