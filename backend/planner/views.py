from rest_framework import status
from rest_framework.decorators import api_view
from rest_framework.response import Response

from . import geocoding
from .errors import PlannerError
from .serializers import TripRequestSerializer
from .services import plan_trip

MIN_QUERY_LENGTH = 3


@api_view(["GET"])
def geocode(request):
    """Place suggestions for the origin/destination inputs."""
    query = request.query_params.get("q", "").strip()
    if len(query) < MIN_QUERY_LENGTH:
        return Response([])
    try:
        return Response(geocoding.search(query))
    except PlannerError as exc:
        return Response({"detail": str(exc)}, status=exc.status_code)


@api_view(["POST"])
def plan(request):
    """Plan a trip: three routes with checkpoints, risk, ranking and heatmap."""
    serializer = TripRequestSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
    trip = serializer.validated_data
    try:
        result = plan_trip(
            origin=(trip["origin"]["lat"], trip["origin"]["lon"]),
            destination=(trip["destination"]["lat"], trip["destination"]["lon"]),
            departure=trip["departure"],
            load_lb=trip["load_lb"],
            interval_mi=trip["interval_mi"],
        )
    except PlannerError as exc:
        return Response({"detail": str(exc)}, status=exc.status_code)
    return Response(result, status=status.HTTP_200_OK)
