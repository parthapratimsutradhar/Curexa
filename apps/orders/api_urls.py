from django.urls import include, path, reverse
from rest_framework.routers import DefaultRouter
from rest_framework.views import APIView
from rest_framework.permissions import IsAuthenticated
from apps.core.utilities.permissions import IsPatient
from rest_framework.response import Response
from rest_framework import status
from rest_framework.pagination import PageNumberPagination
from django.db.models import CharField, Prefetch, Q
from django.db.models.functions import Cast
from django.utils.dateparse import parse_date
from decimal import Decimal
from apps.accounts.services.patient_services import get_patient
from apps.orders.models import Invoice, Order, Payment
from apps.orders.models.order_item_model import OrderItem
from apps.core.constants.default_values import OrderStatus, PaymentMethod, PaymentStatus
from apps.orders.services import orders_services

class OrderPagination(PageNumberPagination):
    page_size = 10
    page_size_query_param = "page_size"
    max_page_size = 50


class PatientOrdersAPIView(APIView):
    permission_classes = [IsAuthenticated, IsPatient]
    pagination_class = OrderPagination

    def get(self, request):
        patient = get_patient(request.user.id)
        queryset = Order.objects.filter(patient=patient).select_related(
            "fk_order_invoices_order_id"
        ).prefetch_related(
            Prefetch(
                "fk_order_items_order_order_id",
                queryset=OrderItem.objects.select_related("medicine"),
            )
        ).order_by("-order_date", "-id")
        status_filter = request.query_params.get("status", "").strip()
        search = request.query_params.get("search", "").strip()
        date_from_value = request.query_params.get("date_from", "").strip()
        date_to_value = request.query_params.get("date_to", "").strip()

        if status_filter:
            try:
                status_code = int(status_filter)
            except ValueError:
                return Response({"detail": "Invalid order status."}, status=status.HTTP_400_BAD_REQUEST)
            if status_code not in OrderStatus._value2member_map_:
                return Response({"detail": "Invalid order status."}, status=status.HTTP_400_BAD_REQUEST)
            queryset = queryset.filter(order_status=status_code)

        if search:
            queryset = queryset.annotate(order_id_text=Cast("id", output_field=CharField())).filter(
                Q(order_id_text__icontains=search) |
                Q(fk_order_items_order_order_id__medicine__name__icontains=search)
            ).distinct()

        date_from = parse_date(date_from_value) if date_from_value else None
        date_to = parse_date(date_to_value) if date_to_value else None
        if date_from_value and date_from is None:
            return Response({"detail": "Invalid start date."}, status=status.HTTP_400_BAD_REQUEST)
        if date_to_value and date_to is None:
            return Response({"detail": "Invalid end date."}, status=status.HTTP_400_BAD_REQUEST)
        if date_from and date_to and date_from > date_to:
            return Response({"detail": "Start date must be on or before end date."}, status=status.HTTP_400_BAD_REQUEST)
        if date_from:
            queryset = queryset.filter(order_date__date__gte=date_from)
        if date_to:
            queryset = queryset.filter(order_date__date__lte=date_to)

        paginator = self.pagination_class()
        page = paginator.paginate_queryset(queryset, request)
        data = []
        for order in page:
            items = list(order.fk_order_items_order_order_id.all())
            try:
                invoice = order.fk_order_invoices_order_id
            except Invoice.DoesNotExist:
                invoice = None
            subtotal = sum(
                (item.unit_price * item.quantity for item in items),
                Decimal("0.00"),
            )
            status_member = OrderStatus._value2member_map_.get(order.order_status)
            can_cancel = order.order_status == OrderStatus.PROCESSING.value
            data.append({
                "id": str(order.id),
                "order_date": order.order_date,
                "status": order.order_status,
                "status_name": status_member.name.replace("_", " ").title() if status_member else "Unknown",
                "items": [{
                    "medicine_id": item.medicine_id,
                    "name": item.medicine.name,
                    "quantity": item.quantity,
                    "unit_price": str(item.unit_price),
                } for item in items],
                "item_count": sum(item.quantity for item in items),
                "total_amount": str(invoice.total_amount if invoice else subtotal),
                "payment_status": "paid" if invoice and invoice.is_paid else "pending",
                "detail_url": reverse("order_details", kwargs={"pk": order.id}),
                "cancel_url": reverse("api-order-cancel", kwargs={"pk": order.id}) if can_cancel else None,
            })
        return paginator.get_paginated_response(data)


