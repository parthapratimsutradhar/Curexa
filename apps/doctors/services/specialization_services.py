from apps.doctors.models.specialization_model import Specialization
from django.db.models import Q

def get_all_specializations():
    return Specialization.objects.filter(is_active=True).filter(
        Q(department__isnull=True) | Q(department__is_active=True)
    )

def get_specialization_by_id(specialization_id):
    try:
        return Specialization.objects.filter(
            id=specialization_id,
            is_active=True,
        ).filter(
            Q(department__isnull=True) | Q(department__is_active=True)
        ).get()
    except Specialization.DoesNotExist:
        return None