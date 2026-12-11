from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import AllowAny
from rest_framework.response import Response


@api_view(["GET"])
@permission_classes([AllowAny])  # opts out of the default IsAuthenticated
def health(request):
    """GET /api/health/ — a quick check that the API is up."""
    return Response({"status": "ok"})
