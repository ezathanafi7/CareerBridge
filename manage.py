#!/usr/bin/env python
"""Django's command-line tool: python manage.py runserver / migrate / test / seed_demo ..."""
import os
import sys


def main():
    # "python manage.py test" uses the test settings (offline AI, temporary uploads).
    default = "config.settings.test" if sys.argv[1:2] == ["test"] else "config.settings.dev"
    os.environ.setdefault("DJANGO_SETTINGS_MODULE", default)
    try:
        from django.core.management import execute_from_command_line
    except ImportError as exc:
        raise ImportError(
            "Couldn't import Django. Did you activate your virtual environment "
            "and run 'pip install -r requirements.txt'?"
        ) from exc
    execute_from_command_line(sys.argv)


if __name__ == "__main__":
    main()
