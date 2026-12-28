from datetime import datetime
from decimal import Decimal
from pathlib import Path
from django.http import FileResponse

from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import transaction
from django.db.models import Q, Sum
from django.shortcuts import get_object_or_404
from django.utils import timezone
from django.utils.dateparse import parse_date
from rest_framework import serializers, status
from rest_framework.parsers import FormParser, JSONParser, MultiPartParser
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.models.patientprofile_model import PatientProfile
from apps.accounts.models.users_model import User
from apps.core.constants.default_values import (
    AppointmentStatus,
    PaymentMethod,
    PaymentStatus,
    Role,
)
from apps.core.utilities.authentication import DoctorCookieJWTAuthentication
from apps.core.utilities.permissions import RolePermission
from apps.docbook.models import (
    Appointment,
    Availability,
    Prescription,
    PrescriptionItem,
)
from apps.docbook.services import appointment_services, availability_services
from apps.doctors.models.doctorprofile_model import DoctorProfile
from apps.doctors.models.qualification_model import Qualification
from apps.doctors.services import doctor_services
from apps.medistore.models import (
    Medicine,
    PrescriptionOCRJob,
    PrescriptionOCRAudit,
    PrescriptionOCRItem,
    PrescriptionUpload,
)
from apps.medistore.services.prescription_recognition_service import process_prescription
from apps.orders.models import Payment


class DoctorPortalAPIView(APIView):
    authentication_classes = [DoctorCookieJWTAuthentication]
    permission_classes = [IsAuthenticated, RolePermission]
    allowed_roles = [Role.DOCTOR.value]

    def get_doctor_profile(self, request):
        return get_object_or_404(DoctorProfile, doctor=request.user)


class DoctorQualificationInputSerializer(serializers.Serializer):
    id = serializers.UUIDField(required=False)
    degree = serializers.CharField(max_length=255)
    institution = serializers.CharField(max_length=255, allow_blank=True)
    completion_year = serializers.DateField()

    def validate(self, attrs):
        qualification_id = attrs.get("id")
        doctor = self.context.get("doctor")
        if qualification_id and not Qualification.objects.filter(
            id=qualification_id,
            doctor=doctor,
        ).exists():
            raise serializers.ValidationError(
                "A qualification does not belong to this doctor."
            )
        return attrs


class DoctorProfileUpdateSerializer(serializers.Serializer):
    first_name = serializers.CharField(max_length=55, required=False)
    middle_name = serializers.CharField(
        max_length=55,
        required=False,
        allow_blank=True,
        allow_null=True,
    )
    last_name = serializers.CharField(max_length=55, required=False)
    email = serializers.EmailField(required=False)
    contact_number = serializers.CharField(
        max_length=15,
        required=False,
        allow_blank=True,
        allow_null=True,
    )
    clinic_address = serializers.CharField(
        max_length=255,
        required=False,
        allow_blank=True,
        allow_null=True,
    )
    house_number = serializers.CharField(
        max_length=100,
        required=False,
        allow_blank=True,
        allow_null=True,
    )
    street = serializers.CharField(
        max_length=255,
        required=False,
        allow_blank=True,
        allow_null=True,
    )
    city = serializers.CharField(
        max_length=100,
        required=False,
        allow_blank=True,
        allow_null=True,
    )
    state = serializers.CharField(
        max_length=100,
        required=False,
        allow_blank=True,
        allow_null=True,
    )
    pin_code = serializers.CharField(
        max_length=20,
        required=False,
        allow_blank=True,
        allow_null=True,
    )
    country = serializers.CharField(
        max_length=100,
        required=False,
        allow_blank=True,
        allow_null=True,
    )
    dob = serializers.DateField(required=False, allow_null=True)
    experience_years = serializers.IntegerField(
        min_value=0,
        required=False,
    )
    license_number = serializers.CharField(
        max_length=50,
        required=False,
    )
    license_expiry = serializers.DateField(required=False, allow_null=True)
    consultation_fee = serializers.DecimalField(
        max_digits=8,
        decimal_places=2,
        min_value=Decimal("0"),
        required=False,
    )
    bio = serializers.CharField(required=False, allow_blank=True, allow_null=True)
    qualifications = DoctorQualificationInputSerializer(many=True, required=False)
    profile_photo = serializers.ImageField(required=False, allow_null=True)
    remove_profile_photo = serializers.BooleanField(required=False, default=False)

    def validate_email(self, value):
        user = self.context["user"]
        if User.objects.filter(email__iexact=value).exclude(id=user.id).exists():
            raise serializers.ValidationError("A user with this email already exists.")
        return value

    def validate(self, attrs):
        if attrs.get("profile_photo") and attrs.get("remove_profile_photo"):
            raise serializers.ValidationError(
                "Upload a profile photo or remove the existing photo, not both."
            )
        return attrs


