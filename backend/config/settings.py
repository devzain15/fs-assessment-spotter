"""Django settings.

The app is stateless — it has no database. Everything it serves is derived
from third-party routing and weather APIs and cached in memory.
"""

import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
FRONTEND_DIST = BASE_DIR.parent / "frontend" / "dist"

DEBUG = os.environ.get("DJANGO_DEBUG", "true").lower() == "true"
SECRET_KEY = os.environ.get("DJANGO_SECRET_KEY", "dev-only-insecure-key")
ALLOWED_HOSTS = os.environ.get("DJANGO_ALLOWED_HOSTS", "*").split(",")

INSTALLED_APPS = [
    "rest_framework",
    "planner",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "django.middleware.gzip.GZipMiddleware",
    "django.middleware.common.CommonMiddleware",
]

ROOT_URLCONF = "config.urls"
WSGI_APPLICATION = "config.wsgi.application"

DATABASES = {}
CACHES = {"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}}

USE_TZ = True
TIME_ZONE = "UTC"

# In production Django also serves the built React app (see the Dockerfile).
STATIC_URL = "static/"
WHITENOISE_ROOT = FRONTEND_DIST if FRONTEND_DIST.exists() else None
WHITENOISE_INDEX_FILE = True

REST_FRAMEWORK = {
    "DEFAULT_RENDERER_CLASSES": ["rest_framework.renderers.JSONRenderer"],
    "DEFAULT_PARSER_CLASSES": ["rest_framework.parsers.JSONParser"],
    "DEFAULT_AUTHENTICATION_CLASSES": [],
    "DEFAULT_PERMISSION_CLASSES": [],
    "UNAUTHENTICATED_USER": None,
}

# Third-party services (all usable without an API key).
VALHALLA_URL = os.environ.get("VALHALLA_URL", "https://valhalla1.openstreetmap.de")
OSRM_URL = os.environ.get("OSRM_URL", "https://router.project-osrm.org")
OPEN_METEO_URL = os.environ.get("OPEN_METEO_URL", "https://api.open-meteo.com/v1/forecast")
MET_NORWAY_URL = os.environ.get(
    "MET_NORWAY_URL", "https://api.met.no/weatherapi/locationforecast/2.0/compact"
)
PHOTON_URL = os.environ.get("PHOTON_URL", "https://photon.komoot.io/api")
UPSTREAM_TIMEOUT = float(os.environ.get("UPSTREAM_TIMEOUT", "25"))

# Forecast locations looked up per plan. Open-Meteo's free tier allows about
# 600 per minute per IP address, and the fallback source takes one request per
# location, so plans are kept well below that. Raise these on a paid plan.
WEATHER_MAX_CHECKPOINT_LOCATIONS = int(os.environ.get("WEATHER_MAX_CHECKPOINT_LOCATIONS", "100"))
HEATMAP_MAX_POINTS = int(os.environ.get("HEATMAP_MAX_POINTS", "110"))

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "handlers": {"console": {"class": "logging.StreamHandler"}},
    "root": {"handlers": ["console"], "level": "INFO"},
}
