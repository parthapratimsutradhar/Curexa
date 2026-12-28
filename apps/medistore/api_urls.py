from uuid import UUID
from pathlib import Path

from apps.medistore import views
from django.urls import path, include
from django.http import FileResponse
from django.shortcuts import get_object_or_404
from django.conf import settings
from rest_framework.routers import DefaultRouter
from rest_framework.views import APIView
from rest_framework.permissions import IsAuthenticated
from apps.core.utilities.permissions import IsPatient
from rest_framework.response import Response
from rest_framework import status
from apps.accounts.services.patient_services import get_patient
from apps.medistore.services import cart_services
from apps.medistore.models.cartitem_model import CartItem
from apps.medistore.models.medicines_model import Medicine
from apps.medistore.models.inventory_model import Inventory
from apps.medistore.models.prescription_upload_model import PrescriptionUpload
from apps.medistore.serializers.prescription_upload_serializers import PrescriptionUploadSerializer
from apps.medistore.models import (
    PrescriptionOCRAudit,
    PrescriptionOCRJob,
    PrescriptionOCRItem,
)
from apps.medistore.services.prescription_recognition_service import process_prescription
from apps.core.constants.default_values import AppointmentStatus, Role
from apps.doctors.models import DoctorProfile
from apps.docbook.models import Appointment

router = DefaultRouter()


class CartAPIView(APIView):
    permission_classes = [IsAuthenticated, IsPatient]

    def get(self, request):
        patient = get_patient(request.user.id)
        return Response(cart_services.get_cart_details(patient))


class CartItemAPIView(APIView):
    permission_classes = [IsAuthenticated, IsPatient]

    def post(self, request):
        patient = get_patient(request.user.id)
        try:
            medicine_id = UUID(str(request.data.get("medicine_id")))
            quantity = int(request.data.get("quantity", 1))
        except (TypeError, ValueError):
            return Response({"detail": "Medicine ID must be a UUID and quantity must be an integer."}, status=status.HTTP_400_BAD_REQUEST)
        if quantity < 1:
            return Response({"detail": "Quantity must be at least 1."}, status=status.HTTP_400_BAD_REQUEST)
        medicine = Medicine.objects.filter(pk=medicine_id, is_active=True).select_related("inventory").first()
        if not medicine:
            return Response({"detail": "Medicine not found."}, status=status.HTTP_404_NOT_FOUND)
        cart = cart_services.get_or_create_cart(patient)
        item = CartItem.objects.filter(cart=cart, medicine=medicine, is_active=True).first()
        try:
            available_quantity = medicine.inventory.quantity
        except Inventory.DoesNotExist:
            return Response({"detail": "This medicine is currently unavailable."}, status=status.HTTP_409_CONFLICT)
        if (item.quantity if item else 0) + quantity > available_quantity:
            return Response({"detail": "Requested quantity exceeds available stock."}, status=status.HTTP_409_CONFLICT)
        cart_services.add_item(patient, medicine, quantity)
        return Response(cart_services.get_cart_details(patient), status=status.HTTP_201_CREATED)

    def patch(self, request, item_id):
        patient = get_patient(request.user.id)
        try:
            quantity = int(request.data.get("quantity", 1))
        except (TypeError, ValueError):
            return Response({"detail": "Quantity must be an integer."}, status=status.HTTP_400_BAD_REQUEST)
        if quantity < 1:
            return Response({"detail": "Quantity must be at least 1."}, status=status.HTTP_400_BAD_REQUEST)
        cart = cart_services.get_or_create_cart(patient)
        item = CartItem.objects.filter(pk=item_id, cart=cart, is_active=True).select_related("medicine", "medicine__inventory").first()
        if not item:
            return Response({"detail": "Cart item not found."}, status=status.HTTP_404_NOT_FOUND)
        try:
            available_quantity = item.medicine.inventory.quantity
        except Inventory.DoesNotExist:
            return Response({"detail": "This medicine is currently unavailable."}, status=status.HTTP_409_CONFLICT)
        if quantity > available_quantity:
            return Response({"detail": "Requested quantity exceeds available stock."}, status=status.HTTP_409_CONFLICT)
        item.quantity = quantity
        item.save(update_fields=["quantity"])
        return Response(cart_services.get_cart_details(patient))

    def delete(self, request, item_id):
        patient = get_patient(request.user.id)
        cart = cart_services.get_or_create_cart(patient)
        item = CartItem.objects.filter(pk=item_id, cart=cart, is_active=True).select_related("medicine").first()
        if not item:
            return Response({"detail": "Cart item not found."}, status=status.HTTP_404_NOT_FOUND)
        cart_services.remove_item(patient, item.medicine)
        return Response(cart_services.get_cart_details(patient))


