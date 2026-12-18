"""Compliant client for the public Remote OK JSON jobs feed."""

import re
from collections.abc import Mapping
from datetime import UTC, datetime
from html.parser import HTMLParser
from typing import Any
from urllib.parse import urlparse

import httpx

from jobmatch.config import settings
from jobmatch.services.profile_builder import SKILL_PATTERNS
from jobmatch.services.search_query import (
    is_native_single_tag_query,
    search_query_matches,
)
from jobmatch.services.source_policy import ensure_source_collection_allowed

REMOTE_OK_API_URL = "https://remoteok.com/api"
_MAX_PAGES = 1
_ALLOWED_LEVELS = {
    "entry-level": ("entry level", "entry-level", "intern", "estagio", "estágio"),
    "junior": ("junior", "júnior", "jr."),
    "midweight": ("mid-level", "mid level", "pleno"),
    "senior": ("senior", "sênior", "sr."),
    "director": ("director", "diretor", "head of"),
}
_ALLOWED_TYPES = {
    "internship": ("intern", "estágio", "estagio", "trainee"),
    "full-time": ("full-time", "full time", "fulltime"),
    "part-time": ("part-time", "part time", "parttime"),
    "contract": ("contract", "contractor", "freelance", "pj"),
}


class RemoteOKAPIError(RuntimeError):
    """Raised when Remote OK returns an invalid or unsuccessful API response."""


