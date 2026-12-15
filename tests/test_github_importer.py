import httpx
import pytest

from jobmatch.services.github_importer import import_public_github_profile


def test_import_public_github_profile_and_readme() -> None:
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        if request.url.path == "/users/example":
            return httpx.Response(
                200,
                json={
                    "name": "Example Developer",
                    "bio": "Public profile",
                    "location": "Somewhere",
                    "public_repos": 2,
                },
            )
        if request.url.path == "/users/example/repos":
            return httpx.Response(
                200,
                json=[
                    {
                        "name": "sample-api",
                        "full_name": "example/sample-api",
                        "html_url": "https://github.com/example/sample-api",
                        "description": "Example API project",
                        "language": "Python",
                        "topics": ["fastapi"],
                        "updated_at": "2026-12-01T10:00:00Z",
                        "fork": False,
                        "private": False,
                    },
                    {
                        "name": "forked-project",
                        "full_name": "example/forked-project",
                        "html_url": "https://github.com/example/forked-project",
                        "language": "JavaScript",
                        "fork": True,
                        "private": False,
                    },
                ],
            )
        if request.url.path == "/repos/example/sample-api/readme":
            assert request.headers["accept"] == "application/vnd.github.raw+json"
            return httpx.Response(200, text="# Sample API\nFastAPI and Docker")
        return httpx.Response(404)

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        profile = import_public_github_profile(
            "https://github.com/example",
            api_base_url="https://api.github.test",
            user_agent="JobMatch-test/0.1",
            client=client,
        )

    assert profile.username == "example"
    assert profile.display_name == "Example Developer"
    assert profile.public_repositories_count == 2
    assert len(profile.repositories) == 1
    assert profile.repositories[0].language == "Python"
    assert "FastAPI" in profile.repositories[0].readme
    assert all(request.headers["user-agent"] == "JobMatch-test/0.1" for request in requests)
    assert profile.repositories[0].full_name == "example/sample-api"


def test_github_api_rate_limit_returns_friendly_error() -> None:
    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(403, headers={"X-RateLimit-Remaining": "0"})

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        with pytest.raises(ValueError, match="Limite da API pública"):
            import_public_github_profile(
                "https://github.com/example",
                api_base_url="https://api.github.test",
                client=client,
            )


def test_github_profile_not_found_is_reported() -> None:
    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(404)

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        with pytest.raises(ValueError, match="não encontrado"):
            import_public_github_profile(
                "https://github.com/missing",
                api_base_url="https://api.github.test",
                client=client,
            )
