import json
from django.http import JsonResponse
from django.shortcuts import render
from django.views.decorators.csrf import ensure_csrf_cookie
from .chatbot_service import diagnose_structured


@ensure_csrf_cookie
def chat_page(request):
    return render(request, "enduser/chatbot/chatbot.html")


def chat_api(request):
    if request.method != "POST":
        return JsonResponse(
            {"detail": "Use POST to request symptom guidance."},
            status=405,
        )

    try:
        data = json.loads(request.body)
    except (json.JSONDecodeError, UnicodeDecodeError):
        return JsonResponse({"detail": "Request body must be valid JSON."}, status=400)

    if not isinstance(data, dict):
        return JsonResponse({"detail": "Request body must be a JSON object."}, status=400)

    message = data.get("message")
    if not isinstance(message, str) or not message.strip():
        return JsonResponse({"detail": "Enter a symptom or question."}, status=400)
    if len(message) > 500:
        return JsonResponse(
            {"detail": "Messages must be 500 characters or fewer."},
            status=400,
        )

    history = data.get("history", [])
    if not isinstance(history, list) or len(history) > 6:
        return JsonResponse(
            {"detail": "History must contain at most 6 previous messages."},
            status=400,
        )
    if any(not isinstance(item, str) or len(item) > 500 for item in history):
        return JsonResponse(
            {"detail": "Each history message must be a string of 500 characters or fewer."},
            status=400,
        )

    history = [item.strip() for item in history if item.strip()]
    return JsonResponse(
        {"reply": diagnose_structured(message.strip(), history=history)}
    )