class PrescriptionUploadListCreateAPIView(APIView):
    permission_classes = [IsAuthenticated, IsPatient]

    def get(self, request):
        patient = get_patient(request.user.id)
        uploads = PrescriptionUpload.objects.filter(patient=patient, is_active=True)
        return Response(PrescriptionUploadSerializer(uploads, many=True).data)

    def post(self, request):
        patient = get_patient(request.user.id)
        serializer = PrescriptionUploadSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        upload = serializer.save(patient=patient)
        return Response(PrescriptionUploadSerializer(upload).data, status=status.HTTP_201_CREATED)


class PrescriptionUploadDetailAPIView(APIView):
    permission_classes = [IsAuthenticated, IsPatient]

    def delete(self, request, upload_id):
        patient = get_patient(request.user.id)
        upload = get_object_or_404(
            PrescriptionUpload,
            pk=upload_id,
            patient=patient,
            is_active=True,
        )
        upload.file.delete(save=False)
        upload.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


class PrescriptionUploadFileAPIView(APIView):
    permission_classes = [IsAuthenticated, IsPatient]
    content_types = {
        ".pdf": "application/pdf",
        ".jpg": "image/jpeg",
        ".jpeg": "image/jpeg",
        ".png": "image/png",
    }

    def get(self, request, upload_id):
        patient = get_patient(request.user.id)
        upload = get_object_or_404(
            PrescriptionUpload,
            pk=upload_id,
            patient=patient,
            is_active=True,
        )
        extension = Path(upload.file.name).suffix.lower()
        content_type = self.content_types.get(extension)
        if not content_type:
            return Response({"detail": "Prescription file type is not supported."}, status=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE)
        response = FileResponse(
            upload.file.open("rb"),
            content_type=content_type,
        )
        response["Content-Disposition"] = f'inline; filename="prescription-{upload.id}{extension}"'
        response["Cache-Control"] = "private, no-store"
        return response


def _upload_for_request(request, upload_id):
    patient = get_patient(request.user.id)
    return get_object_or_404(
        PrescriptionUpload,
        pk=upload_id,
        patient=patient,
        is_active=True,
    )


class PrescriptionOCRProcessAPIView(APIView):
    permission_classes = [IsAuthenticated, IsPatient]

    def post(self, request, upload_id):
        upload = _upload_for_request(request, upload_id)
        job, created = PrescriptionOCRJob.objects.get_or_create(upload=upload)
        if not settings.PRESCRIPTION_OCR_ENABLED:
            job.status = PrescriptionOCRJob.Status.CANCELLED
            job.error_code = "OCR_DISABLED"
            job.save(update_fields=["status", "error_code", "updated_at"])
            return Response({
                "id": str(job.id),
                "status": job.status,
                "attempt": job.attempt,
                "error_code": job.error_code,
            }, status=status.HTTP_202_ACCEPTED)
        if job.status in (PrescriptionOCRJob.Status.PROCESSING, PrescriptionOCRJob.Status.SUCCEEDED):
            return Response({
                "id": str(job.id),
                "status": job.status,
                "attempt": job.attempt,
            }, status=status.HTTP_202_ACCEPTED)
        # No Celery or broker is configured. Process in the request so OCR is
        # completed even when the optional worker command is not running.
        job.status = PrescriptionOCRJob.Status.QUEUED
        job.save(update_fields=["status", "updated_at"])
        job = process_prescription(upload, job)
        return Response({
            "id": str(job.id),
            "status": job.status,
            "attempt": job.attempt,
        }, status=status.HTTP_202_ACCEPTED)


