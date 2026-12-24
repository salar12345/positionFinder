"""Settings for pytest. Uses PostgreSQL (same engine as production) — run tests inside Docker:
`docker compose exec web pytest`. pytest-django creates and drops a `test_<db>` database.
Cache, Celery and file storage stay in memory so tests don't need Redis or disk.
"""

from .base import *  # noqa: F403

DEBUG = False
SECRET_KEY = "test-secret-key"

CACHES = {"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}}
PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]

CELERY_TASK_ALWAYS_EAGER = True
CELERY_TASK_EAGER_PROPAGATES = True
CELERY_BROKER_URL = "memory://"
CELERY_RESULT_BACKEND = "cache+memory://"

STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.InMemoryStorage"},
    "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
}
