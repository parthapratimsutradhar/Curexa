from django.db import models
from django.db import transaction
from apps.core.models.base_model import BaseModel
from apps.core.constants.default_values import OrderStatus

class Order(BaseModel):
    patient = models.ForeignKey(
        'accounts.PatientProfile',
        on_delete=models.CASCADE,
        related_name='fk_patient_orders_patient_id'
    )
    prescription = models.ForeignKey(
        "medistore.PrescriptionUpload",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="orders",
    )
    doctor_prescription = models.ForeignKey(
        "docbook.Prescription",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="orders",
    )
    inventory_deducted = models.BooleanField(default=False)
    delivery_address_snapshot = models.TextField(blank=True)
    delivery_phone_snapshot = models.CharField(max_length=15, blank=True)
    order_date = models.DateTimeField(auto_now_add=True)
    order_status = models.IntegerField(
        choices=[(status.value, status.name) for status in OrderStatus],
        default=OrderStatus.PENDING_PAYMENT.value,
    )

    class Meta:
        db_table = 'orders'
        ordering = ['-order_date']

    def __str__(self):
        return f"Order {self.id} by {self.patient.patient.get_full_name()}"

    def save(self, *args, **kwargs):
        created = self._state.adding
        update_fields = kwargs.get("update_fields")
        status_is_being_saved = (
            created or update_fields is None or "order_status" in update_fields
        )
        with transaction.atomic():
            previous_status = None
            if not created:
                previous_status = type(self).objects.filter(pk=self.pk).values_list(
                    "order_status", flat=True
                ).first()
            super().save(*args, **kwargs)
            if status_is_being_saved and (
                created
                or (
                    previous_status is not None
                    and previous_status != self.order_status
                )
            ):
                from apps.orders.models.order_status_history_model import OrderStatusHistory

                OrderStatusHistory.objects.create(
                    order=self,
                    status=self.order_status,
                )
    