class _DescriptionParser(HTMLParser):
    """Extract readable text while excluding scripts and styles."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self.ignored = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag.casefold() in {"script", "style"}:
            self.ignored += 1
        elif not self.ignored and tag.casefold() in {
            "p", "br", "li", "div", "h1", "h2", "h3",
        }:
            self.parts.append(" ")

    def handle_endtag(self, tag: str) -> None:
        if tag.casefold() in {"script", "style"} and self.ignored:
            self.ignored -= 1
        elif not self.ignored and tag.casefold() in {
            "p", "br", "li", "div", "h1", "h2", "h3",
        }:
            self.parts.append(" ")

    def handle_data(self, data: str) -> None:
        if not self.ignored and data.strip():
            self.parts.append(data.strip())


def _plain_text(value: str) -> str:
    parser = _DescriptionParser()
    parser.feed(value)
    parser.close()
    return " ".join(" ".join(parser.parts).split())


def _extract_technologies(text: str) -> list[str]:
    found = {
        skill
        for skill, patterns in SKILL_PATTERNS.items()
        if any(re.search(pattern, text, re.IGNORECASE) for pattern in patterns)
    }
    return sorted(found)


def _has_term(text: str, terms: tuple[str, ...]) -> bool:
    normalized = text.casefold()
    return any(term in normalized for term in terms)


def _validate_source(source: Mapping[str, Any]) -> None:
    ensure_source_collection_allowed(dict(source))
    base_url = str(source.get("base_url") or "").rstrip("/")
    parsed = urlparse(base_url)
    if (parsed.scheme, parsed.netloc, parsed.path) != ("https", "remoteok.com", ""):
        raise RemoteOKAPIError("A URL configurada para Remote OK não é a origem oficial.")
    if source.get("robots_target_url") != REMOTE_OK_API_URL:
        raise RemoteOKAPIError(
            "O endpoint aprovado no robots.txt não corresponde ao feed oficial Remote OK."
        )


def _official_job_url(value: Any) -> str:
    raw_url = str(value or "").strip()
    if raw_url.startswith("/"):
        raw_url = f"https://remoteok.com{raw_url}"
    parsed = urlparse(raw_url)
    if (
        parsed.scheme != "https"
        or parsed.hostname not in {"remoteok.com", "www.remoteok.com"}
        or parsed.username is not None
        or parsed.password is not None
    ):
        raise RemoteOKAPIError(
            "Remote OK retornou uma vaga sem link HTTPS oficial válido."
        )
    return raw_url


def _external_https_url(value: Any) -> str | None:
    raw_url = str(value or "").strip()
    if not raw_url:
        return None
    parsed = urlparse(raw_url)
    if (
        parsed.scheme != "https"
        or not parsed.hostname
        or parsed.username is not None
        or parsed.password is not None
    ):
        return None
    return raw_url


def _published_at(job: Mapping[str, Any]) -> str | None:
    value = job.get("date")
    if isinstance(value, str) and value.strip():
        return value.strip()
    epoch = job.get("epoch")
    if isinstance(epoch, (int, float)) and not isinstance(epoch, bool) and epoch > 0:
        try:
            return datetime.fromtimestamp(epoch, tz=UTC).isoformat()
        except (OverflowError, OSError, ValueError):
            return None
    return None


def _normalize_job(job: Mapping[str, Any]) -> dict[str, Any]:
    external_id = job.get("id") or job.get("slug")
    title = str(job.get("position") or job.get("title") or "").strip()
    if external_id is None or not title:
        raise RemoteOKAPIError("Remote OK retornou uma vaga sem ID ou título.")
    job_url = _official_job_url(job.get("url"))

    description = _plain_text(str(job.get("description") or ""))
    raw_tags = job.get("tags")
    if isinstance(raw_tags, list):
        tags = [str(tag).strip() for tag in raw_tags if str(tag).strip()]
    elif isinstance(raw_tags, str):
        tags = [tag.strip() for tag in raw_tags.split(",") if tag.strip()]
    else:
        tags = []

    company_name = str(job.get("company") or job.get("company_name") or "").strip()
    location = str(job.get("location") or "").strip()
    searchable_text = " ".join((title, description, company_name, location, *tags))

    level = next(
        (
            normalized
            for normalized, terms in _ALLOWED_LEVELS.items()
            if _has_term(searchable_text, terms)
        ),
        None,
    )
    application_url = _external_https_url(job.get("apply_url")) or job_url
    salary_currency = (
        str(job.get("salary_currency") or job.get("currency") or "").strip() or None
    )

    return {
        "external_id": str(external_id),
        "title": title,
        "company_name": company_name or "Não informado",
        "description": description,
        "job_url": job_url,
        "application_url": application_url,
        "location_label": location or "Remoto",
        "locations": [location] if location else [],
        "work_mode": "remoto",
        "level": level,
        "technologies": _extract_technologies(searchable_text),
        "activities": tags,
        "education_requirements": [],
        "salary_min": job.get("salary_min"),
        "salary_max": job.get("salary_max"),
        "salary_currency": salary_currency,
        "published_at": _published_at(job),
        "source_updated_at": None,
        "availability_status": "unknown",
        "availability_evidence": None,
        "raw_payload": dict(job),
    }


def _matches_filters(vacancy: Mapping[str, Any], filters: Mapping[str, str]) -> bool:
    searchable_text = " ".join(
        (
            str(vacancy.get("title") or ""),
            str(vacancy.get("company_name") or ""),
            str(vacancy.get("description") or ""),
            " ".join(vacancy.get("activities") or []),
        )
    ).casefold()

    raw_tag = str(filters.get("tag") or "").strip()
    if raw_tag and not search_query_matches(
        raw_tag,
        searchable_text,
        vacancy.get("technologies") or [],
    ):
        return False

    level = str(filters.get("level") or "").strip()
    if level and not _has_term(searchable_text, _ALLOWED_LEVELS[level]):
        return False

    job_type = str(filters.get("type") or "").strip()
    if job_type and not _has_term(searchable_text, _ALLOWED_TYPES[job_type]):
        return False
    return True


def fetch_remoteok_vacancies(
    source: Mapping[str, Any],
    *,
    filters: Mapping[str, str] | None = None,
    max_pages: int = 1,
    client: httpx.Client | None = None,
) -> list[dict[str, Any]]:
    """Fetch one reviewed public JSON feed and filter normalized jobs locally."""
    _validate_source(source)
    if not 1 <= max_pages <= _MAX_PAGES:
        raise ValueError("max_pages deve ser igual a 1 para Remote OK.")

    query_filters = dict(filters or {})
    unknown = set(query_filters) - {"tag", "level", "type"}
    if unknown:
        raise ValueError(
            f"Filtros Remote OK não reconhecidos: {', '.join(sorted(unknown))}."
        )

    tag = str(query_filters.get("tag") or "").strip()
    if not 2 <= len(tag) <= 140:
        raise ValueError("Informe uma palavra-chave válida para a busca Remote OK.")
    level = str(query_filters.get("level") or "").strip()
    if level and level not in _ALLOWED_LEVELS:
        raise ValueError("O nível selecionado não é válido para Remote OK.")
    job_type = str(query_filters.get("type") or "").strip()
    if job_type and job_type not in _ALLOWED_TYPES:
        raise ValueError("O tipo de contratação selecionado não é válido para Remote OK.")

    params: dict[str, str] = {}
    if is_native_single_tag_query(tag) and re.fullmatch(
        r"[a-zA-Z0-9+#.-]{2,40}", tag
    ):
        params["tag"] = tag.casefold()

    owns_client = client is None
    api_client = client or httpx.Client(timeout=25.0)
    try:
        try:
            response = api_client.get(
                REMOTE_OK_API_URL,
                params=params,
                headers={
                    "Accept": "application/json",
                    "User-Agent": settings.user_agent,
                },
            )
        except httpx.HTTPError as exc:
            raise RemoteOKAPIError(
                f"Falha de comunicação com Remote OK: {exc.__class__.__name__}."
            ) from exc

        if response.status_code >= 400:
            suffix = (
                f" Tente novamente após {response.headers['Retry-After']}."
                if response.headers.get("Retry-After")
                else ""
            )
            raise RemoteOKAPIError(
                f"Remote OK respondeu HTTP {response.status_code}.{suffix}"
            )
        if "json" not in response.headers.get("content-type", "").casefold():
            raise RemoteOKAPIError("Remote OK retornou conteúdo que não é JSON.")
        try:
            payload = response.json()
        except ValueError as exc:
            raise RemoteOKAPIError("Remote OK retornou JSON inválido.") from exc
        if not isinstance(payload, list):
            raise RemoteOKAPIError("A resposta Remote OK não contém uma lista de anúncios.")

        results: list[dict[str, Any]] = []
        seen_ids: set[str] = set()
        for item in payload:
            if not isinstance(item, dict):
                raise RemoteOKAPIError("Remote OK retornou um registro inválido.")
            if not (item.get("id") or item.get("slug")):
                continue
            vacancy = _normalize_job(item)
            if vacancy["external_id"] in seen_ids or not _matches_filters(
                vacancy, query_filters
            ):
                continue
            seen_ids.add(vacancy["external_id"])
            results.append(vacancy)
        return results
    finally:
        if owns_client:
            api_client.close()
