from django.views import View
from django.shortcuts import render, redirect
from django.contrib.auth import login, logout, authenticate
from django.conf import settings
from apps.core.utilities.decorators import admin_required
from apps.core.services.admin import admin_service
from apps.core.constants.default_values import Role
from apps.core.constants.error_message import ErrorMessages
from django.utils.decorators import method_decorator
from django.views.decorators.csrf import csrf_protect


class AdminLoginView(View):    
    def get(self, request):        
        return render(request, 'admin/auth/admin_login.html')

    def post(self, request):
        email = request.POST.get('email')
        password = request.POST.get('password')        
        # Authentication logic here
        user = authenticate(request, email=email, password=password)
        # Check if authentication succeeded
        if user and getattr(user, "role", None) == Role.ADMIN.value:
            login(request, user)
            request.session.set_expiry(
                settings.STAFF_SESSION_IDLE_TIMEOUT_SECONDS
            )
            return redirect('admin_dashboard')                    
        return render(request, 'admin/auth/admin_login.html', {'error_message': ErrorMessages.E00001.value})
    
@admin_required(login_url="/admin/login/")    
class AdminLogoutView(View):
    @method_decorator(csrf_protect)
    def post(self, request):
        logout(request)
        return redirect('admin_login')