class PrescriptionOCRStatusAPIView(APIView):
    permission_classes = [IsAuthenticated, IsPatient]

    def get(self, request, upload_id):
        upload = _upload_for_request(request, upload_id)
        job = getattr(upload, "ocr_job", None)
        if job is None:
            return Response({"status": "NOT_STARTED", "attempt": 0})
        if (
            settings.PRESCRIPTION_OCR_ENABLED
            and job.status == PrescriptionOCRJob.Status.QUEUED
        ):
            job = process_prescription(upload, job)
        return Response({
            "id": str(job.id),
            "status": job.status,
            "attempt": job.attempt,
            "model_version": job.model_version,
            "started_at": job.started_at,
            "completed_at": job.completed_at,
            "error_code": job.error_code,
            "metadata": job.metadata,
        })


class PrescriptionOCRExtractionAPIView(APIView):
    permission_classes = [IsAuthenticated, IsPatient]

    def get(self, request, upload_id):
        upload = _upload_for_request(request, upload_id)
        items = []
        for item in upload.ocr_items.prefetch_related("fields").all():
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
        return Response({
            "upload_id": str(upload.id),
            "status": upload.ocr_job.status if hasattr(upload, "ocr_job") else "NOT_STARTED",
            "items": items,
            "review_required": settings.PRESCRIPTION_REVIEW_REQUIRED,
        })


