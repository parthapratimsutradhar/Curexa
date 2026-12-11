from django.core.management.base import BaseCommand

from apps.accounts.models import User
from apps.core.constants.default_values import Role


class Command(BaseCommand):
    help = "Create or update the test admin account"

    def handle(self, *args, **options):
        email = "ppsdev6@gmail.com"
        password = "123456"

        user, created = User.objects.get_or_create(
            email=email,
            defaults={
                "first_name": "Test",
                "last_name": "Admin",
                "role": Role.SUPERUSER.value,
                "is_staff": True,
                "is_superuser": True,
            },
        )

        user.first_name = "Test"
        user.last_name = "Admin"
        user.role = Role.SUPERUSER.value
        user.is_active = True
        user.is_staff = True
        user.is_superuser = True
        user.set_password(password)
        user.save()

        action = "Created" if created else "Updated"
        self.stdout.write(self.style.SUCCESS(f"{action} test admin: {email}"))
