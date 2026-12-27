import uuid
from pathlib import Path

from django.conf import settings
from django.core.files.storage import FileSystemStorage
from django.db import models
from django.utils.deconstruct import deconstructible

from apps.core.models.base_model import BaseModel


@deconstructible
class PrivatePrescriptionStorage(FileSystemStorage):
    def __init__(self):
        super().__init__(
            location=settings.BASE_DIR / "private_uploads" / "prescriptions"
        )


prescription_storage = PrivatePrescriptionStorage()


def prescription_upload_path(instance, filename):
    extension = Path(filename).suffix.lower()
    return f"{instance.patient_id}/{uuid.uuid4().hex}{extension}"


class PrescriptionUpload(BaseModel):
    class Status(models.TextChoices):
        PENDING = "PENDING", "Pending review"
        APPROVED = "APPROVED", "Approved"
        REJECTED = "REJECTED", "Rejected"

    patient = models.ForeignKey(
        "accounts.PatientProfile",
        on_delete=models.CASCADE,
        related_name="prescription_uploads",
    )
    doctor = models.ForeignKey(
        "doctors.DoctorProfile",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="prescription_upload_reviews",
    )
    file = models.FileField(
        storage=prescription_storage,
        upload_to=prescription_upload_path,
    )
    status = models.CharField(
        max_length=16,
        choices=Status.choices,
        default=Status.PENDING,
    )
    uploaded_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "prescription_uploads"
        ordering = ["-uploaded_at"]