class PrescriptionOCRItemUpdateAPIView(APIView):
    permission_classes = [IsAuthenticated, IsPatient]

    def patch(self, request, upload_id, item_id):
        upload = _upload_for_request(request, upload_id)
        item = get_object_or_404(PrescriptionOCRItem, pk=item_id, upload=upload)
        corrected = request.data.get("corrected")
        if not isinstance(corrected, dict):
            return Response(
                {"detail": "A corrected JSON object is required."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        before = {"extracted": item.extracted, "corrected": item.corrected}
        item.corrected = corrected
        item.review_state = "CORRECTED"
        item.save(update_fields=["corrected", "review_state", "updated_at"])
        PrescriptionOCRAudit.objects.create(
            upload=upload,
            actor=request.user,
            action="CORRECT",
            item=item,
            before=before,
            after={"extracted": item.extracted, "corrected": item.corrected},
        )
        return Response({
            "id": str(item.id),
            "extracted": item.extracted,
            "corrected": item.corrected,
            "review_state": item.review_state,
        })


def _doctor_for_request(request):
    if request.user.role != Role.DOCTOR.value:
        return None
    return DoctorProfile.objects.filter(doctor=request.user).first()


class PrescriptionOCRVerifyRejectAPIView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, upload_id):
        doctor = _doctor_for_request(request)
        if doctor is None:
            return Response(
                {"detail": "Only an authorised doctor may verify or reject prescriptions."},
                status=status.HTTP_403_FORBIDDEN,
            )
        upload = get_object_or_404(
            PrescriptionUpload,
            pk=upload_id,
            patient__isnull=False,
            is_active=True,
        )
        relationship_allowed = (
            upload.doctor_id == doctor.id
            if upload.doctor_id
            else Appointment.objects.filter(
                patient=upload.patient,
                doctor=doctor,
                is_active=True,
                appointment_status=AppointmentStatus.COMPLETED.value,
            ).exists()
        )
        if not relationship_allowed:
            return Response(
                {"detail": "The doctor is not authorised for this patient's prescription."},
                status=status.HTTP_403_FORBIDDEN,
            )
        action = request.path.rstrip("/").split("/")[-1].upper()
        if action == "VERIFY":
            job = getattr(upload, "ocr_job", None)
            if job is None or job.status != PrescriptionOCRJob.Status.SUCCEEDED:
                return Response(
                    {"detail": "Recognition must complete successfully before verification."},
                    status=status.HTTP_409_CONFLICT,
                )
            critical_fields = ("medicine_name", "strength", "dose", "frequency", "duration")
            upload_items = list(upload.ocr_items.all())
            unresolved_items = []
            if not upload_items:
                unresolved_items.append({
                    "item_id": None,
                    "missing_fields": ["recognised_medicine"],
                    "review_state": "UNRESOLVED",
                })
            for item in upload_items:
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
                    unresolved_items.append({
                        "item_id": str(item.id),
                        "missing_fields": missing,
                        "review_state": item.review_state,
                    })
            if unresolved_items:
                return Response(
                    {
                        "detail": "Unresolved critical fields must be corrected before verification.",
                        "unresolved_items": unresolved_items,
                    },
                    status=status.HTTP_409_CONFLICT,
                )
            upload.status = PrescriptionUpload.Status.APPROVED
            upload.doctor = doctor
            upload.save(update_fields=["status", "doctor", "updated_at"])
            for item in upload.ocr_items.all():
                item.review_state = "VERIFIED"
                item.save(update_fields=["review_state", "updated_at"])
        else:
            upload.status = PrescriptionUpload.Status.REJECTED
            upload.doctor = doctor
            upload.save(update_fields=["status", "doctor", "updated_at"])
        PrescriptionOCRAudit.objects.create(
            upload=upload,
            actor=request.user,
            action=action,
            before={"status": PrescriptionUpload.Status.PENDING},
            after={"status": upload.status},
        )
        return Response({"id": str(upload.id), "status": upload.status})


urlpatterns = [
    path("medicines/", views.MedicineListAPIView.as_view(), name="medicine-list"),
    path("cart/", CartAPIView.as_view(), name="api-cart"),
    path("cart/items/", CartItemAPIView.as_view(), name="api-cart-items"),
    path("cart/items/<uuid:item_id>/", CartItemAPIView.as_view(), name="api-cart-item"),
    path("prescription-uploads/", PrescriptionUploadListCreateAPIView.as_view(), name="api-prescriptions"),
    path("prescription-uploads/<uuid:upload_id>/", PrescriptionUploadDetailAPIView.as_view(), name="api-prescription-detail"),
    path("prescription-uploads/<uuid:upload_id>/file/", PrescriptionUploadFileAPIView.as_view(), name="api-prescription-file"),
    path("prescriptions/", PrescriptionUploadListCreateAPIView.as_view(), name="api-prescription-recognition-list"),
    path("prescriptions/<uuid:upload_id>/", PrescriptionUploadDetailAPIView.as_view(), name="api-prescription-recognition-detail"),
    path("prescriptions/<uuid:upload_id>/original/", PrescriptionUploadFileAPIView.as_view(), name="api-prescription-recognition-original"),
    path("prescriptions/<uuid:upload_id>/process/", PrescriptionOCRProcessAPIView.as_view(), name="api-prescription-recognition-process"),
    path("prescriptions/<uuid:upload_id>/status/", PrescriptionOCRStatusAPIView.as_view(), name="api-prescription-recognition-status"),
    path("prescriptions/<uuid:upload_id>/extraction/", PrescriptionOCRExtractionAPIView.as_view(), name="api-prescription-recognition-extraction"),
    path("prescriptions/<uuid:upload_id>/items/<uuid:item_id>/", PrescriptionOCRItemUpdateAPIView.as_view(), name="api-prescription-recognition-item"),
    path("prescriptions/<uuid:upload_id>/verify/", PrescriptionOCRVerifyRejectAPIView.as_view(), name="api-prescription-recognition-verify"),
    path("prescriptions/<uuid:upload_id>/reject/", PrescriptionOCRVerifyRejectAPIView.as_view(), name="api-prescription-recognition-reject"),
    path('', include(router.urls)),
]
