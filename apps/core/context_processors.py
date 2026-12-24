from apps.core.utilities.authentication import get_patient_request_user
from django.contrib.auth.models import AnonymousUser


def authenticated_user_context(request):
    return {
        "authenticated_user": get_patient_request_user(request) or AnonymousUser(),
    }