class PatientOrderDetailAPIView(APIView):
    permission_classes = [IsAuthenticated, IsPatient]

    def get(self, request, pk):
        patient = get_patient(request.user.id)
        order = Order.objects.filter(pk=pk, patient=patient).select_related(
            "fk_order_invoices_order_id",
            "prescription",
            "doctor_prescription__doctor__doctor",
        ).prefetch_related(
            Prefetch(
                "fk_order_items_order_order_id",
                queryset=OrderItem.objects.select_related("medicine"),
            ),
            "status_history",
        ).first()
        if not order:
            return Response({"detail": "Order not found."}, status=status.HTTP_404_NOT_FOUND)

        items = list(order.fk_order_items_order_order_id.all())
        try:
            invoice = order.fk_order_invoices_order_id
        except Invoice.DoesNotExist:
            invoice = None
        subtotal = invoice.subtotal if invoice else sum(
            (item.unit_price * item.quantity for item in items),
            Decimal("0.00"),
        )
        tax_amount = invoice.tax_amount if invoice else Decimal("0.00")
        discount_amount = invoice.discount_amount if invoice else Decimal("0.00")
        total_amount = invoice.total_amount if invoice else subtotal

        payment = Payment.objects.filter(invoice=invoice).first() if invoice else None
        payment_status = PaymentStatus._value2member_map_.get(payment.status) if payment else None
        if payment_status is None:
            payment_status = (
                PaymentStatus.SUCCESS
                if invoice and invoice.is_paid
                else PaymentStatus.PENDING
            )
        payment_method = PaymentMethod._value2member_map_.get(payment.payment_method) if payment else None
        status_member = OrderStatus._value2member_map_.get(order.order_status)

        prescription = order.prescription
        prescription_data = None
        if prescription and prescription.patient_id == patient.id and prescription.is_active:
            prescription_data = {
                "id": str(prescription.id),
                "status": prescription.status,
                "uploaded_at": prescription.uploaded_at,
                "file_url": reverse("api-prescription-file", kwargs={"upload_id": prescription.id}),
            }
        doctor_prescription = order.doctor_prescription
        doctor_prescription_data = None
        if (
            doctor_prescription
            and doctor_prescription.patient_id == patient.id
            and doctor_prescription.is_active
        ):
            doctor_prescription_data = {
                "id": str(doctor_prescription.id),
                "doctor": doctor_prescription.doctor.doctor.get_full_name(),
                "issue_date": doctor_prescription.created_at,
                "valid_until": doctor_prescription.valid_until,
                "detail_url": (
                    reverse("check_prescription")
                    + f"?prescription={doctor_prescription.id}"
                ),
                "pdf_url": reverse(
                    "patient-prescription-pdf",
                    kwargs={"pk": doctor_prescription.id},
                ),
            }

        can_cancel = order.order_status == OrderStatus.PROCESSING.value
        can_reorder = order.order_status in {
            OrderStatus.DELIVERED.value,
            OrderStatus.CANCELLED.value,
        } and bool(items)
        return Response({
            "id": str(order.id),
            "order_date": order.order_date,
            "status": order.order_status,
            "status_name": status_member.name.replace("_", " ").title() if status_member else "Unknown",
            "items": [{
                "medicine_id": str(item.medicine_id),
                "name": item.medicine.name,
                "quantity": item.quantity,
                "unit_price": str(item.unit_price),
                "line_total": str(item.total_price),
                "prescription_required": item.medicine.is_prescription_required,
            } for item in items],
            "subtotal": str(subtotal),
            "tax_amount": str(tax_amount),
            "discount_amount": str(discount_amount),
            "total_amount": str(total_amount),
            "delivery_address": (
                order.delivery_address_snapshot
                or (invoice.billing_address if invoice and invoice.billing_address else None)
            ),
            "delivery_phone": order.delivery_phone_snapshot or None,
            "payment": {
                "status": payment_status.name if payment_status else "UNKNOWN",
                "status_label": payment_status.name.replace("_", " ").title() if payment_status else "Unknown",
                "method": payment_method.name.replace("_", " ").title() if payment_method else None,
                "is_paid": bool(invoice and invoice.is_paid),
            },
            "invoice": {
                "number": invoice.invoice_number,
                "issued_at": invoice.issued_at,
                "url": reverse("order_invoice", kwargs={"pk": order.id}),
            } if invoice else None,
            "prescription": prescription_data,
            "doctor_prescription": doctor_prescription_data,
            "timeline": [{
                "status": history.status,
                "status_name": (
                    OrderStatus._value2member_map_[history.status].name.replace("_", " ").title()
                    if history.status in OrderStatus._value2member_map_
                    else "Unknown"
                ),
                "created_at": history.created_at,
            } for history in order.status_history.all()],
            "can_cancel": can_cancel,
            "cancel_url": reverse("api-order-cancel", kwargs={"pk": order.id}) if can_cancel else None,
            "can_reorder": can_reorder,
            "reorder_url": reverse("api-order-reorder", kwargs={"pk": order.id}) if can_reorder else None,
        })


class ReorderAPIView(APIView):
    permission_classes = [IsAuthenticated, IsPatient]

    def post(self, request, pk):
        patient = get_patient(request.user.id)
        try:
            result = orders_services.reorder_order(pk, patient)
        except orders_services.OrderReorderError as error:
            return Response({"detail": str(error)}, status=status.HTTP_409_CONFLICT)
        if result is None:
            return Response({"detail": "Order not found."}, status=status.HTTP_404_NOT_FOUND)
        return Response(result)


class CancelOrderAPIView(APIView):
    permission_classes = [IsAuthenticated, IsPatient]

    def post(self, request, pk):
        patient = get_patient(request.user.id)
        try:
            result = orders_services.cancel_order(pk, patient)
        except orders_services.OrderCancellationError as error:
            return Response({"detail": str(error)}, status=status.HTTP_409_CONFLICT)
        if result is None:
            return Response({"detail": "Order not found."}, status=status.HTTP_404_NOT_FOUND)
        return Response(result)

router = DefaultRouter()


urlpatterns = [
    path("orders/", PatientOrdersAPIView.as_view(), name="api-patient-orders"),
    path("orders/<uuid:pk>/", PatientOrderDetailAPIView.as_view(), name="api-patient-order-detail"),
    path("orders/<uuid:pk>/reorder/", ReorderAPIView.as_view(), name="api-order-reorder"),
    path("orders/<uuid:pk>/cancel/", CancelOrderAPIView.as_view(), name="api-order-cancel"),
    path('', include(router.urls)),
]
