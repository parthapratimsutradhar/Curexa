from django.db import models

from apps.core.models.base_model import BaseModel


class PrescriptionOCRJob(BaseModel):
    class Status(models.TextChoices):
        QUEUED = "QUEUED", "Queued"
        PROCESSING = "PROCESSING", "Processing"
        SUCCEEDED = "SUCCEEDED", "Succeeded"
        FAILED = "FAILED", "Failed"
        CANCELLED = "CANCELLED", "Cancelled"

    upload = models.OneToOneField(
        "medistore.PrescriptionUpload",
        on_delete=models.CASCADE,
        related_name="ocr_job",
    )
    status = models.CharField(
        max_length=16,
        choices=Status.choices,
        default=Status.QUEUED,
        db_index=True,
    )
    attempt = models.PositiveSmallIntegerField(default=0)
    model_version = models.CharField(max_length=64, blank=True)
    started_at = models.DateTimeField(null=True, blank=True)
    completed_at = models.DateTimeField(null=True, blank=True)
    error_code = models.CharField(max_length=64, blank=True)
    metadata = models.JSONField(default=dict, blank=True)

    class Meta:
        db_table = "prescription_ocr_jobs"
        ordering = ["-created_at"]


class PrescriptionOCRPage(BaseModel):
    upload = models.ForeignKey(
        "medistore.PrescriptionUpload",
        on_delete=models.CASCADE,
        related_name="ocr_pages",
    )
    page_number = models.PositiveIntegerField()
    original_width = models.PositiveIntegerField(null=True, blank=True)
    original_height = models.PositiveIntegerField(null=True, blank=True)
    region_count = models.PositiveIntegerField(default=0)
    model_identifier = models.CharField(max_length=128, blank=True)
    model_version = models.CharField(max_length=64, blank=True)
    metadata = models.JSONField(default=dict, blank=True)

    class Meta:
        db_table = "prescription_ocr_pages"
        constraints = [
            models.UniqueConstraint(
                fields=["upload", "page_number"],
                name="uniq_prescription_ocr_upload_page",
            )
        ]


class PrescriptionOCRItem(BaseModel):
    upload = models.ForeignKey(
        "medistore.PrescriptionUpload",
        on_delete=models.CASCADE,
        related_name="ocr_items",
    )
    source_page = models.PositiveIntegerField(default=1)
    original_text = models.TextField(blank=True)
    extracted = models.JSONField(default=dict)
    alternatives = models.JSONField(default=list, blank=True)
    confidence = models.FloatField(default=0.0)
    review_state = models.CharField(
        max_length=16,
        default="UNRESOLVED",
        choices=[
            ("HIGH_CONFIDENCE", "High confidence"),
            ("REVIEW_REQUIRED", "Review required"),
            ("LOW_CONFIDENCE", "Low confidence"),
            ("UNRESOLVED", "Unresolved"),
            ("CORRECTED", "Corrected"),
            ("VERIFIED", "Verified"),
        ],
    )
    corrected = models.JSONField(null=True, blank=True)
    medicine = models.ForeignKey(
        "medistore.Medicine",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="prescription_ocr_items",
    )

    class Meta:
        db_table = "prescription_ocr_items"
        ordering = ["source_page", "created_at"]
        indexes = [
            models.Index(fields=["upload", "review_state"]),
        ]


class PrescriptionOCRField(BaseModel):
    item = models.ForeignKey(
        PrescriptionOCRItem,
        on_delete=models.CASCADE,
        related_name="fields",
    )
    field_name = models.CharField(max_length=64)
    original_text = models.TextField(blank=True)
    normalized_value = models.JSONField(null=True, blank=True)
    confidence = models.FloatField(default=0.0)
    bounding_box = models.JSONField(default=dict, blank=True)
    source_page = models.PositiveIntegerField(default=1)
    model_identifier = models.CharField(max_length=128, blank=True)
    model_version = models.CharField(max_length=64, blank=True)
    alternatives = models.JSONField(default=list, blank=True)
    review_state = models.CharField(
        max_length=16,
        default="UNRESOLVED",
        choices=[
            ("HIGH_CONFIDENCE", "High confidence"),
            ("REVIEW_REQUIRED", "Review required"),
            ("LOW_CONFIDENCE", "Low confidence"),
            ("UNRESOLVED", "Unresolved"),
            ("CORRECTED", "Corrected"),
            ("VERIFIED", "Verified"),
        ],
    )
    corrected_value = models.JSONField(null=True, blank=True)

    class Meta:
        db_table = "prescription_ocr_fields"
        indexes = [
            models.Index(fields=["item", "field_name"]),
        ]


class PrescriptionOCRAudit(BaseModel):
    upload = models.ForeignKey(
        "medistore.PrescriptionUpload",
        on_delete=models.CASCADE,
        related_name="ocr_audit",
    )
    actor = models.ForeignKey(
        "accounts.User",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="+",
    )
    action = models.CharField(max_length=32)
    item = models.ForeignKey(
        PrescriptionOCRItem,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="audit",
    )
    before = models.JSONField(default=dict, blank=True)
    after = models.JSONField(default=dict, blank=True)
    metadata = models.JSONField(default=dict, blank=True)

    class Meta:
        db_table = "prescription_ocr_audits"
        ordering = ["-created_at"]


class MedicineAlias(BaseModel):
    medicine = models.ForeignKey(
        "medistore.Medicine",
        on_delete=models.CASCADE,
        related_name="recognition_aliases",
    )
    alias = models.CharField(max_length=255)
    country = models.CharField(max_length=64, blank=True)
    source = models.CharField(max_length=128, blank=True)

    class Meta:
        db_table = "medicine_recognition_aliases"
        constraints = [
            models.UniqueConstraint(
                fields=["medicine", "alias", "country"],
                name="uniq_medicine_alias_country",
            )
        ]
        indexes = [models.Index(fields=["alias"])]

