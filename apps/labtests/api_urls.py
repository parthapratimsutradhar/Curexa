from datetime import datetime, time, timedelta
from pathlib import Path
import uuid

from django.conf import settings
from django.db.models import Q
from django.urls import path, reverse
from django.utils import timezone
from django.utils.dateparse import parse_date
from rest_framework import status
from rest_framework.pagination import PageNumberPagination
from rest_framework.parsers import FormParser, MultiPartParser
from rest_framework.permissions import AllowAny, IsAdminUser, IsAuthenticated
from rest_framework.authentication import SessionAuthentication
from apps.core.utilities.permissions import IsPatient
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.services.patient_services import get_patient
from apps.core.constants.default_values import TestBookingStatus
from apps.labtests.models import LabTestReport, MedicalTest, TestBooking, TestCategory
from apps.orders.models import Invoice
from apps.labtests.services.booking_services import (
    LabBookingError,
    cancel_lab_booking,
    create_lab_booking,
    get_lab_slots,
    pending_payment_payload,
    release_expired_lab_holds,
    reschedule_lab_booking,
)


class LabTestPagination(PageNumberPagination):
    page_size = 12
    page_size_query_param = "page_size"
    max_page_size = 100


class LabHistoryPagination(PageNumberPagination):
    page_size = 10
    page_size_query_param = "page_size"
    max_page_size = 50


class LabCatalogAPIView(APIView):
    permission_classes = [AllowAny]

    def get(self, request):
        queryset = MedicalTest.objects.filter(is_active=True).select_related("category")
        search = request.query_params.get("search", "").strip()
        category = request.query_params.get("category", "").strip()
        sort = request.query_params.get("sort", "name").strip()
        if search:
            queryset = queryset.filter(
                Q(name__icontains=search)
                | Q(category__name__icontains=search)
                | Q(category__description__icontains=search)
            )
        if category and category != "all":
            try:
                category_id = uuid.UUID(category)
            except ValueError:
                queryset = queryset.filter(category__slug=category)
            else:
                queryset = queryset.filter(
                    Q(category__slug=category) | Q(category_id=category_id)
                )
        if sort in {"price_low", "price-low"}:
            queryset = queryset.order_by("price", "name")
        elif sort in {"price_high", "price-high"}:
            queryset = queryset.order_by("-price", "name")
        else:
            queryset = queryset.order_by("name", "id")

        paginator = LabTestPagination()
        page = paginator.paginate_queryset(queryset, request)
        data = [{
            "id": str(item.id),
            "name": item.name,
            "category": item.category.name,
            "category_slug": item.category.slug,
            "price": str(item.price),
        } for item in page]
        response = paginator.get_paginated_response(data)
        response.data["categories"] = [{
            "id": str(category.id),
            "name": category.name,
            "slug": category.slug,
        } for category in TestCategory.objects.filter(
            is_active=True,
            lab_tests__is_active=True,
        ).distinct().order_by("name")]
        return response


