from apps.doctors.models.department_model import Department
from apps.doctors.models.specialization_model import Specialization
from django.db.models import Count, Q

def get_all_departments():
    return Department.objects.filter(is_active=True).order_by("name")


def get_department_queryset(*, query=""):
    departments = Department.objects.filter(
        is_active=True,
    ).select_related(
        "head",
        "head__doctor",
    ).annotate(
        active_specialization_count=Count(
            "fk_department_specialization_department_id",
            filter=Q(
                fk_department_specialization_department_id__is_active=True
            ),
            distinct=True,
        )
    )

    if query:
        departments = departments.filter(
            Q(name__icontains=query) | Q(description__icontains=query)
        )

    return departments.order_by("name", "pk")


def get_department_counts():
    return {
        "active": Department.objects.filter(is_active=True).count(),
        "specializations": Specialization.objects.filter(
            is_active=True,
            department__is_active=True,
        ).count(),
    }


def delete_department(*, department):
    if not department.is_active:
        return

    department.is_active = False
    department.save(update_fields=["is_active", "updated_at"])