class DoctorProfileUpdateAPIView(DoctorPortalAPIView):
    parser_classes = [JSONParser, FormParser, MultiPartParser]

    def patch(self, request):
        doctor = self.get_doctor_profile(request)
        serializer = DoctorProfileUpdateSerializer(
            data=request.data,
            partial=True,
            context={"user": request.user, "doctor": doctor},
        )
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data

        qualifications = data.pop("qualifications", None)
        profile_photo = data.pop("profile_photo", None)
        remove_profile_photo = data.pop("remove_profile_photo", False)
        user_fields = {
            key: data.pop(key)
            for key in ("first_name", "middle_name", "last_name", "email")
            if key in data
        }

        with transaction.atomic():
            for field, value in user_fields.items():
                setattr(request.user, field, value)
            if user_fields:
                request.user.save(update_fields=list(user_fields) + ["updated_at"])

            doctor_services.doctor_update(
                doctor.id,
                profile_picture=profile_photo,
                remove_photo=remove_profile_photo,
                **data,
            )
            if qualifications is not None:
                retained_ids = []
                for qualification_data in qualifications:
                    qualification_id = qualification_data.pop("id", None)
                    if qualification_id:
                        qualification = doctor.fk_qualifications_doctor_profile_doctor_id.get(
                            id=qualification_id
                        )
                        for field, value in qualification_data.items():
                            setattr(qualification, field, value)
                        qualification.save()
                        retained_ids.append(qualification.id)
                    else:
                        qualification = Qualification.objects.create(
                            doctor=doctor,
                            **qualification_data,
                        )
                        retained_ids.append(qualification.id)
                doctor.fk_qualifications_doctor_profile_doctor_id.exclude(
                    id__in=retained_ids
                ).delete()

        return Response(
            {
                "message": "Profile updated.",
                "name": request.user.get_full_name(),
                "email": request.user.email,
            }
        )


