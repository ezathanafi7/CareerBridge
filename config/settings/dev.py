"""Settings for development on your laptop."""
from .base import *  # noqa: F403  (every setting from base.py)
from .base import SECRET_KEY, env

DEBUG = env.bool("DJANGO_DEBUG", default=True)

# If .env is missing, use a fixed key so the project still starts on a laptop.
# prod.py refuses to start without a real key.
SECRET_KEY = SECRET_KEY or "dev-only-insecure-key-never-use-in-production"
ALLOWED_HOSTS = env.list("DJANGO_ALLOWED_HOSTS", default=["localhost", "127.0.0.1"])
