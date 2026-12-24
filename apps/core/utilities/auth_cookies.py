from django.conf import settings


AUTH_COOKIE_PATH = "/"
AUTH_COOKIE_DOMAIN = None
AUTH_COOKIE_SAMESITE = "Lax"


def set_auth_cookie(response, request, name, value, max_age):
    response.set_cookie(
        name,
        value,
        max_age=max_age,
        httponly=True,
        secure=request.is_secure() or not settings.DEBUG,
        samesite=AUTH_COOKIE_SAMESITE,
        path=AUTH_COOKIE_PATH,
        domain=AUTH_COOKIE_DOMAIN,
    )
    return response


def delete_auth_cookie(response, request, name):
    response.set_cookie(
        name,
        "",
        max_age=0,
        httponly=True,
        secure=request.is_secure() or not settings.DEBUG,
        samesite=AUTH_COOKIE_SAMESITE,
        path=AUTH_COOKIE_PATH,
        domain=AUTH_COOKIE_DOMAIN,
    )
    return response
