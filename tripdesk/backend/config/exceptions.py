"""Consistent JSON error envelope for every API error.

{"error": {"code": "invalid_transition", "message": "...", "details": {...}}}
"""
from rest_framework.views import exception_handler

from apps.bookings.state import InvalidTransition


def api_exception_handler(exc, context):
    if isinstance(exc, InvalidTransition):
        from rest_framework.response import Response

        return Response({"error": {"code": "invalid_transition", "message": str(exc)}}, status=409)

    response = exception_handler(exc, context)
    if response is None:
        return None
    code = getattr(exc, "default_code", "error")
    detail = response.data
    message = detail.get("detail") if isinstance(detail, dict) and "detail" in detail else "Request failed."
    response.data = {"error": {"code": code, "message": str(message), "details": detail}}
    return response
