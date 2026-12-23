from apps.core.utilities.authentication import get_authenticated_request_user


def authenticated_user_context(request):
    user = get_authenticated_request_user(request)
    return {
        "authenticated_user": (
            user if user is not None else request.user
        ),
    }
