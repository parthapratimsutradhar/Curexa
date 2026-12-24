import os

from .test_settings import *  # noqa: F403


DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.postgresql",
        "NAME": os.environ.get("CI_DATABASE_NAME", "curexa_ci"),
        "USER": os.environ.get("CI_DATABASE_USER", "curexa_ci"),
        "PASSWORD": os.environ.get("CI_DATABASE_PASSWORD", "ci-only-password"),
        "HOST": "127.0.0.1",
        "PORT": "5432",
        "CONN_MAX_AGE": 0,
    }
}
