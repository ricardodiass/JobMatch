"""Read public GitHub profile and repository information through its official API."""

from dataclasses import asdict, dataclass
from urllib.parse import quote, urlparse

import httpx

from jobmatch.services.profile_input import normalize_github_profile_url

MAX_REPOSITORIES = 100
MAX_READMES = 8
MAX_README_CHARACTERS = 20_000


@dataclass(frozen=True)
class GitHubRepository:
    """Public, non-fork repository metadata used as project evidence."""

    name: str
    full_name: str
    url: str
    description: str | None
    language: str | None
    topics: list[str]
    updated_at: str | None
    readme: str | None

    def to_dict(self) -> dict:
        """Return a YAML/JSON-serializable representation."""
        return asdict(self)


@dataclass(frozen=True)
class GitHubProfile:
    """Subset of public GitHub profile information relevant to JobMatch."""

    username: str
    profile_url: str
    display_name: str | None
    bio: str | None
    location: str | None
    public_repositories_count: int
    repositories: list[GitHubRepository]
    repository_limit_reached: bool

    def to_dict(self) -> dict:
        """Return a YAML/JSON-serializable representation."""
        return {
            "username": self.username,
            "profile_url": self.profile_url,
            "display_name": self.display_name,
            "bio": self.bio,
            "location": self.location,
            "public_repositories_count": self.public_repositories_count,
            "repository_limit_reached": self.repository_limit_reached,
            "repositories": [repository.to_dict() for repository in self.repositories],
        }


def _api_get(
    client: httpx.Client,
    url: str,
    *,
    headers: dict[str, str],
    params: dict | None = None,
) -> httpx.Response:
    response = client.get(url, params=params, headers=headers)
    if response.status_code == 403 and response.headers.get("X-RateLimit-Remaining") == "0":
        raise ValueError("Limite da API pública do GitHub atingido. Tente novamente mais tarde.")
    if response.status_code == 404:
        raise ValueError("Perfil ou recurso público do GitHub não encontrado.")
    response.raise_for_status()
    return response


def import_public_github_profile(
    profile_url: str,
    *,
    api_base_url: str = "https://api.github.com",
    user_agent: str = "JobMatch/0.1.0 (local personal job matching application)",
    client: httpx.Client | None = None,
) -> GitHubProfile:
    """Import up to 100 public repositories and README files for up to eight original repos.

    No authentication is used. Private repositories and forks are not imported.
    """
    normalized_url = normalize_github_profile_url(profile_url)
    username = [part for part in urlparse(normalized_url).path.split("/") if part][0]
    encoded_username = quote(username, safe="")
    base_url = api_base_url.rstrip("/")
    headers = {
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
        "User-Agent": user_agent,
    }

    if client is None:
        with httpx.Client(timeout=15.0, headers=headers, follow_redirects=True) as api_client:
            return import_public_github_profile(
                normalized_url,
                api_base_url=base_url,
                user_agent=user_agent,
                client=api_client,
            )

    profile_response = _api_get(
        client,
        f"{base_url}/users/{encoded_username}",
        headers=headers,
    )
    profile_data = profile_response.json()

    repositories_response = _api_get(
        client,
        f"{base_url}/users/{encoded_username}/repos",
        headers=headers,
        params={"per_page": MAX_REPOSITORIES, "sort": "updated", "type": "owner"},
    )
    repositories_data = repositories_response.json()
    if not isinstance(repositories_data, list):
        raise ValueError("A API do GitHub retornou uma lista de repositórios inválida.")

    imported_repositories: list[GitHubRepository] = []
    for item in repositories_data[:MAX_REPOSITORIES]:
        if item.get("private") or item.get("disabled") or item.get("fork"):
            continue

        readme = None
        if len(imported_repositories) < MAX_READMES:
            readme_response = client.get(
                f"{base_url}/repos/{item['full_name']}/readme",
                headers={
                    **headers,
                    "Accept": "application/vnd.github.raw+json",
                },
            )
            if readme_response.status_code not in {200, 404}:
                if (
                    readme_response.status_code == 403
                    and readme_response.headers.get("X-RateLimit-Remaining") == "0"
                ):
                    raise ValueError(
                        "Limite da API pública do GitHub atingido durante a leitura dos READMEs."
                    )
                readme_response.raise_for_status()
            if readme_response.status_code == 200:
                readme = readme_response.text[:MAX_README_CHARACTERS]

        imported_repositories.append(
            GitHubRepository(
                name=str(item.get("name") or ""),
                full_name=str(item.get("full_name") or ""),
                url=str(item.get("html_url") or ""),
                description=item.get("description"),
                language=item.get("language"),
                topics=item.get("topics") or [],
                updated_at=item.get("updated_at"),
                readme=readme,
            )
        )

    return GitHubProfile(
        username=username,
        profile_url=normalized_url,
        display_name=profile_data.get("name"),
        bio=profile_data.get("bio"),
        location=profile_data.get("location"),
        public_repositories_count=int(profile_data.get("public_repos") or 0),
        repositories=imported_repositories,
        repository_limit_reached=len(repositories_data) >= MAX_REPOSITORIES,
    )
