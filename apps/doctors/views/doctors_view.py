from django.views import View
from django.shortcuts import get_object_or_404, redirect, render
from django.http import HttpResponseForbidden
from django.contrib.auth.mixins import AccessMixin
from django.contrib.auth.views import redirect_to_login
from django.db.models import Exists, OuterRef, Q
from django.utils import timezone
from apps.core.constants.default_values import AppointmentStatus, Role
from apps.docbook.models.appointment_model import Appointment
from apps.docbook.models.availability_model import Availability
from apps.doctors.models.doctorprofile_model import DoctorProfile
from apps.doctors.services import doctor_services
from django.utils.timezone import localdate
from django.utils.decorators import method_decorator
from django.views.decorators.csrf import csrf_protect
from rest_framework_simplejwt.exceptions import AuthenticationFailed
from apps.core.utilities.authentication import DoctorCookieJWTAuthentication
from apps.core.utilities.auth_cookies import delete_auth_cookie
from apps.core.utilities.jwt_tokens import (
    blacklist_refresh_token_for_role,
    get_refresh_token_and_user,
)


class DoctorPortalRequiredMixin(AccessMixin):
    login_url = "doctor_login"

    def dispatch(self, request, *args, **kwargs):
        try:
            authenticated = DoctorCookieJWTAuthentication().authenticate(request)
        except AuthenticationFailed as error:
            if error.get_codes() == "wrong_role":
                return HttpResponseForbidden()
            refresh_token, refresh_user = get_refresh_token_and_user(
                request.COOKIES.get("doctor_refresh_token")
            )
            if (
                refresh_token is None
                or not refresh_user.is_active
                or refresh_user.role != Role.DOCTOR.value
            ):
                return redirect(self.login_url)
            return redirect_to_login(
                request.get_full_path(),
                self.get_login_url(),
            )

        if authenticated is None:
            if request.user.is_authenticated:
                return redirect(self.login_url)
            return self.handle_no_permission()

        user, token = authenticated
        if user.role != Role.DOCTOR.value:
            return redirect(self.login_url)
        request.user = user
        request.auth = token
        return super().dispatch(request, *args, **kwargs)


class DoctorProfileView(View):
    def get(self, request, pk):
        profile = get_object_or_404(
            DoctorProfile.objects.select_related(
                "doctor",
                "specialization",
                "specialization__department",
            ),
            id=pk,
            doctor__is_active=True,
            doctor__role=Role.DOCTOR.value,
        )
        today = localdate()
        current_time = timezone.localtime().time()
        availability_slots = Availability.objects.annotate(
            has_appointment=Exists(
                Appointment.objects.filter(
                    availability_id=OuterRef("pk"),
                    is_active=True,
                ).exclude(
                    appointment_status=AppointmentStatus.CANCELLED.value,
                )
            ),
            has_leave=Exists(
                Availability.objects.filter(
                    doctor_id=OuterRef("doctor_id"),
                    date=OuterRef("date"),
                    is_active=True,
                    is_leave=True,
                )
            ),
        ).filter(
            doctor_id=profile.id,
            is_active=True,
            is_available=True,
            is_leave=False,
            date__gte=today,
            start_time__isnull=False,
            end_time__isnull=False,
            has_appointment=False,
            has_leave=False,
        ).filter(
            Q(date__gt=today) | Q(date=today, start_time__gt=current_time)
        ).order_by("date", "start_time")[:5]
        profile_picture = profile.profile_picture
        if isinstance(profile_picture, list):
            profile_picture = profile_picture[0] if profile_picture else ""
        return render(
            request,
            "enduser/doctors/doctor_profile.html",
            {
                "doctor_profile": profile,
                "doctor_image_url": profile_picture or "",
                "doctor_qualifications": profile.fk_qualifications_doctor_profile_doctor_id.filter(
                    is_active=True
                ),
                "availability_slots": availability_slots,
            },
        )


@method_decorator(csrf_protect, name="dispatch")
class DoctorLogoutView(View):
    def post(self, request):
        refresh_token = request.COOKIES.get("doctor_refresh_token")
        if refresh_token:
            blacklist_refresh_token_for_role(refresh_token, Role.DOCTOR.value)
        response = redirect("doctor_login")
        delete_auth_cookie(response, request, "doctor_access_token")
        delete_auth_cookie(response, request, "doctor_refresh_token")
        return response

class DoctorPortalProfileView(DoctorPortalRequiredMixin, View):
    def get(self, request):
        profile = get_object_or_404(DoctorProfile, doctor=request.user)
        return render(
            request,
            "enduser(doctors)/doctor_profile.html",
            {
                "doctor_profile": profile,
                "doctor_qualifications": profile.fk_qualifications_doctor_profile_doctor_id.all(),
            },
        )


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

    if doctor_status == "active":
        qs = qs.filter(is_available_today=True)
    elif doctor_status == "on_leave":
        qs = qs.filter(is_on_leave_today=True)
    elif doctor_status == "not_scheduled":
        qs = qs.filter(
            is_available_today=False,
            is_on_leave_today=False,
        )

    availability_filter = request.GET.get("is_available_today", "").lower()
    if availability_filter == "true":
        qs = qs.filter(is_available_today=True)
    elif availability_filter == "false":
        qs = qs.filter(is_available_today=False)

    specializations = list(
        qs.exclude(specialization__isnull=True)
        .order_by("specialization__name")
        .values_list("specialization__name", flat=True)
        .distinct()
    )

    if specialization:
        qs = qs.filter(specialization__name=specialization)

    ordering = request.GET.get("ordering", "")
    if ordering in {
        "experience_years",
        "-experience_years",
        "consultation_fee",
        "-consultation_fee",
    }:
        qs = qs.order_by(ordering)

    paginator = Paginator(qs, per_page)
    page_obj = paginator.get_page(request.GET.get("page", 1))

    return JsonResponse({
        "date": date or str(localdate()),
        "results": doctor_services.doctor_list_data(page_obj),
        "specializations": specializations,
        "page": page_obj.number,
        "pages": paginator.num_pages,
        "has_next": page_obj.has_next(),
        "has_prev": page_obj.has_previous(),
        "limit": per_page,
        "total": paginator.count,
        "count": paginator.count,
    })
