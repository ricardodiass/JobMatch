"""Small TestClient helper that follows the browser CSRF bootstrap flow."""

from collections.abc import Mapping
from typing import Any

from fastapi.testclient import TestClient


def post_with_csrf(
    client: TestClient,
    url: str,
    *,
    path: str | None = None,
    data: Mapping[str, Any] | None = None,
    **kwargs: Any,
):
    """Open a page to obtain the cookie, then submit its matching form token."""
    if path is None:
        route = url.split("?", 1)[0]
        path = "/sources" if route.startswith("/sources/") else (
            "/applications" if route.startswith("/applications/") else "/dashboard"
        )
    bootstrap = client.get(path)
    if bootstrap.status_code != 200:
        raise AssertionError(f"CSRF bootstrap page {path} returned HTTP {bootstrap.status_code}")
    token = client.cookies.get("jobmatch_csrf")
    if not token:
        raise AssertionError("The CSRF cookie was not set by the application.")
    payload = dict(data or {})
    payload["csrf_token"] = token
    return client.post(url, data=payload, **kwargs)