class LabSlotsAPIView(APIView):
    permission_classes = [AllowAny]

    def get(self, request):
        booking_date = parse_date(request.query_params.get("date", ""))
        if not booking_date:
            return Response(
                {"detail": "Provide a valid collection date."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        today = timezone.localdate()
        max_date = today + timedelta(
            days=getattr(settings, "LAB_TEST_MAX_ADVANCE_DAYS", 30)
        )
        if booking_date < today or booking_date > max_date:
            return Response(
                {"detail": "Collection date is outside the booking window."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        return Response({
            "date": booking_date.isoformat(),
            "slots": get_lab_slots(booking_date),
        })


class LabBookingCreateAPIView(APIView):
    permission_classes = [IsAuthenticated, IsPatient]

    def post(self, request):
        if not isinstance(request.data, dict):
            return Response(
                {"detail": "A JSON object is required."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        patient = get_patient(request.user.id)
        try:
            result = create_lab_booking(
                patient=patient,
                test_ids=request.data.get("test_ids"),
                date_value=request.data.get("date"),
                time_value=request.data.get("time"),
                collection_type=request.data.get("collection_type"),
            )
        except LabBookingError as error:
            return Response(
                {"detail": str(error)},
                status=error.status_code,
            )
        result["customer_name"] = patient.patient.get_full_name()
        result["customer_email"] = patient.patient.email
        return Response(result, status=status.HTTP_201_CREATED)


_STATUS_VALUES = {
    "pending": TestBookingStatus.PENDING.value,
    "booked": TestBookingStatus.BOOKED.value,
    "completed": TestBookingStatus.COMPLETED.value,
    "cancelled": TestBookingStatus.CANCELLED.value,
}


def _serialize_booking(booking_group):
    bookings = list(
        TestBooking.objects.filter(booking_group=booking_group)
        .select_related("test", "slot")
        .order_by("test__name", "id")
    )
    if not bookings:
        return None
    invoice = Invoice.objects.filter(
        test_booking__booking_group=booking_group,
    ).first()
    booking = (
        next((item for item in bookings if item.pk == invoice.test_booking_id), bookings[0])
        if invoice
        else bookings[0]
    )
    report_exists = LabTestReport.objects.filter(
        booking__booking_group=booking_group,
    ).exists()
    status_member = TestBookingStatus._value2member_map_.get(booking.status)
    collection_datetime = timezone.make_aware(
        datetime.combine(
            booking.booking_date,
            booking.slot.start_time if booking.slot_id else time.min,
        ),
        timezone.get_current_timezone(),
    )
    can_manage = (
        booking.status in {
            TestBookingStatus.PENDING.value,
            TestBookingStatus.BOOKED.value,
        }
        and collection_datetime > timezone.now()
        and (
            booking.hold_expires_at is None
            or booking.hold_expires_at > timezone.now()
        )
    )
    time_value = booking.slot.start_time.strftime("%H:%M") if booking.slot_id else None
    time_label = (
        booking.slot.start_time.strftime("%I:%M %p").lstrip("0")
        if booking.slot_id
        else None
    )
    return {
        "id": str(booking_group),
        "tests": [{
            "id": str(item.test_id),
            "name": item.test.name,
            "price": str(item.total_price),
        } for item in bookings],
        "date": booking.booking_date.isoformat(),
        "time": time_value,
        "time_label": time_label,
        "collection_type": booking.collection_type,
        "collection_address": booking.collection_address_snapshot,
        "status": booking.status,
        "status_name": status_member.name.replace("_", " ").title() if status_member else "Unknown",
        "payment_status": "paid" if invoice and invoice.is_paid else "pending",
        "total_amount": str(invoice.total_amount if invoice else sum(
            (item.total_price for item in bookings),
            start=0,
        )),
        "invoice_number": invoice.invoice_number if invoice else None,
        "hold_expires_at": booking.hold_expires_at.isoformat() if booking.hold_expires_at else None,
        "can_cancel": can_manage,
        "can_reschedule": can_manage,
        "cancel_url": reverse("api-lab-cancel", kwargs={"booking_group": booking_group}) if can_manage else None,
        "reschedule_url": reverse("api-lab-reschedule", kwargs={"booking_group": booking_group}) if can_manage else None,
        "retry_payment_url": (
            reverse("api-lab-retry-payment", kwargs={"booking_group": booking_group})
            if booking.status == TestBookingStatus.PENDING.value
            and can_manage
            and not (invoice and invoice.is_paid)
            else None
        ),
        "report_url": (
            reverse("labtest_report", kwargs={"booking_group": booking_group})
            if report_exists
            else None
        ),
    }


class LabHistoryAPIView(APIView):
    permission_classes = [IsAuthenticated, IsPatient]

    def get(self, request):
        release_expired_lab_holds()
        patient = get_patient(request.user.id)
        status_filter = request.query_params.get("status", "").strip().lower()
        if status_filter and status_filter != "all":
            if status_filter not in _STATUS_VALUES:
                return Response(
                    {"detail": "Invalid booking status."},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            status_value = _STATUS_VALUES[status_filter]
            queryset = TestBooking.objects.filter(
                patient=patient,
                status=status_value,
            )
        else:
            queryset = TestBooking.objects.filter(patient=patient)
        groups = queryset.values(
            "booking_group",
            "booking_date",
        ).distinct().order_by("-booking_date", "-booking_group")
        paginator = LabHistoryPagination()
        page = paginator.paginate_queryset(groups, request)
        data = [
            booking for booking in (
                _serialize_booking(row["booking_group"])
                for row in page
            )
            if booking is not None
        ]
        return paginator.get_paginated_response(data)


class LabBookingCancelAPIView(APIView):
    permission_classes = [IsAuthenticated, IsPatient]

    def post(self, request, booking_group):
        patient = get_patient(request.user.id)
        try:
            result = cancel_lab_booking(booking_group, patient)
        except LabBookingError as error:
            return Response(
                {"detail": str(error)},
                status=error.status_code,
            )
        if result is None:
            return Response(
                {"detail": "Lab booking not found."},
                status=status.HTTP_404_NOT_FOUND,
            )
        return Response(result)


class LabBookingRescheduleAPIView(APIView):
    permission_classes = [IsAuthenticated, IsPatient]

    def post(self, request, booking_group):
        if not isinstance(request.data, dict):
            return Response(
                {"detail": "A JSON object is required."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        patient = get_patient(request.user.id)
        try:
            result = reschedule_lab_booking(
                booking_group,
                patient,
                request.data.get("date"),
                request.data.get("time"),
            )
        except LabBookingError as error:
            return Response(
                {"detail": str(error)},
                status=error.status_code,
            )
        if result is None:
            return Response(
                {"detail": "Lab booking not found."},
                status=status.HTTP_404_NOT_FOUND,
            )
        return Response(result)


class LabBookingRetryPaymentAPIView(APIView):
    permission_classes = [IsAuthenticated, IsPatient]

    def post(self, request, booking_group):
        patient = get_patient(request.user.id)
        try:
            payment = pending_payment_payload(booking_group, patient)
        except LabBookingError as error:
            return Response(
                {"detail": str(error)},
                status=error.status_code,
            )
        if payment is None:
            return Response(
                {"detail": "Lab booking not found."},
                status=status.HTTP_404_NOT_FOUND,
            )
        return Response({
            "payment": payment,
            "customer_name": patient.patient.get_full_name(),
            "customer_email": patient.patient.email,
        })


class LabReportUploadAPIView(APIView):
    authentication_classes = [SessionAuthentication]
    permission_classes = [IsAuthenticated, IsAdminUser]
    parser_classes = [MultiPartParser, FormParser]
    max_file_size = 10 * 1024 * 1024

    def post(self, request, booking_group):
        bookings = TestBooking.objects.filter(
            booking_group=booking_group,
        ).order_by("created_at", "id")
        booking = bookings.first()
        if not booking:
            return Response(
                {"detail": "Lab booking not found."},
                status=status.HTTP_404_NOT_FOUND,
            )
        if bookings.exclude(
            status__in={
                TestBookingStatus.BOOKED.value,
                TestBookingStatus.COMPLETED.value,
            }
        ).exists():
            return Response(
                {"detail": "A report can only be uploaded for a booked collection."},
                status=status.HTTP_409_CONFLICT,
            )
        report_file = request.FILES.get("file")
        if not report_file:
            return Response(
                {"detail": "Select a PDF report to upload."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        if (
            Path(report_file.name).suffix.lower() != ".pdf"
            or report_file.content_type != "application/pdf"
        ):
            return Response(
                {"detail": "Only PDF reports are accepted."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        if report_file.size > self.max_file_size:
            return Response(
                {"detail": "Report must be 10 MB or smaller."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        if report_file.read(5) != b"%PDF-":
            report_file.seek(0)
            return Response(
                {"detail": "The uploaded file is not a valid PDF."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        report_file.seek(0)

        report = LabTestReport.objects.filter(
            booking__booking_group=booking_group,
        ).first()
        if report:
            old_file_name = report.file.name
            report.file = report_file
            report.save(update_fields=["file", "updated_at"])
            if old_file_name and old_file_name != report.file.name:
                report.file.storage.delete(old_file_name)
        else:
            invoice_booking_id = Invoice.objects.filter(
                test_booking__booking_group=booking_group,
            ).values_list("test_booking_id", flat=True).first()
            if invoice_booking_id:
                booking = bookings.get(pk=invoice_booking_id)
            report = LabTestReport.objects.create(
                booking=booking,
                file=report_file,
            )
        bookings.update(
            status=TestBookingStatus.COMPLETED.value,
            hold_expires_at=None,
            updated_at=timezone.now(),
        )
        return Response({
            "booking_id": str(booking_group),
            "report_url": reverse("labtest_report", kwargs={"booking_group": booking_group}),
            "status": TestBookingStatus.COMPLETED.value,
        }, status=status.HTTP_201_CREATED)


urlpatterns = [
    path("lab-tests/", LabCatalogAPIView.as_view(), name="api-lab-tests"),
    path("lab-tests/slots/", LabSlotsAPIView.as_view(), name="api-lab-slots"),
    path("lab-tests/bookings/", LabBookingCreateAPIView.as_view(), name="api-lab-book"),
    path("lab-tests/history/", LabHistoryAPIView.as_view(), name="api-lab-history"),
    path(
        "lab-tests/bookings/<uuid:booking_group>/cancel/",
        LabBookingCancelAPIView.as_view(),
        name="api-lab-cancel",
    ),
    path(
        "lab-tests/bookings/<uuid:booking_group>/reschedule/",
        LabBookingRescheduleAPIView.as_view(),
        name="api-lab-reschedule",
    ),
    path(
        "lab-tests/bookings/<uuid:booking_group>/retry-payment/",
        LabBookingRetryPaymentAPIView.as_view(),
        name="api-lab-retry-payment",
    ),
    path(
        "lab-tests/bookings/<uuid:booking_group>/report/",
        LabReportUploadAPIView.as_view(),
        name="api-lab-report-upload",
    ),
]
