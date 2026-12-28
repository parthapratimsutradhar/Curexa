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


def _doctor_for_request(request):
    if request.user.role != Role.DOCTOR.value:
        return None
    return DoctorProfile.objects.filter(doctor=request.user).first()


class ManualPrescriptionVerifyRejectAPIView(APIView):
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
            upload.status = PrescriptionUpload.Status.APPROVED
            upload.doctor = doctor
            upload.save(update_fields=["status", "doctor", "updated_at"])
        else:
            upload.status = PrescriptionUpload.Status.REJECTED
            upload.doctor = doctor
            upload.save(update_fields=["status", "doctor", "updated_at"])
        return Response({"id": str(upload.id), "status": upload.status})


urlpatterns = [
    path("medicines/", views.MedicineListAPIView.as_view(), name="medicine-list"),
    path("cart/", CartAPIView.as_view(), name="api-cart"),
    path("cart/items/", CartItemAPIView.as_view(), name="api-cart-items"),
    path("cart/items/<uuid:item_id>/", CartItemAPIView.as_view(), name="api-cart-item"),
    path("prescription-uploads/", PrescriptionUploadListCreateAPIView.as_view(), name="api-prescriptions"),
    path("prescription-uploads/<uuid:upload_id>/", PrescriptionUploadDetailAPIView.as_view(), name="api-prescription-detail"),
    path("prescription-uploads/<uuid:upload_id>/file/", PrescriptionUploadFileAPIView.as_view(), name="api-prescription-file"),
    path("prescriptions/<uuid:upload_id>/verify/", ManualPrescriptionVerifyRejectAPIView.as_view(), name="api-prescription-verify"),
    path("prescriptions/<uuid:upload_id>/reject/", ManualPrescriptionVerifyRejectAPIView.as_view(), name="api-prescription-reject"),
    path('', include(router.urls)),
]
