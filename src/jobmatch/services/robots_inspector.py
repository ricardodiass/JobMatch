"""Fail-closed robots.txt inspection for configured job sources."""

from dataclasses import dataclass
from urllib.parse import urlparse
from urllib.robotparser import RobotFileParser

import httpx


@dataclass(frozen=True)
class RobotsInspection:
    """Result of checking whether a configured API URL is allowed by robots.txt."""

    status: str
    allowed: bool
    robots_url: str
    target_url: str
    details: str
    http_status: int | None = None


def _same_origin(first_url: str, second_url: str) -> bool:
    first = urlparse(first_url)
    second = urlparse(second_url)
    return (
        first.scheme == "https"
        and second.scheme == "https"
        and first.hostname is not None
        and first.hostname.casefold() == second.hostname.casefold()
        and first.port == second.port
    )


def inspect_robots_policy(
    *,
    robots_url: str,
    target_url: str,
    user_agent: str,
    client: httpx.Client | None = None,
) -> RobotsInspection:
    """Fetch robots.txt and test the exact configured collection URL.

    Redirects, non-200 responses, oversized files, origin mismatch, network
    errors and invalid robots content all block collection.
    """
    if not _same_origin(robots_url, target_url):
        return RobotsInspection(
            status="error",
            allowed=False,
            robots_url=robots_url,
            target_url=target_url,
            details="A URL de robots.txt e a URL de coleta precisam usar a mesma origem HTTPS.",
        )

    robots_path = urlparse(robots_url)
    if robots_path.path != "/robots.txt" or robots_path.query or robots_path.fragment:
        return RobotsInspection(
            status="error",
            allowed=False,
            robots_url=robots_url,
            target_url=target_url,
            details="A URL de robots.txt precisa apontar diretamente para /robots.txt.",
        )

    def inspect_with_client(api_client: httpx.Client) -> RobotsInspection:
        try:
            response = api_client.get(
                robots_url,
                headers={"User-Agent": user_agent, "Accept": "text/plain"},
                follow_redirects=False,
            )
        except httpx.HTTPError as exc:
            return RobotsInspection(
                status="error",
                allowed=False,
                robots_url=robots_url,
                target_url=target_url,
                details=f"Falha de rede ao consultar robots.txt: {exc.__class__.__name__}.",
            )

        if response.status_code != 200:
            return RobotsInspection(
                status="error",
                allowed=False,
                robots_url=robots_url,
                target_url=target_url,
                details=(
                    f"robots.txt respondeu HTTP {response.status_code}; "
                    "a coleta permanece bloqueada até uma verificação válida."
                ),
                http_status=response.status_code,
            )
        if len(response.content) > 512_000:
            return RobotsInspection(
                status="error",
                allowed=False,
                robots_url=robots_url,
                target_url=target_url,
                details="robots.txt excede o limite de 512 KB; a coleta permanece bloqueada.",
                http_status=response.status_code,
            )

        try:
            parser = RobotFileParser()
            parser.set_url(robots_url)
            parser.parse(response.text.splitlines())
            allowed = parser.can_fetch(user_agent, target_url)
        except (ValueError, UnicodeError):
            return RobotsInspection(
                status="error",
                allowed=False,
                robots_url=robots_url,
                target_url=target_url,
                details="Não foi possível interpretar robots.txt com segurança.",
                http_status=response.status_code,
            )

        if allowed:
            return RobotsInspection(
                status="allowed",
                allowed=True,
                robots_url=robots_url,
                target_url=target_url,
                details=(
                    f"robots.txt HTTP 200; o caminho configurado foi permitido "
                    f"para o User-Agent {user_agent}."
                ),
                http_status=response.status_code,
            )
        return RobotsInspection(
            status="blocked",
            allowed=False,
            robots_url=robots_url,
            target_url=target_url,
            details="robots.txt desautoriza o caminho configurado para o User-Agent do JobMatch.",
            http_status=response.status_code,
        )

    if client is not None:
        return inspect_with_client(client)
    with httpx.Client(timeout=10.0) as api_client:
        return inspect_with_client(api_client)
