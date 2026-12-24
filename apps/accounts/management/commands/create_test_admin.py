from django.core.management.base import BaseCommand
from django.core.management.base import CommandError
from django.conf import settings
import os

from apps.accounts.models import User
from apps.core.constants.default_values import Role


class Command(BaseCommand):
    help = "Create or update the test admin account"

    def add_arguments(self, parser):
        parser.add_argument("--email", default=None)

    def handle(self, *args, **options):
        if not settings.DEBUG:
            raise CommandError(
                "create_test_admin is disabled outside DEBUG mode."
            )

        email = options["email"] or os.environ.get("TEST_ADMIN_EMAIL")
        password = os.environ.get("TEST_ADMIN_PASSWORD")
        if not email or not password:
            raise CommandError(
                "Provide --email and set TEST_ADMIN_PASSWORD."
            )

        user, created = User.objects.get_or_create(
            email=email,
            defaults={
                "first_name": "Test",
                "last_name": "Admin",
                "role": Role.ADMIN.value,
                "is_staff": True,
                "is_superuser": True,
            },
        )

        user.first_name = "Test"
        user.last_name = "Admin"
        user.role = Role.ADMIN.value
        user.is_active = True
        user.is_staff = True
        user.is_superuser = True
        user.set_password(password)
        user.save()

        action = "Created" if created else "Updated"
        self.stdout.write(self.style.SUCCESS(f"{action} test admin: {email}"))
