import uuid

from django.db import models
from apps.core.models.base_model import BaseModel
from apps.core.constants.default_values import TestBookingStatus


class LabCollectionSlot(BaseModel):
    booking_date = models.DateField()
    start_time = models.TimeField()
    capacity = models.PositiveSmallIntegerField(default=4)

    class Meta:
        db_table = "lab_collection_slots"
        ordering = ["booking_date", "start_time"]
        constraints = [
            models.UniqueConstraint(
                fields=["booking_date", "start_time"],
                name="unique_lab_collection_slot",
            )
        ]

    def __str__(self):
        return f"{self.booking_date} {self.start_time}"


class TestBooking(BaseModel):

    patient = models.ForeignKey(
        'accounts.PatientProfile',
        on_delete=models.CASCADE,
        related_name='fk_patient_testbooking_patient_id'
    )
    test = models.ForeignKey(
        'labtests.MedicalTest',
        on_delete=models.CASCADE,
        related_name='fk_test_testbooking_test_id'
    )    
    booking_date = models.DateField()
    booking_group = models.UUIDField(default=uuid.uuid4, db_index=True)
    slot = models.ForeignKey(
        LabCollectionSlot,
        on_delete=models.PROTECT,
        related_name="bookings",
        null=True,
        blank=True,
    )
    collection_type = models.CharField(
        max_length=16,
        choices=[("HOME", "Home collection"), ("CENTER", "Collection center")],
        default="CENTER",
    )
    collection_address_snapshot = models.TextField(blank=True)
    hold_expires_at = models.DateTimeField(null=True, blank=True)
    refund_requested = models.BooleanField(default=False)
    status = models.IntegerField(
        choices=[(status.value, status.name) for status in TestBookingStatus],
        default=TestBookingStatus.PENDING.value
    )
    total_price = models.DecimalField(max_digits=10, decimal_places=2)
    
    class Meta:
        db_table = 'test_bookings'
        ordering = ['-booking_date']
        constraints = [
            models.UniqueConstraint(
                fields=["booking_group", "test"],
                name="unique_test_per_lab_booking",
            )
        ]

    def __str__(self):
        patient_name = self.patient.patient.get_full_name() if hasattr(self.patient, 'patient') else self.patient
        return f"{patient_name} - {self.test.name} on {self.booking_date}"