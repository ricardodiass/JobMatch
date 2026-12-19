import pytest
from fastapi import FastAPI, Request, UploadFile
from fastapi.testclient import TestClient

from jobmatch.config import Settings
from jobmatch.security import SecurityMiddleware, validate_security_settings


def _app(settings: Settings) -> TestClient:
    app = FastAPI()

    @app.get("/")
    async def home():
        return {"status": "ok"}

    @app.post("/form")
    async def submit_form(request: Request):
        form = await request.form()
        return {"value": form.get("value")}

    @app.post("/upload")
    async def upload_resume(resume: UploadFile, request: Request):
        contents = await resume.read()
        return {
            "filename": resume.filename,
            "size": len(contents),
            "csrf_present": bool(request.state.csrf_token),
        }

    @app.get("/private")
    async def private():
        return {"private": True}

    @app.get("/ready")
    async def ready():
        return {"status": "ready"}

    @app.get("/health")
    async def health():
        return {"status": "ok"}

    return TestClient(SecurityMiddleware(app, settings=settings))


def test_get_sets_csrf_cookie_and_form_post_requires_matching_token() -> None:
    client = _app(Settings(app_env="development"))

    page = client.get("/")
    token = client.cookies.get("jobmatch_csrf")
    assert page.status_code == 200
    assert token
    assert "SameSite=Strict" in page.headers["set-cookie"]

    allowed = client.post("/form", data={"csrf_token": token, "value": "saved"})
    rejected_missing = client.post("/form", data={"value": "blocked"})
    rejected_invalid = client.post(
        "/form",
        data={"csrf_token": "not-the-cookie-token", "value": "blocked"},
    )

    assert allowed.status_code == 200
    assert allowed.json() == {"value": "saved"}
    assert rejected_missing.status_code == 403
    assert rejected_invalid.status_code == 403


def test_stale_csrf_cookie_is_rotated_after_signing_secret_changes() -> None:
    previous_client = _app(
        Settings(app_env="development", csrf_secret_key="previous-process-secret")
    )
    previous_page = previous_client.get("/")
    stale_token = previous_client.cookies.get("jobmatch_csrf")

    assert previous_page.status_code == 200
    assert stale_token

    current_client = _app(
        Settings(app_env="development", csrf_secret_key="current-process-secret")
    )
    current_client.cookies.clear()
    current_client.cookies.set(
        "jobmatch_csrf", stale_token, domain="testserver.local", path="/"
    )

    rejected_stale_post = current_client.post(
        "/form",
        data={"csrf_token": stale_token, "value": "must refresh first"},
    )
    assert rejected_stale_post.status_code == 403

    refreshed_page = current_client.get("/")
    current_token = current_client.cookies.get("jobmatch_csrf")

    assert refreshed_page.status_code == 200
    assert current_token
    assert current_token != stale_token
    assert "jobmatch_csrf=" in refreshed_page.headers["set-cookie"]

    accepted_post = current_client.post(
        "/form",
        data={"csrf_token": current_token, "value": "saved after refresh"},
    )
    assert accepted_post.status_code == 200
    assert accepted_post.json() == {"value": "saved after refresh"}


def test_csrf_checks_origin_when_browser_supplies_it() -> None:
    client = _app(Settings(app_env="development"))
    client.get("/")
    token = client.cookies["jobmatch_csrf"]

    allowed = client.post(
        "/form",
        data={"csrf_token": token, "value": "same-origin"},
        headers={"Origin": "http://testserver"},
    )
    rejected = client.post(
        "/form",
        data={"csrf_token": token, "value": "cross-origin"},
        headers={"Origin": "https://attacker.example"},
    )

    assert allowed.status_code == 200
    assert rejected.status_code == 403


def test_csrf_middleware_replays_multipart_upload_body() -> None:
    client = _app(Settings(app_env="development"))
    client.get("/")
    token = client.cookies["jobmatch_csrf"]

    response = client.post(
        "/upload",
        data={"csrf_token": token},
        files={"resume": ("curriculo.pdf", b"%PDF-1.7 test body", "application/pdf")},
    )

    assert response.status_code == 200
    assert response.json() == {
        "filename": "curriculo.pdf",
        "size": len(b"%PDF-1.7 test body"),
        "csrf_present": True,
    }


def test_secure_csrf_cookie_flag_is_configurable() -> None:
    client = _app(Settings(app_env="development", csrf_cookie_secure=True))
    response = client.get("/")
    assert response.status_code == 200
    assert "Secure" in response.headers["set-cookie"]


def test_production_authentication_requires_credentials_at_startup() -> None:
    with pytest.raises(RuntimeError, match="AUTH_USERNAME.*AUTH_PASSWORD.*CSRF_SECRET_KEY"):
        validate_security_settings(Settings(app_env="production"))


def test_security_headers_are_set_and_hsts_is_production_only() -> None:
    development = _app(Settings(app_env="development"))
    development_response = development.get("/")
    assert development_response.headers["x-content-type-options"] == "nosniff"
    assert development_response.headers["x-frame-options"] == "DENY"
    assert development_response.headers["referrer-policy"] == "strict-origin-when-cross-origin"
    assert "strict-transport-security" not in development_response.headers

    production = _app(
        Settings(
            app_env="production",
            auth_username="jobmatch-admin",
            auth_password="test-only-password",
            csrf_secret_key="test-only-csrf-signing-secret",
            csrf_cookie_secure=True,
        )
    )
    response = production.get("/ready")
    assert response.status_code == 200
    assert response.headers["strict-transport-security"] == "max-age=15552000"


def test_production_basic_auth_protects_private_pages_but_not_health() -> None:
    client = _app(
        Settings(
            app_env="production",
            auth_username="jobmatch-admin",
            auth_password="test-only-password",
            csrf_secret_key="test-only-csrf-signing-secret",
            csrf_cookie_secure=True,
        )
    )

    unauthorized = client.get("/private")
    health = client.get("/health")
    ready = client.get("/ready")
    authorized = client.get("/private", auth=("jobmatch-admin", "test-only-password"))
    wrong_password = client.get("/private", auth=("jobmatch-admin", "wrong"))

    assert unauthorized.status_code == 401
    assert unauthorized.headers["www-authenticate"].startswith("Basic")
    assert health.status_code == 200
    assert ready.status_code == 200
    assert authorized.status_code == 200
    assert authorized.json() == {"private": True}
    assert wrong_password.status_code == 401
