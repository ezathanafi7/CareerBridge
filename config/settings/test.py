"""Settings for 'python manage.py test': fast password hashing, offline AI, temporary uploads."""
import tempfile

from .dev import *  # noqa: F403

PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]  # tests only: fast
AI_PROVIDER = "offline"
GEMINI_API_KEY = ""
MEDIA_ROOT = tempfile.mkdtemp(prefix="careerbridge-test-media-")
AXES_ENABLED = False
EMAIL_BACKEND = "django.core.mail.backends.locmem.EmailBackend"   # emails are kept in memory, never sent
GOOGLE_CLIENT_ID = GOOGLE_CLIENT_SECRET = MICROSOFT_CLIENT_ID = MICROSOFT_CLIENT_SECRET = ""
SITE_URL = ""