class DoctorAppointmentsAPIView(DoctorPortalAPIView):
    def get(self, request):
        doctor = self.get_doctor_profile(request)
        date_from = request.query_params.get("date_from")
        date_to = request.query_params.get("date_to")
        status_name = request.query_params.get("status", "").strip().upper()

        parsed_from = parse_date(date_from) if date_from else None
        parsed_to = parse_date(date_to) if date_to else None
        if (date_from and parsed_from is None) or (date_to and parsed_to is None):
            return Response(
                {"detail": "Dates must use YYYY-MM-DD format."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        if parsed_from and parsed_to and parsed_from > parsed_to:
            return Response(
                {"detail": "date_from must be on or before date_to."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        status_value = None
        if status_name:
            try:
                status_value = AppointmentStatus[status_name].value
            except KeyError:
                return Response(
                    {"detail": "Unknown appointment status."},
                    status=status.HTTP_400_BAD_REQUEST,
                )

        appointments = appointment_services.get_admin_appointments(
            doctor_id=doctor.id,
            status=status_value,
        )
        if parsed_from:
            appointments = appointments.filter(availability__date__gte=parsed_from)
        if parsed_to:
            appointments = appointments.filter(availability__date__lte=parsed_to)

        return Response(appointment_services.appointment_display_data(appointments))


class CompleteDoctorAppointmentAPIView(DoctorPortalAPIView):
    def post(self, request, appointment_id):
        doctor = self.get_doctor_profile(request)
        appointment = get_object_or_404(
            Appointment.objects.select_related("availability"),
            id=appointment_id,
            doctor=doctor,
            is_active=True,
        )

        if appointment.appointment_status == AppointmentStatus.CANCELLED.value:
            return Response(
                {"detail": "Cancelled appointments cannot be completed."},
                status=status.HTTP_409_CONFLICT,
            )
        if appointment.availability.date > timezone.localdate():
            return Response(
                {"detail": "Future appointments cannot be marked complete."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        if appointment.appointment_status != AppointmentStatus.COMPLETED.value:
            appointment_services.update_appointment_status(
                appointment.id,
                AppointmentStatus.COMPLETED.value,
            )

        return Response(
            {"id": appointment.id, "status": "COMPLETED"},
            status=status.HTTP_200_OK,
        )


class AvailabilityInputSerializer(serializers.Serializer):
    date = serializers.DateField()
    start_time = serializers.TimeField(required=False, allow_null=True)
    end_time = serializers.TimeField(required=False, allow_null=True)
    duration_minutes = serializers.IntegerField(min_value=1, default=30)
    is_leave = serializers.BooleanField(default=False)
    is_available = serializers.BooleanField(default=True)

    def validate(self, attrs):
        if attrs["is_leave"]:
            attrs["start_time"] = None
            attrs["end_time"] = None
            attrs["is_available"] = False
            return attrs

        start_time = attrs.get("start_time")
        end_time = attrs.get("end_time")
        if start_time is None or end_time is None or start_time >= end_time:
            raise serializers.ValidationError(
                "Start time must be before end time."
            )

        duration = attrs["duration_minutes"]
        if duration not in (15, 30, 45, 60):
            raise serializers.ValidationError(
                {"duration_minutes": "Choose a 15, 30, 45, or 60 minute slot."}
            )

        start = datetime.combine(attrs["date"], start_time)
        end = datetime.combine(attrs["date"], end_time)
        if int((end - start).total_seconds() // 60) % duration:
            raise serializers.ValidationError(
                {"duration_minutes": "The time range must divide evenly by the slot duration."}
            )

        return attrs


class DoctorAvailabilityListCreateAPIView(DoctorPortalAPIView):
    def get(self, request):
        doctor = self.get_doctor_profile(request)
        date_value = request.query_params.get("date")
        selected_date = parse_date(date_value) if date_value else None
        if date_value and selected_date is None:
            return Response(
                {"detail": "Date must use YYYY-MM-DD format."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        slots = availability_services.get_availability_slots(
            doctor_id=doctor.id,
            date=selected_date,
        )
        return Response(availability_services.availability_display_data(slots))

    def post(self, request):
        doctor = self.get_doctor_profile(request)
        serializer = AvailabilityInputSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data

        try:
            with transaction.atomic():
                if data["is_leave"]:
                    if Appointment.objects.filter(
                        doctor=doctor,
                        availability__date=data["date"],
                        is_active=True,
                    ).exists():
                        raise serializers.ValidationError(
                            "A day off cannot be added while appointments are booked."
                        )

                    leave_exists = Availability.objects.filter(
                        doctor=doctor,
                        date=data["date"],
                        is_leave=True,
                        is_active=True,
                    ).exists()
                    if leave_exists:
                        raise serializers.ValidationError(
                            {"date": "A day off already exists for this date."}
                        )

                    Availability.objects.filter(
                        doctor=doctor,
                        date=data["date"],
                        is_active=True,
                        is_leave=False,
                        is_available=True,
                    ).update(is_available=False)
                    availability_services.toggle_doctor_leave(
                        doctor,
                        data["date"],
                    )
                    slot = Availability.objects.get(
                        doctor=doctor,
                        date=data["date"],
                        is_leave=True,
                        is_active=True,
                    )
                    created_slots = [slot]
                else:
                    if Availability.objects.filter(
                        doctor=doctor,
                        date=data["date"],
                        is_active=True,
                        is_leave=True,
                    ).exists():
                        raise serializers.ValidationError(
                            {"date": "Remove the day off before adding availability."}
                        )

                    current = datetime.combine(data["date"], data["start_time"])
                    end = datetime.combine(data["date"], data["end_time"])
                    step_seconds = data["duration_minutes"] * 60
                    created_slots = []
                    while current < end:
                        next_start = current
                        current = current.replace() + timezone.timedelta(
                            seconds=step_seconds
                        )
                        slot = availability_services.create_availability(
                            doctor=doctor,
                            date=data["date"],
                            start_time=next_start.time(),
                            end_time=current.time(),
                        )
                        if not data["is_available"]:
                            slot.is_available = False
                            slot.save(update_fields=["is_available", "updated_at"])
                        created_slots.append(slot)
        except DjangoValidationError as exc:
            raise serializers.ValidationError(exc.messages) from exc

        return Response(
            {"results": availability_services.availability_display_data(created_slots)},
            status=status.HTTP_201_CREATED,
        )


class DoctorAvailabilityDetailAPIView(DoctorPortalAPIView):
    def patch(self, request, availability_id):
        doctor = self.get_doctor_profile(request)
        slot = get_object_or_404(
            Availability,
            id=availability_id,
            doctor=doctor,
            is_active=True,
        )
        if slot.is_leave:
            return Response(
                {"detail": "Day-off entries cannot be edited as time slots."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        serializer = AvailabilityInputSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        if data["is_leave"]:
            return Response(
                {"detail": "Use the day-off action to mark a full day off."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        try:
            slot = availability_services.update_availability_slot(
                availability_id=slot.id,
                date=data["date"],
                start_time=data["start_time"],
                end_time=data["end_time"],
                is_available=data["is_available"],
            )
        except DjangoValidationError as exc:
            raise serializers.ValidationError(exc.messages) from exc

        return Response(
            {"results": availability_services.availability_display_data([slot])}
        )

    def delete(self, request, availability_id):
        doctor = self.get_doctor_profile(request)
        slot = get_object_or_404(
            Availability,
            id=availability_id,
            doctor=doctor,
            is_active=True,
        )
        try:
            availability_services.delete_availability_slot(slot.id)
        except DjangoValidationError as exc:
            raise serializers.ValidationError(exc.messages) from exc
        return Response(status=status.HTTP_204_NO_CONTENT)


class PrescriptionItemInputSerializer(serializers.Serializer):
    medicine_id = serializers.UUIDField()
    quantity = serializers.IntegerField(min_value=1, default=1)
    dosage = serializers.CharField(max_length=255)
    duration = serializers.CharField(max_length=100)
    notes = serializers.CharField(required=False, allow_blank=True)


class DoctorPrescriptionCreateSerializer(serializers.Serializer):
    appointment_id = serializers.UUIDField()
    valid_until = serializers.DateField()
    diagnosis = serializers.CharField(required=False, allow_blank=True)
    advice = serializers.CharField(required=False, allow_blank=True)
    items = PrescriptionItemInputSerializer(many=True)

    def validate_valid_until(self, value):
        if value < timezone.localdate():
            raise serializers.ValidationError("Validity date cannot be in the past.")
        return value

    def validate(self, attrs):
        if not attrs["items"] and not (
            attrs.get("diagnosis", "").strip() or attrs.get("advice", "").strip()
        ):
            raise serializers.ValidationError(
                "Add a medicine, diagnosis, or advice before saving."
            )
        return attrs


def _prescription_notes(data):
    sections = []
    diagnosis = data.get("diagnosis", "").strip()
    advice = data.get("advice", "").strip()
    if diagnosis:
        sections.append(f"Diagnosis: {diagnosis}")
    if advice:
        sections.append(f"Advice: {advice}")
    return "\n\n".join(sections)


def _prescription_medicines(data, allowed_inactive_ids=()):
    medicine_ids = {item["medicine_id"] for item in data["items"]}
    queryset = Medicine.objects.filter(id__in=medicine_ids)
    allowed_inactive_ids = set(allowed_inactive_ids)
    if allowed_inactive_ids:
        queryset = queryset.filter(
            Q(is_active=True) | Q(id__in=allowed_inactive_ids)
        )
    else:
        queryset = queryset.filter(is_active=True)
    medicines_by_id = {medicine.id: medicine for medicine in queryset}
    if len(medicines_by_id) != len(medicine_ids):
        raise serializers.ValidationError(
            {"items": "One or more selected medicines are no longer available."}
        )
    return medicines_by_id


def _split_prescription_notes(notes):
    diagnosis = []
    advice = []
    for section in (notes or "").split("\n\n"):
        if section.startswith("Diagnosis: "):
            diagnosis.append(section[len("Diagnosis: "):])
        elif section.startswith("Advice: "):
            advice.append(section[len("Advice: "):])
        elif section:
            advice.append(section)
    return {
        "diagnosis": "\n\n".join(diagnosis),
        "advice": "\n\n".join(advice),
    }


class DoctorPrescriptionCreateAPIView(DoctorPortalAPIView):
    def post(self, request):
        doctor = self.get_doctor_profile(request)
        serializer = DoctorPrescriptionCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data

        medicines_by_id = _prescription_medicines(data)
        notes = _prescription_notes(data)

        with transaction.atomic():
            appointment = get_object_or_404(
                Appointment.objects.select_for_update(),
                id=data["appointment_id"],
                doctor=doctor,
                is_active=True,
            )
            if appointment.appointment_status == AppointmentStatus.CANCELLED.value:
                raise serializers.ValidationError(
                    {"appointment_id": "Cancelled appointments cannot receive prescriptions."}
                )
            if Prescription.objects.filter(appointment=appointment).exists():
                return Response(
                    {"detail": "A prescription already exists for this appointment."},
                    status=status.HTTP_409_CONFLICT,
                )

            prescription = Prescription.objects.create(
                appointment=appointment,
                doctor=doctor,
                patient=appointment.patient,
                notes=notes,
                valid_until=data["valid_until"],
            )
            PrescriptionItem.objects.bulk_create(
                [
                    PrescriptionItem(
                        prescription=prescription,
                        medicine=medicines_by_id[item["medicine_id"]],
                        quantity=item["quantity"],
                        dosage=item["dosage"],
                        duration=item["duration"],
                        notes=item.get("notes", ""),
                    )
                    for item in data["items"]
                ]
            )

        return Response(
            {"id": prescription.id, "message": "Prescription saved."},
            status=status.HTTP_201_CREATED,
        )


class DoctorPrescriptionReviewListAPIView(DoctorPortalAPIView):
    def get(self, request):
        doctor = self.get_doctor_profile(request)
        authorised_patient_ids = Appointment.objects.filter(
            doctor=doctor,
            is_active=True,
        ).values_list("patient_id", flat=True)
        uploads = PrescriptionUpload.objects.filter(
            Q(patient_id__in=authorised_patient_ids) | Q(doctor=doctor),
            is_active=True,
        ).select_related("patient__patient").prefetch_related(
            "ocr_job",
            "ocr_items",
        ).order_by("-uploaded_at")
        results = []
        for upload in uploads:
            job = getattr(upload, "ocr_job", None)
            results.append({
                "id": str(upload.id),
                "patient_id": str(upload.patient_id),
                "patient_name": upload.patient.patient.get_full_name(),
                "status": upload.status,
                "uploaded_at": upload.uploaded_at,
                "ocr_status": job.status if job else "NOT_STARTED",
                "ocr_error": job.error_code if job else "",
                "item_count": upload.ocr_items.count(),
            })
        return Response({"results": results})


class DoctorPrescriptionReviewDetailAPIView(DoctorPortalAPIView):
    def patch(self, request, upload_id):
        doctor = self.get_doctor_profile(request)
        upload = self._authorised_upload(doctor, upload_id)
        item_id = request.data.get("item_id")
        corrected = request.data.get("corrected")
        if not item_id or not isinstance(corrected, dict):
            return Response(
                {"detail": "item_id and corrected JSON are required."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        item = get_object_or_404(PrescriptionOCRItem, pk=item_id, upload=upload)
        before = {"extracted": item.extracted, "corrected": item.corrected}
        item.corrected = corrected
        item.review_state = "CORRECTED"
        item.save(update_fields=["corrected", "review_state", "updated_at"])
        PrescriptionOCRAudit.objects.create(
            upload=upload,
            actor=request.user,
            item=item,
            action="CORRECT",
            before=before,
            after={"extracted": item.extracted, "corrected": corrected},
        )
        return Response({
            "id": str(item.id),
            "corrected": item.corrected,
            "review_state": item.review_state,
        })

    def get(self, request, upload_id):
        doctor = self.get_doctor_profile(request)
        upload = self._authorised_upload(doctor, upload_id)
        job = getattr(upload, "ocr_job", None)
        if (
            job is not None
            and job.status == PrescriptionOCRJob.Status.QUEUED
        ):
            job = process_prescription(upload, job)
        items = []
        for item in upload.ocr_items.select_related("medicine").prefetch_related("fields"):
            items.append({
                "id": str(item.id),
                "source_page": item.source_page,
                "original_text": item.original_text,
                "extracted": item.extracted,
                "alternatives": item.alternatives,
                "confidence": item.confidence,
                "review_state": item.review_state,
                "corrected": item.corrected,
                "medicine_id": str(item.medicine_id) if item.medicine_id else None,
                "fields": [
                    {
                        "id": str(field.id),
                        "field_name": field.field_name,
                        "original_text": field.original_text,
                        "normalized_value": field.normalized_value,
                        "confidence": field.confidence,
                        "bounding_box": field.bounding_box,
                        "source_page": field.source_page,
                        "model_identifier": field.model_identifier,
                        "model_version": field.model_version,
                        "alternatives": field.alternatives,
                        "review_state": field.review_state,
                        "corrected_value": field.corrected_value,
                    }
                    for field in item.fields.all()
                ],
            })
        audit = [
            {
                "id": str(record.id),
                "action": record.action,
                "created_at": record.created_at,
                "before": record.before,
                "after": record.after,
            }
            for record in upload.ocr_audit.select_related("actor").all()[:50]
        ]
        return Response({
            "id": str(upload.id),
            "patient_name": upload.patient.patient.get_full_name(),
            "status": upload.status,
            "uploaded_at": upload.uploaded_at,
            "ocr_status": job.status if job else "NOT_STARTED",
            "ocr_error": job.error_code if job else "",
            "items": items,
            "audit": audit,
        })

    @staticmethod
    def _authorised_upload(doctor, upload_id):
        return get_object_or_404(
            PrescriptionUpload.objects.filter(
                Q(patient_id__in=Appointment.objects.filter(
                    doctor=doctor,
                    is_active=True,
                ).values("patient_id")) | Q(doctor=doctor),
                is_active=True,
            ).select_related("patient__patient"),
            pk=upload_id,
        )


class DoctorPrescriptionReviewOriginalAPIView(DoctorPortalAPIView):
    def get(self, request, upload_id):
        doctor = self.get_doctor_profile(request)
        upload = DoctorPrescriptionReviewDetailAPIView._authorised_upload(doctor, upload_id)
        extension = Path(upload.file.name).suffix.lower()
        content_types = {
            ".pdf": "application/pdf",
            ".jpg": "image/jpeg",
            ".jpeg": "image/jpeg",
            ".png": "image/png",
        }
        content_type = content_types.get(extension)
        if not content_type:
            return Response(
                {"detail": "Prescription file type is not supported."},
                status=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
            )
        response = FileResponse(
            upload.file.open("rb"),
            content_type=content_type,
        )
        response["Content-Disposition"] = f'inline; filename="prescription-{upload.id}{extension}"'
        response["Cache-Control"] = "private, no-store"
        return response


class DoctorPrescriptionReviewVerifyAPIView(DoctorPortalAPIView):
    def post(self, request, upload_id, action):
        doctor = self.get_doctor_profile(request)
        if action not in ("verify", "reject"):
            return Response(
                {"detail": "Choose verify or reject."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        upload = DoctorPrescriptionReviewDetailAPIView._authorised_upload(doctor, upload_id)
        if action == "reject":
            upload.status = PrescriptionUpload.Status.REJECTED
            upload.doctor = doctor
            upload.save(update_fields=["status", "doctor", "updated_at"])
            PrescriptionOCRAudit.objects.create(
                upload=upload,
                actor=request.user,
                action="REJECT",
                before={"status": PrescriptionUpload.Status.PENDING},
                after={"status": upload.status},
            )
            return Response({"id": str(upload.id), "status": upload.status})

        completed_relationship = Appointment.objects.filter(
            patient=upload.patient,
            doctor=doctor,
            is_active=True,
            appointment_status=AppointmentStatus.COMPLETED.value,
        ).exists()
        if not completed_relationship:
            return Response(
                {"detail": "Verification requires a completed patient appointment."},
                status=status.HTTP_409_CONFLICT,
            )
        job = getattr(upload, "ocr_job", None)
        if job is None or job.status != PrescriptionOCRJob.Status.SUCCEEDED:
            return Response(
                {"detail": "Recognition must complete successfully before verification."},
                status=status.HTTP_409_CONFLICT,
            )
        critical_fields = ("medicine_name", "strength", "dose", "frequency", "duration")
        unresolved = []
        items = list(upload.ocr_items.all())
        if not items:
            unresolved.append({"item_id": None, "missing_fields": ["recognised_medicine"]})
        for item in items:
            extracted = item.corrected or item.extracted
            missing = [
                field for field in critical_fields
                if extracted.get(field) in (None, "", [], {})
            ]
            if missing or item.review_state in (
                "UNRESOLVED",
                "LOW_CONFIDENCE",
                "REVIEW_REQUIRED",
            ):
                unresolved.append({
                    "item_id": str(item.id),
                    "missing_fields": missing,
                    "review_state": item.review_state,
                })
        if unresolved:
            return Response(
                {
                    "detail": "Unresolved critical fields must be corrected before verification.",
                    "unresolved_items": unresolved,
                },
                status=status.HTTP_409_CONFLICT,
            )
        upload.status = PrescriptionUpload.Status.APPROVED
        upload.doctor = doctor
        upload.save(update_fields=["status", "doctor", "updated_at"])
        for item in items:
            item.review_state = "VERIFIED"
            item.save(update_fields=["review_state", "updated_at"])
        PrescriptionOCRAudit.objects.create(
            upload=upload,
            actor=request.user,
            action="VERIFY",
            before={"status": PrescriptionUpload.Status.PENDING},
            after={"status": upload.status},
        )
        return Response({"id": str(upload.id), "status": upload.status})


class DoctorAppointmentPrescriptionAPIView(DoctorPortalAPIView):
    def get(self, request, appointment_id):
        doctor = self.get_doctor_profile(request)
        appointment = get_object_or_404(
            Appointment,
            id=appointment_id,
            doctor=doctor,
            is_active=True,
        )
        prescription = Prescription.objects.filter(
            appointment=appointment,
            doctor=doctor,
        ).first()
        if not prescription:
            return Response({"exists": False})

        notes = _split_prescription_notes(prescription.notes)
        items = prescription.fk_prescription_prescriptionitems_prescription_id.select_related(
            "medicine",
        ).order_by("created_at", "id")
        return Response({
            "exists": True,
            "id": str(prescription.id),
            "valid_until": (
                prescription.valid_until.isoformat()
                if prescription.valid_until
                else ""
            ),
            **notes,
            "items": [{
                "medicine_id": str(item.medicine_id),
                "name": item.medicine.name,
                "dosage_strength": item.medicine.dosage_strength or "",
                "quantity": item.quantity,
                "dosage": item.dosage or "",
                "duration": item.duration or "",
                "notes": item.notes or "",
            } for item in items],
        })

    def put(self, request, appointment_id):
        doctor = self.get_doctor_profile(request)
        serializer = DoctorPrescriptionCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data

        with transaction.atomic():
            appointment = get_object_or_404(
                Appointment.objects.select_for_update(),
                id=appointment_id,
                doctor=doctor,
                is_active=True,
            )
            if appointment.appointment_status == AppointmentStatus.CANCELLED.value:
                raise serializers.ValidationError(
                    {"appointment_id": "Cancelled appointments cannot receive prescriptions."}
                )
            prescription = get_object_or_404(
                Prescription.objects.select_for_update(),
                appointment=appointment,
                doctor=doctor,
            )
            existing_medicine_ids = prescription.fk_prescription_prescriptionitems_prescription_id.values_list(
                "medicine_id",
                flat=True,
            )
            medicines_by_id = _prescription_medicines(
                data,
                allowed_inactive_ids=existing_medicine_ids,
            )
            prescription.notes = _prescription_notes(data)
            prescription.valid_until = data["valid_until"]
            prescription.save(update_fields=["notes", "valid_until"])

            PrescriptionItem.objects.filter(prescription=prescription).delete()
            PrescriptionItem.objects.bulk_create([
                PrescriptionItem(
                    prescription=prescription,
                    medicine=medicines_by_id[item["medicine_id"]],
                    quantity=item["quantity"],
                    dosage=item["dosage"],
                    duration=item["duration"],
                    notes=item.get("notes", ""),
                )
                for item in data["items"]
            ])

        return Response({"id": prescription.id, "message": "Prescription updated."})


class DoctorEarningsAPIView(DoctorPortalAPIView):
    def get(self, request):
        doctor = self.get_doctor_profile(request)
        payments = Payment.objects.filter(
            invoice__appointment__doctor=doctor,
        ).select_related(
            "invoice",
            "invoice__appointment",
            "invoice__appointment__patient__patient",
        )

        date_from_value = request.query_params.get("date_from")
        date_to_value = request.query_params.get("date_to")
        date_from = parse_date(date_from_value) if date_from_value else None
        date_to = parse_date(date_to_value) if date_to_value else None
        if (date_from_value and date_from is None) or (date_to_value and date_to is None):
            return Response(
                {"detail": "Dates must use YYYY-MM-DD format."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        if date_from and date_to and date_from > date_to:
            return Response(
                {"detail": "date_from must be on or before date_to."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        if date_from:
            payments = payments.filter(created_at__date__gte=date_from)
        if date_to:
            payments = payments.filter(created_at__date__lte=date_to)

        status_name = request.query_params.get("status", "").strip().upper()
        if status_name and status_name != "ALL":
            try:
                payments = payments.filter(status=PaymentStatus[status_name].value)
            except KeyError:
                return Response(
                    {"detail": "Unknown payment status."},
                    status=status.HTTP_400_BAD_REQUEST,
                )

        search = request.query_params.get("search", "").strip()
        if search:
            payments = payments.filter(
                invoice__appointment__patient__patient__first_name__icontains=search
            ) | payments.filter(
                invoice__appointment__patient__patient__last_name__icontains=search
            ) | payments.filter(
                invoice__appointment__patient__patient__email__icontains=search
            )
        payments = payments.distinct().order_by("-created_at")

        today = timezone.localdate()
        summary_payments = payments.order_by()
        total_paid = summary_payments.filter(
            status=PaymentStatus.SUCCESS.value,
        ).aggregate(total=Sum("amount"))["total"] or Decimal("0.00")
        month_paid = summary_payments.filter(
            status=PaymentStatus.SUCCESS.value,
            created_at__year=today.year,
            created_at__month=today.month,
        ).aggregate(total=Sum("amount"))["total"] or Decimal("0.00")
        today_paid = summary_payments.filter(
            status=PaymentStatus.SUCCESS.value,
            created_at__date=today,
        ).aggregate(total=Sum("amount"))["total"] or Decimal("0.00")
        pending_total = summary_payments.filter(
            status=PaymentStatus.PENDING.value,
        ).aggregate(total=Sum("amount"))["total"] or Decimal("0.00")

        transactions = []
        monthly_totals = {}
        for payment in payments:
            appointment = payment.invoice.appointment
            patient = appointment.patient.patient
            method_name = PaymentMethod(payment.payment_method).name
            payment_status = PaymentStatus(payment.status).name
            local_created_at = timezone.localtime(payment.created_at)
            amount = Decimal(payment.amount)
            transaction_data = {
                "id": str(payment.id),
                "patient": patient.get_full_name(),
                "appointment_id": str(appointment.id),
                "date": local_created_at.date().isoformat(),
                "method": method_name.replace("_", " ").title(),
                "amount": str(amount),
                "status": payment_status,
            }
            transactions.append(transaction_data)
            if payment.status == PaymentStatus.SUCCESS.value:
                month_key = (local_created_at.year, local_created_at.month)
                monthly_totals[month_key] = (
                    monthly_totals.get(month_key, Decimal("0.00")) + amount
                )

        return Response(
            {
                "summary": {
                    "total_paid": str(total_paid),
                    "month_paid": str(month_paid),
                    "today_paid": str(today_paid),
                    "pending_total": str(pending_total),
                },
                "transactions": transactions,
                "monthly_totals": [
                    {
                        "year": year,
                        "month": month,
                        "amount": str(amount),
                    }
                    for (year, month), amount in sorted(monthly_totals.items())
                ],
            }
        )
