from apps.orders import views
from django.urls import path
from apps.orders.views.invoice_view import order_invoice

urlpatterns = [
    # orders
    path('orders/', views.OrderListView.as_view(), name='orders'),
    path('orders/<uuid:pk>/details', views.OrderDetailsView.as_view(), name='order_details'),
    path('orders/checkout/', views.CheckoutOrderAPIView.as_view(), name='order_checkout'),

    # Invoice
    path('orders/<int:pk>/invoice/', order_invoice, name='order_invoice'),
    
    # Payment    
    path("payment/verify-razorpay", views.verify_razorpay_payment, name="verify_razorpay"),


]
    
