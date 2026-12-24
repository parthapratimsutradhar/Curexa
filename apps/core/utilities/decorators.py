from functools import wraps
from django.http import HttpResponseForbidden
from django.shortcuts import redirect
from django.utils.decorators import method_decorator
from apps.core.constants.default_values import Role
from apps.core.utilities.authentication import CookieJWTAuthentication
from rest_framework_simplejwt.exceptions import (
    AuthenticationFailed,
    InvalidToken,
    TokenError,
)


def auth_required(login_url="/login/"):
    """
    Restrict access to logged-in users.
    Supports session authentication and JWT cookie authentication.
    """
    def decorator(view_func):
        @wraps(view_func)
        def _wrapped_view(request, *args, **kwargs):
            if not getattr(request.user, "is_authenticated", False):
                jwt_user = get_user_from_jwt(request)
                if jwt_user:
                    request.user = jwt_user
                else:
                    return redirect(login_url)
            return view_func(request, *args, **kwargs)
        return _wrapped_view
    return _adapt_decorator(decorator)


def anonymous_required(redirect_url="/"):
    """    
    Restrict access to non-logged-in users.
    If a logged-in user tries to access the view, redirect them.    
    """
    def decorator(view_func):
        @wraps(view_func)
        def _wrapped_view(request, *args, **kwargs):
            if not getattr(request.user, "is_authenticated", False):
                jwt_user = get_user_from_jwt(request)
                if jwt_user:
                    request.user = jwt_user

            if getattr(request.user, "is_authenticated", False):
                return redirect(redirect_url)
            return view_func(request, *args, **kwargs)
        return _wrapped_view
    return _adapt_decorator(decorator)


def role_required(*allowed_roles):
    """
    Restrict access based on user role(s).
    """
    def decorator(view_func):
        @wraps(view_func)
        def _wrapped_view(request, *args, **kwargs):
            if not getattr(request.user, "is_authenticated", False):
                jwt_user = get_user_from_jwt(request)
                if jwt_user:
                    request.user = jwt_user

            user_role = getattr(request.user, "role", None)

            if user_role in [r.value for r in allowed_roles]:
                return view_func(request, *args, **kwargs)

            return HttpResponseForbidden("You do not have permission to access this page.")
        return _wrapped_view
    return _adapt_decorator(decorator)


def _adapt_decorator(decorator_func):
    """
    Make a decorator work for both FBV and CBV.
    """
    def wrapper(obj):
        if isinstance(obj, type):  # Class-based view
            obj.dispatch = method_decorator(decorator_func)(obj.dispatch)
            return obj
        return decorator_func(obj)  # Function-based view
    return wrapper


# Specific role-based decorators

def patient_required(view_or_func=None, *, login_url="/login/"):
    decorator = role_required(Role.PATIENT)
    if view_or_func:
        return auth_required(login_url=login_url)(decorator(view_or_func))
    return lambda view: auth_required(login_url=login_url)(decorator(view))


def doctor_required(view_or_func=None, *, login_url="/login/"):
    decorator = role_required(Role.DOCTOR)
    if view_or_func:
        return auth_required(login_url=login_url)(decorator(view_or_func))
    return lambda view: auth_required(login_url=login_url)(decorator(view))


def admin_required(view_or_func=None, *, login_url="/admin/login/"):
    decorator = role_required(Role.ADMIN)
    if view_or_func:
        return auth_required(login_url=login_url)(decorator(view_or_func))
    return lambda view: auth_required(login_url=login_url)(decorator(view))



def get_user_from_jwt(request):
    """
    Tries to authenticate using JWT from cookie or header.
    Returns user object if valid, else None.
    """
    auth = CookieJWTAuthentication()
    try:
        result = auth.authenticate(request)
        if result is None:
            return None  # no token found
        user, _ = result
        return user
    except (AuthenticationFailed, InvalidToken, TokenError):
        return None