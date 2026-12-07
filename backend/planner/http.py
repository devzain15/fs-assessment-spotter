"""Shared HTTP session for calls to third-party APIs.

A session reuses connections between requests, and identifies the app with a
descriptive User-Agent — some public services reject library defaults.
"""

import requests

session = requests.Session()
session.headers["User-Agent"] = "weather-aware-truck-routing/1.0"
