from django.db import models

from apps.core.models.base_model import BaseModel
from apps.labtests.models.testcategory_model import TestCategory

class MedicalTest(BaseModel):
    name = models.CharField(max_length=100)
    category = models.ForeignKey(
        TestCategory,
        on_delete=models.PROTECT,
        related_name='lab_tests',
    )
    price = models.DecimalField(max_digits=10, decimal_places=2)    

    class Meta:
        db_table = 'medical_tests'
        ordering = ['category', 'name']

    def __str__(self):
        return f"{self.name} ({self.category.name})"
