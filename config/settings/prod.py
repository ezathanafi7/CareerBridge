"""Settings for the live server. Every secret MUST come from environment variables."""

from django.core.exceptions import ImproperlyConfigured

from .base import *  # noqa: F403
from .base import ALLOWED_HOSTS, CSRF_TRUSTED_ORIGINS, MIDDLEWARE, SECRET_KEY, env

DEBUG = False  # never show the yellow error page to the public

# Refuse to start without a proper secret key, instead of running insecurely.
if not SECRET_KEY or len(SECRET_KEY) < 50:
    raise ImproperlyConfigured("DJANGO_SECRET_KEY must be set to a long random value.")

# ---------------------------------------------------------------------------
# HTTPS and browser security
# ---------------------------------------------------------------------------
# The hosting platform handles HTTPS and tells Django the request was secure.
SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
SECURE_SSL_REDIRECT = env.bool("SECURE_SSL_REDIRECT", default=True)  # http -> https

# HSTS: browsers must use HTTPS for this site for the next year.
SECURE_HSTS_SECONDS = env.int("SECURE_HSTS_SECONDS", default=60 * 60 * 24 * 365)
SECURE_HSTS_INCLUDE_SUBDOMAINS = True
SECURE_HSTS_PRELOAD = True

SECURE_CONTENT_TYPE_NOSNIFF = True  # browsers must not guess file types
SECURE_REFERRER_POLICY = "strict-origin-when-cross-origin"
X_FRAME_OPTIONS = "DENY"  # the site can't be embedded in other sites (clickjacking)

# Login cookies are only sent over HTTPS.
SESSION_COOKIE_SECURE = True
SESSION_COOKIE_HTTPONLY = True
CSRF_COOKIE_SECURE = True

# ---------------------------------------------------------------------------
# Static files (CSS, JS, logo) are served by the app itself with WhiteNoise
# ---------------------------------------------------------------------------
MIDDLEWARE.insert(MIDDLEWARE.index("django.middleware.security.SecurityMiddleware") + 1,
                  "whitenoise.middleware.WhiteNoiseMiddleware")
STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {"BACKEND": "whitenoise.storage.CompressedManifestStaticFilesStorage"},
}

# Render gives the service its own address; allow it automatically.
RENDER_EXTERNAL_HOSTNAME = env("RENDER_EXTERNAL_HOSTNAME", default="")
if RENDER_EXTERNAL_HOSTNAME:
    ALLOWED_HOSTS.append(RENDER_EXTERNAL_HOSTNAME)
    CSRF_TRUSTED_ORIGINS.append(f"https://{RENDER_EXTERNAL_HOSTNAME}")

# ---------------------------------------------------------------------------
# Email: never print emails (they contain password reset links) into the live server's logs.
# Without EMAIL_BACKEND set, nothing is sent: set it as described in .env.example.
# ---------------------------------------------------------------------------
from .base import EMAIL_BACKEND  # noqa: E402

if EMAIL_BACKEND == "django.core.mail.backends.console.EmailBackend":
    EMAIL_BACKEND = "django.core.mail.backends.dummy.EmailBackend"
