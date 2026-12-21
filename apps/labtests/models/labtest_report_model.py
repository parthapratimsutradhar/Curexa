import uuid
from pathlib import Path

from django.conf import settings
from django.core.files.storage import FileSystemStorage
from django.core.validators import FileExtensionValidator
from django.db import models
from django.utils.deconstruct import deconstructible

from apps.core.models.base_model import BaseModel


@deconstructible
class PrivateLabReportStorage(FileSystemStorage):
    def __init__(self):
        super().__init__(
            location=settings.BASE_DIR / "private_uploads" / "lab_reports"
        )


lab_report_storage = PrivateLabReportStorage()


def lab_report_upload_path(instance, filename):
    extension = Path(filename).suffix.lower()
    return f"{instance.booking.patient_id}/{uuid.uuid4().hex}{extension}"


class LabTestReport(BaseModel):
    booking = models.OneToOneField(
        "labtests.TestBooking",
        on_delete=models.CASCADE,
        related_name="lab_report",
    )
    file = models.FileField(
        storage=lab_report_storage,
        upload_to=lab_report_upload_path,
        validators=[FileExtensionValidator(["pdf"])],
    )
    uploaded_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "lab_test_reports"
        ordering = ["-uploaded_at"]
