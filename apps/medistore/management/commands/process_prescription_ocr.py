import time
from datetime import timedelta

from django.core.management.base import BaseCommand
from django.conf import settings
from django.utils import timezone

from apps.medistore.models import PrescriptionOCRJob
from apps.medistore.services.prescription_recognition_service import process_prescription


class Command(BaseCommand):
    help = "Process queued prescription OCR jobs."

    def add_arguments(self, parser):
        parser.add_argument("--once", action="store_true")
        parser.add_argument("--limit", type=int, default=1)
        parser.add_argument("--poll-seconds", type=float, default=5.0)

    def handle(self, *args, **options):
        once = options["once"]
        limit = max(1, min(options["limit"], 10))
        while True:
            timeout = getattr(settings, "PRESCRIPTION_OCR_PROCESSING_TIMEOUT_SECONDS", 900)
            stale_before = timezone.now() - timedelta(seconds=timeout)
            PrescriptionOCRJob.objects.filter(
                status=PrescriptionOCRJob.Status.PROCESSING,
                started_at__lt=stale_before,
            ).update(
                status=PrescriptionOCRJob.Status.QUEUED,
                completed_at=None,
                error_code="STALE_PROCESSING_RECOVERED",
            )
            jobs = list(
                PrescriptionOCRJob.objects.select_related("upload")
                .filter(status=PrescriptionOCRJob.Status.QUEUED)
                .order_by("created_at")[:limit]
            )
            if not jobs:
                if once:
                    return
                time.sleep(options["poll_seconds"])
                continue
            for job in jobs:
                process_prescription(job.upload, job)
            if once:
                return
