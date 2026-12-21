from django.core.management.base import BaseCommand

from apps.docbook.services.patient_appointment_services import (
    release_expired_appointment_holds,
)


class Command(BaseCommand):
    help = "Release expired patient appointment payment holds."

    def handle(self, *args, **options):
        released = release_expired_appointment_holds()
        self.stdout.write(
            self.style.SUCCESS(
                f"Released {released} expired appointment hold(s)."
            )
        )
