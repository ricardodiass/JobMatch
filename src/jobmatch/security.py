"""Same-origin CSRF protection and optional production HTTP Basic authentication."""

import base64
import hashlib
import hmac
import secrets
from collections.abc import Awaitable, Callable
from typing import Any
from urllib.parse import urlsplit

from starlette.requests import Request
from starlette.responses import PlainTextResponse

from jobmatch.config import Settings

ASGIApp = Callable[..., Awaitable[None]]
UNSAFE_METHODS = {"POST", "PUT", "PATCH", "DELETE"}
CSRF_COOKIE_NAME = "jobmatch_csrf"
MAX_CSRF_BODY_BYTES = 16 * 1024 * 1024


def validate_security_settings(settings: Settings) -> None:
    """Fail startup when production authentication is not configured."""
    if settings.app_env.casefold() != "production":
        return
    missing = []
    if not settings.auth_username.strip():
        missing.append("AUTH_USERNAME")
    if not settings.auth_password.get_secret_value():
        missing.append("AUTH_PASSWORD")
    if not settings.csrf_secret_key.get_secret_value():
        missing.append("CSRF_SECRET_KEY")
    if not settings.csrf_cookie_secure:
        missing.append("CSRF_COOKIE_SECURE=true")
    if missing:
        raise RuntimeError(
            "APP_ENV=production exige as variáveis: " + ", ".join(missing) + "."
        )


