from django.urls import path, include
from rest_framework.routers import DefaultRouter
from rest_framework.views import APIView
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework import status
from rest_framework.pagination import PageNumberPagination
from django.db.models import Q
from apps.accounts.services.patient_services import get_patient
from apps.orders.models import Order
from apps.orders.models.order_item_model import OrderItem
from apps.medistore.services.cart_services import add_item
from apps.medistore.models import Medicine
from apps.core.constants.default_values import OrderStatus

class OrderPagination(PageNumberPagination):
    page_size = 10
    page_size_query_param = "page_size"
    max_page_size = 50


class PatientOrdersAPIView(APIView):
    permission_classes = [IsAuthenticated]
    pagination_class = OrderPagination

    def get(self, request):
        patient = get_patient(request.user.id)
        queryset = Order.objects.filter(patient=patient).prefetch_related("fk_order_items_order_order_id")
        status_filter = request.query_params.get("status")
        search = request.query_params.get("search")
        date_from = request.query_params.get("date_from")
        date_to = request.query_params.get("date_to")
        if status_filter:
            queryset = queryset.filter(order_status=status_filter)
        if search:
            queryset = queryset.filter(
                Q(id__icontains=search) |
                Q(fk_order_items_order_order_id__medicine__name__icontains=search)
            ).distinct()
        if date_from:
            queryset = queryset.filter(order_date__date__gte=date_from)
        if date_to:
            queryset = queryset.filter(order_date__date__lte=date_to)
        paginator = self.pagination_class()
        page = paginator.paginate_queryset(queryset, request)
        data = []
        for order in page:
            items = order.fk_order_items_order_order_id.select_related("medicine")
            data.append({
                "id": order.id,
                "order_date": order.order_date,
                "status": order.order_status,
                "status_name": dict(OrderStatus._value2member_map_).get(order.order_status),
                "items": [{"medicine_id": item.medicine_id, "name": item.medicine.name, "quantity": item.quantity, "unit_price": item.unit_price} for item in items],
            })
        return paginator.get_paginated_response(data)


class PatientOrderDetailAPIView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, pk):
        patient = get_patient(request.user.id)
        order = Order.objects.filter(pk=pk, patient=patient).prefetch_related("fk_order_items_order_order_id").first()
        if not order:
            return Response({"detail": "Order not found."}, status=status.HTTP_404_NOT_FOUND)
        items = order.fk_order_items_order_order_id.select_related("medicine")
        return Response({
            "id": order.id,
            "order_date": order.order_date,
            "status": order.order_status,
            "status_name": dict(OrderStatus._value2member_map_).get(order.order_status),
            "items": [{"medicine_id": item.medicine_id, "name": item.medicine.name, "quantity": item.quantity, "unit_price": item.unit_price} for item in items],
        })


class ReorderAPIView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, pk):
        patient = get_patient(request.user.id)
        order = Order.objects.filter(pk=pk, patient=patient).first()
        if not order:
            return Response({"detail": "Order not found."}, status=status.HTTP_404_NOT_FOUND)
        unavailable = []
        added = []
        for item in order.fk_order_items_order_order_id.select_related("medicine"):
            medicine = item.medicine
            if not medicine.is_active:
                unavailable.append(medicine.name)
                continue
            add_item(patient, medicine, item.quantity)
            added.append(medicine.name)
        return Response({"added": added, "unavailable": unavailable})


class CancelOrderAPIView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, pk):
        patient = get_patient(request.user.id)
        order = Order.objects.filter(pk=pk, patient=patient).first()
        if not order:
            return Response({"detail": "Order not found."}, status=status.HTTP_404_NOT_FOUND)
        if order.order_status != OrderStatus.PROCESSING.value:
            return Response({"detail": "This order can no longer be cancelled."}, status=status.HTTP_409_CONFLICT)
        order.order_status = OrderStatus.CANCELLED.value
        order.save(update_fields=["order_status"])
        return Response({"detail": "Order cancelled."})

router = DefaultRouter()


urlpatterns = [
    path("orders/", PatientOrdersAPIView.as_view(), name="api-patient-orders"),
    path("orders/<int:pk>/", PatientOrderDetailAPIView.as_view(), name="api-patient-order-detail"),
    path("orders/<int:pk>/reorder/", ReorderAPIView.as_view(), name="api-order-reorder"),
    path("orders/<int:pk>/cancel/", CancelOrderAPIView.as_view(), name="api-order-cancel"),
    path('', include(router.urls)),
]
