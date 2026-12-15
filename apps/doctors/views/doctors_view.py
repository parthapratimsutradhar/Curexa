from django.views import View
from django.shortcuts import redirect, render
from django.contrib.auth import logout
from django.contrib.auth.mixins import AccessMixin
from apps.core.constants.default_values import Role
from apps.doctors.services import doctor_services


class DoctorPortalRequiredMixin(AccessMixin):
    login_url = "doctor_login"

    def dispatch(self, request, *args, **kwargs):
        if not request.user.is_authenticated:
            return self.handle_no_permission()
        if request.user.role != Role.DOCTOR.value:
            return redirect(self.login_url)
        return super().dispatch(request, *args, **kwargs)


class DoctorProfileView(View):
    def get(self, request, pk):
        return render(request, "enduser/doctors/doctor_profile.html")


class DoctorLogoutView(View):
    def get(self, request):
        logout(request)
        response = redirect("doctor_login")
        response.delete_cookie("access_token")
        response.delete_cookie("refresh_token")
        return response

class DoctorPortalProfileView(DoctorPortalRequiredMixin, View):
    def get(self, request):
        return render(request, "enduser(doctors)/doctor_profile.html")


class DoctorAppointmentManagementView(DoctorPortalRequiredMixin, View):
    def get(self, request):
        return render(request, "enduser(doctors)/appointment_management.html")


class DoctorAvailabilityManagementView(DoctorPortalRequiredMixin, View):
    def get(self, request):
        return render(request, "enduser(doctors)/availability_management.html")


class DoctorEarningView(DoctorPortalRequiredMixin, View):
    def get(self, request):
        return render(request, "enduser(doctors)/doctor_earning.html")


class DoctorPrescriptionView(DoctorPortalRequiredMixin, View):
    def get(self, request):
        return render(request, "enduser(doctors)/prescription.html")



   
from django.core.paginator import Paginator
from django.http import JsonResponse
from django.db.models import Q
from django.utils.timezone import localdate

def doctor_list_api(request):
    date = request.GET.get("date")
    doctor_id = request.GET.get("doctor_id")
    try:
        per_page = int(request.GET.get("limit", 8))
    except (TypeError, ValueError):
        per_page = 8
    per_page = max(1, min(per_page, 200))

    qs = doctor_services.doctor_queryset(
        date=date,
        doctor_id=doctor_id
    )

    search = request.GET.get("search", "").strip()
    specialization = request.GET.get("specialization", "")
    doctor_status = request.GET.get("status", "")

    if search:
        qs = qs.filter(
            Q(doctor__first_name__icontains=search) |
            Q(doctor__last_name__icontains=search) |
            Q(doctor__email__icontains=search)
        )

    if specialization:
        qs = qs.filter(specialization__name=specialization)

    if doctor_status == "active":
        qs = qs.filter(is_available_today=True)
    elif doctor_status == "on_leave":
        qs = qs.filter(is_on_leave_today=True)
    elif doctor_status == "not_scheduled":
        qs = qs.filter(
            is_available_today=False,
            is_on_leave_today=False,
        )

    paginator = Paginator(qs, per_page)
    page_obj = paginator.get_page(request.GET.get("page", 1))

    return JsonResponse({
        "date": date or str(localdate()),
        "results": doctor_services.doctor_list_data(page_obj),
        "page": page_obj.number,
        "pages": paginator.num_pages,
        "has_next": page_obj.has_next(),
        "has_prev": page_obj.has_previous(),
        "limit": per_page,
        "total": paginator.count,
    })
