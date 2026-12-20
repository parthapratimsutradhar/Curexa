from django.db import models

from apps.core.constants.default_values import OrderStatus
from apps.core.models.base_model import BaseModel


class OrderStatusHistory(BaseModel):
    order = models.ForeignKey(
        "orders.Order",
        on_delete=models.CASCADE,
        related_name="status_history",
    )
    status = models.IntegerField(
        choices=[(status.value, status.name) for status in OrderStatus]
    )
    note = models.TextField(blank=True)

    class Meta:
        db_table = "order_status_history"
        ordering = ["created_at", "id"]