class SecurityMiddleware:
    """Protect unsafe requests with a double-submit CSRF token and Basic Auth in production."""

    def __init__(
        self,
        app: ASGIApp,
        *,
        settings: Settings,
    ) -> None:
        self.app = app
        self.production = settings.app_env.casefold() == "production"
        self.username = settings.auth_username
        self.password = settings.auth_password.get_secret_value()
        self.csrf_secret = (
            settings.csrf_secret_key.get_secret_value() or secrets.token_urlsafe(48)
        )
        self.cookie_secure = settings.csrf_cookie_secure
        validate_security_settings(settings)

    async def __call__(self, scope: dict[str, Any], receive: Callable, send: Callable) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        request = Request(scope, receive)
        path = request.url.path

        if (
            self.production
            and path not in {"/health", "/ready"}
            and not path.startswith("/static/")
        ):
            if not self._valid_basic_auth(request):
                response = PlainTextResponse(
                    "Autenticação necessária.",
                    status_code=401,
                    headers={"WWW-Authenticate": 'Basic realm="JobMatch", charset="UTF-8"'},
                )
                await response(scope, receive, send)
                return

        cookie_token = request.cookies.get(CSRF_COOKIE_NAME, "")
        cookie_is_valid = self._valid_csrf_token(cookie_token)
        # A container restart may rotate the development signing key while the
        # browser still holds a cookie from the previous process. Refresh that
        # cookie on a safe page request so the rendered form and cookie agree.
        csrf_token = cookie_token if cookie_is_valid else self._new_csrf_token()
        scope.setdefault("state", {})["csrf_token"] = csrf_token
        set_cookie = not cookie_is_valid

        replay_receive = receive
        if request.method.upper() in UNSAFE_METHODS:
            origin = request.headers.get("origin")
            if origin and not self._same_origin(origin, request.headers.get("host", "")):
                await PlainTextResponse(
                    "Origem da requisição não permitida.",
                    status_code=403,
                )(scope, receive, send)
                return

            content_length = request.headers.get("content-length")
            if content_length and content_length.isdigit():
                if int(content_length) > MAX_CSRF_BODY_BYTES:
                    await PlainTextResponse(
                        "Requisição excede o limite permitido.",
                        status_code=413,
                    )(scope, receive, send)
                    return

            messages: list[dict[str, Any]] = []
            body_size = 0
            while True:
                message = await receive()
                messages.append(message)
                if message["type"] == "http.request":
                    body_size += len(message.get("body", b""))
                    if body_size > MAX_CSRF_BODY_BYTES:
                        await PlainTextResponse(
                            "Requisição excede o limite permitido.",
                            status_code=413,
                        )(scope, receive, send)
                        return
                    if not message.get("more_body", False):
                        break
                elif message["type"] == "http.disconnect":
                    return

            replay_index = 0

            async def replay_receive() -> dict[str, Any]:
                nonlocal replay_index
                if replay_index < len(messages):
                    message = messages[replay_index]
                    replay_index += 1
                    return message
                return {"type": "http.disconnect"}

            form_token = ""
            content_type = request.headers.get("content-type", "").casefold()
            if (
                "application/x-www-form-urlencoded" in content_type
                or "multipart/form-data" in content_type
            ):
                try:
                    parsed_request = Request(scope, replay_receive)
                    form = await parsed_request.form()
                    form_token = str(form.get("csrf_token") or "")
                    await form.close()
                except Exception:
                    form_token = ""
                # Parsing consumed the replay cursor; reset so FastAPI receives the
                # original multipart body and the uploaded resume file intact.
                replay_index = 0
            else:
                form_token = request.headers.get("x-csrf-token", "")

            if (
                not cookie_is_valid
                or not form_token
                or not secrets.compare_digest(cookie_token, form_token)
            ):
                await PlainTextResponse(
                    "Token CSRF ausente ou inválido. Atualize a página e tente novamente.",
                    status_code=403,
                )(scope, replay_receive, send)
                return

        async def send_with_cookie(message: dict[str, Any]) -> None:
            if message["type"] == "http.response.start":
                headers = list(message.get("headers", []))
                headers.extend(
                    [
                        (b"x-content-type-options", b"nosniff"),
                        (b"x-frame-options", b"DENY"),
                        (b"referrer-policy", b"strict-origin-when-cross-origin"),
                        (
                            b"permissions-policy",
                            b"camera=(), microphone=(), geolocation=()",
                        ),
                    ]
                )
                if self.production:
                    headers.append(
                        (b"strict-transport-security", b"max-age=15552000")
                    )
                if set_cookie:
                    cookie_value = (
                        f"{CSRF_COOKIE_NAME}={csrf_token}; Path=/; "
                        "Max-Age=86400; SameSite=Strict"
                    )
                    if self.cookie_secure:
                        cookie_value += "; Secure"
                    headers.append((b"set-cookie", cookie_value.encode("latin-1")))
                message = {**message, "headers": headers}
            await send(message)

        await self.app(scope, replay_receive, send_with_cookie)

    def _new_csrf_token(self) -> str:
        nonce = secrets.token_urlsafe(32)
        signature = hmac.new(
            self.csrf_secret.encode("utf-8"),
            nonce.encode("utf-8"),
            hashlib.sha256,
        ).hexdigest()
        return f"{nonce}.{signature}"

    def _valid_csrf_token(self, token: str) -> bool:
        nonce, separator, signature = token.partition(".")
        if not separator or not nonce or not signature:
            return False
        expected = hmac.new(
            self.csrf_secret.encode("utf-8"),
            nonce.encode("utf-8"),
            hashlib.sha256,
        ).hexdigest()
        return secrets.compare_digest(signature, expected)

    def _valid_basic_auth(self, request: Request) -> bool:
        authorization = request.headers.get("authorization", "")
        scheme, separator, encoded = authorization.partition(" ")
        if not separator or scheme.casefold() != "basic":
            return False
        try:
            decoded = base64.b64decode(encoded, validate=True).decode("utf-8")
        except (ValueError, UnicodeDecodeError):
            return False
        username, delimiter, password = decoded.partition(":")
        if not delimiter:
            return False
        return secrets.compare_digest(username, self.username) and secrets.compare_digest(
            password, self.password
        )

    @staticmethod
    def _same_origin(origin: str, host: str) -> bool:
        parsed = urlsplit(origin)
        return parsed.scheme in {"http", "https"} and bool(parsed.netloc) and (
            parsed.netloc.casefold() == host.casefold()
        )
