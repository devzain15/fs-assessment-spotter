"""Domain errors, mapped to HTTP responses in ``views.py``."""


class PlannerError(Exception):
    status_code = 500


class UpstreamError(PlannerError):
    """A third-party API (routing, weather, geocoding) failed or timed out."""

    status_code = 502


class NoRouteError(PlannerError):
    """No drivable route exists between the two places."""

    status_code = 422
