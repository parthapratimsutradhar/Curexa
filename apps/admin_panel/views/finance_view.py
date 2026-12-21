from django.contrib import messages
from django.db.models import Exists, OuterRef, Prefetch, Sum, Q
from django.shortcuts import get_object_or_404, redirect, render
from django.views import View

from apps.core.constants.default_values import (
    OrderStatus,
    PaymentStatus,
)
from apps.core.utilities.decorators import admin_required
from apps.orders.models import Invoice, Order, OrderItem, OrderStatusHistory, Payment


def finance_summary():
    return {
        "order_count": Order.objects.filter(is_active=True).count(),
        "invoice_count": Invoice.objects.filter(is_active=True).count(),
        "payment_count": Payment.objects.filter(is_active=True).count(),
        "paid_revenue": Invoice.objects.filter(
            is_active=True,
            is_paid=True,
        ).aggregate(total=Sum("total_amount"))["total"] or 0,
    }


@admin_required(login_url="/admin/login/")
class FinanceOrdersView(View):
    def get(self, request):
        search = (request.GET.get("search") or "").strip()
        status = request.GET.get("status") or ""
        orders = (
            Order.objects
            .select_related("patient__patient")
            .prefetch_related(
                Prefetch(
                    "fk_order_items_order_order_id",
                    queryset=OrderItem.objects.select_related("medicine"),
                )
            )
            .filter(is_active=True)
            .annotate(
                is_refund_requested=Exists(
                    OrderStatusHistory.objects.filter(
                        order_id=OuterRef("pk"),
                        status=OrderStatus.CANCELLED.value,
                        note__icontains="refund is handled by support",
                    )
                )
            )
            .order_by("-order_date")
        )
        if search:
            orders = orders.filter(
                Q(patient__patient__first_name__icontains=search)
                | Q(patient__patient__last_name__icontains=search)
                | Q(patient__patient__email__icontains=search)
            )
        if status:
            if status == "refund_requested":
                orders = orders.filter(is_refund_requested=True)
            else:
                orders = orders.filter(order_status=status)

        context = finance_summary()
        context.update({
            "orders": orders,
            "order_statuses": [
                *((item.value, item.name.replace("_", " ").title()) for item in OrderStatus),
                ("refund_requested", "Refund requested"),
            ],
            "search": search,
            "selected_status": status,
        })
        return render(request, "admin/finance/orders.html", context)

    def post(self, request, pk):
        order = get_object_or_404(Order, id=pk)
        try:
            status_value = int(request.POST.get("order_status") or 0)
        except (TypeError, ValueError):
            messages.error(request, "Invalid order status.")
            return redirect("finance_orders")
        valid_statuses = {item.value for item in OrderStatus}
        if status_value not in valid_statuses:
            messages.error(request, "Invalid order status.")
            return redirect("finance_orders")
        order.order_status = status_value
        order.save(update_fields=["order_status", "updated_at"])
        messages.success(request, "Order status updated.")
        return redirect("finance_orders")


@admin_required(login_url="/admin/login/")
class FinancePaymentsView(View):
    def get(self, request):
        search = (request.GET.get("search") or "").strip()
        status = request.GET.get("status") or ""
        payments = (
            Payment.objects
            .select_related("invoice", "invoice__patient__patient")
            .filter(is_active=True)
            .order_by("-created_at")
        )
        if search:
            payments = payments.filter(
                Q(transaction_id__icontains=search)
                | Q(invoice__invoice_number__icontains=search)
            )
        if status:
            payments = payments.filter(status=status)

        context = finance_summary()
        context.update({
            "payments": payments,
            "payment_statuses": [(item.value, item.name.title()) for item in PaymentStatus],
            "search": search,
            "selected_status": status,
        })
        return render(request, "admin/finance/payments.html", context)

    def post(self, request, pk):
        payment = get_object_or_404(Payment, id=pk)
        try:
            status_value = int(request.POST.get("status") or 0)
        except (TypeError, ValueError):
            messages.error(request, "Invalid payment status.")
            return redirect("finance_payments")
        valid_statuses = {item.value for item in PaymentStatus}
        if status_value not in valid_statuses:
            messages.error(request, "Invalid payment status.")
            return redirect("finance_payments")
        payment.status = status_value
        payment.save(update_fields=["status", "updated_at"])
        if status_value == PaymentStatus.SUCCESS.value:
            payment.invoice.is_paid = True
            payment.invoice.save(update_fields=["is_paid", "updated_at"])
        messages.success(request, "Payment status updated.")
        return redirect("finance_payments")


@admin_required(login_url="/admin/login/")
class FinanceInvoicesView(View):
    def get(self, request):
        search = (request.GET.get("search") or "").strip()
        paid = request.GET.get("paid") or ""
        invoices = (
            Invoice.objects
            .select_related("patient__patient", "order", "test_booking", "appointment")
            .prefetch_related("fk_invoice_payments_invoice_id")
            .filter(is_active=True)
            .order_by("-issued_at")
        )
        if search:
            invoices = invoices.filter(
                Q(invoice_number__icontains=search)
                | Q(patient__patient__first_name__icontains=search)
                | Q(patient__patient__last_name__icontains=search)
            )
        if paid == "paid":
            invoices = invoices.filter(is_paid=True)
        elif paid == "unpaid":
            invoices = invoices.filter(is_paid=False)

        context = finance_summary()
        context.update({
            "invoices": invoices,
            "search": search,
            "selected_paid": paid,
        })
        return render(request, "admin/finance/invoices.html", context)

    def post(self, request, pk):
        invoice = get_object_or_404(Invoice, id=pk)
        invoice.is_paid = request.POST.get("is_paid") == "true"
        invoice.save(update_fields=["is_paid", "updated_at"])
        messages.success(request, "Invoice payment status updated.")
        return redirect("finance_invoices")
