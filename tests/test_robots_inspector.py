import httpx
import pytest

from jobmatch.services.robots_inspector import inspect_robots_policy

ROBOTS_URL = "https://jobs.example.com/robots.txt"
TARGET_URL = "https://jobs.example.com/api/jobs"


def fake_client(body: str, status_code: int = 200) -> httpx.Client:
    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(status_code, text=body)

    return httpx.Client(transport=httpx.MockTransport(handler))


def test_robots_allows_exact_configured_api_path() -> None:
    with fake_client("User-agent: *\nAllow: /api/\nDisallow: /private/") as client:
        result = inspect_robots_policy(
            robots_url=ROBOTS_URL,
            target_url=TARGET_URL,
            user_agent="JobMatch/0.1",
            client=client,
        )
    assert result.status == "allowed"
    assert result.allowed is True


def test_robots_blocks_exact_configured_api_path() -> None:
    with fake_client("User-agent: *\nDisallow: /api/") as client:
        result = inspect_robots_policy(
            robots_url=ROBOTS_URL,
            target_url=TARGET_URL,
            user_agent="JobMatch/0.1",
            client=client,
        )
    assert result.status == "blocked"
    assert result.allowed is False


@pytest.mark.parametrize("status_code", [301, 403, 404, 429, 500])
def test_non_200_robots_response_fails_closed(status_code: int) -> None:
    with fake_client("User-agent: *\nAllow: /", status_code) as client:
        result = inspect_robots_policy(
            robots_url=ROBOTS_URL,
            target_url=TARGET_URL,
            user_agent="JobMatch/0.1",
            client=client,
        )
    assert result.status == "error"
    assert result.allowed is False
    assert result.http_status == status_code


def test_robots_rejects_cross_origin_urls() -> None:
    result = inspect_robots_policy(
        robots_url="https://other.example.com/robots.txt",
        target_url=TARGET_URL,
        user_agent="JobMatch/0.1",
    )
    assert result.status == "error"
    assert result.allowed is False


def test_robots_rejects_non_https_url() -> None:
    result = inspect_robots_policy(
        robots_url="http://jobs.example.com/robots.txt",
        target_url=TARGET_URL,
        user_agent="JobMatch/0.1",
    )
    assert result.status == "error"
    assert result.allowed is False


def test_robots_requires_exact_robots_txt_path() -> None:
    result = inspect_robots_policy(
        robots_url="https://jobs.example.com/robots-custom.txt",
        target_url=TARGET_URL,
        user_agent="JobMatch/0.1",
    )
    assert result.status == "error"
    assert result.allowed is False
