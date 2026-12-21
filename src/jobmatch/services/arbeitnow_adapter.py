"""Compliant client for Arbeitnow's public non-commercial job board API."""

import hashlib
import re
from collections.abc import Mapping
from datetime import UTC, datetime
from html.parser import HTMLParser
from typing import Any
from urllib.parse import urlparse

import httpx

from jobmatch.config import settings
from jobmatch.services.profile_builder import SKILL_PATTERNS
from jobmatch.services.search_query import search_query_matches
from jobmatch.services.source_policy import ensure_source_collection_allowed

ARBEITNOW_API_URL = "https://www.arbeitnow.com/api/job-board-api"
_MAX_PAGES = 3
_MAX_RESPONSE_BYTES = 8 * 1024 * 1024
_DESCRIPTION_LIMIT = 2200
_ALLOWED_LEVELS = {
    "entry-level": ("entry level", "entry-level", "intern", "trainee", "junior"),
    "junior": ("junior", "júnior", "jr."),
    "midweight": ("mid-level", "mid level", "midweight", "pleno"),
    "senior": ("senior", "sênior", "sr."),
    "director": ("director", "diretor", "manager", "head of"),
}
_ALLOWED_TYPES = {
    "internship": ("intern", "internship", "trainee", "estágio", "estagio"),
    "full-time": ("full-time", "full time", "unbefristet", "tempo integral"),
    "part-time": ("part-time", "part time", "meio período", "meio periodo"),
    "contract": ("contract", "contractor", "freelance", "freiberuf", "pj"),
}


class ArbeitnowAPIError(RuntimeError):
    """Raised when Arbeitnow returns an invalid or unsuccessful API response."""


class ArbeitnowPartialResults(list[dict[str, Any]]):
    """A bounded page set that may have more records on subsequent API pages."""

    is_partial = True


class _DescriptionParser(HTMLParser):
    """Convert HTML job descriptions to plain text."""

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


def _extract_technologies(value: str) -> list[str]:
    return sorted(
        skill
        for skill, patterns in SKILL_PATTERNS.items()
        if any(re.search(pattern, value, re.IGNORECASE) for pattern in patterns)
    )


def _has_term(value: str, terms: tuple[str, ...]) -> bool:
    folded = value.casefold()
    return any(term in folded for term in terms)


def _published_at(value: Any) -> str | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or value <= 0:
        return None
    try:
        return datetime.fromtimestamp(value, tz=UTC).isoformat()
    except (OverflowError, OSError, ValueError):
        return None


def _official_job_url(value: Any) -> str:
    raw = str(value or "").strip()
    parsed = urlparse(raw)
    try:
        valid_port = parsed.port is None
    except ValueError:
        valid_port = False
    if (
        parsed.scheme != "https"
        or parsed.hostname not in {"www.arbeitnow.com", "arbeitnow.com"}
        or not valid_port
        or parsed.username is not None
        or parsed.password is not None
        or not parsed.path.startswith("/jobs/companies/")
    ):
        raise ArbeitnowAPIError(
            "Arbeitnow retornou um anúncio sem link HTTPS oficial válido."
        )
    return raw


def _normalize_job(job: Mapping[str, Any]) -> dict[str, Any] | None:
    slug = str(job.get("slug") or "").strip()
    title = str(job.get("title") or "").strip()
    if not slug or not title:
        return None
    job_url = _official_job_url(job.get("url"))
    if len(slug) > 180:
        external_id = hashlib.sha256(slug.encode("utf-8")).hexdigest()
    else:
        external_id = slug

    company = str(job.get("company_name") or "").strip() or "Não informado"
    location = str(job.get("location") or "").strip()
    remote_value = job.get("remote")
    work_mode = "remoto" if remote_value is True else None
    if location:
        locations = [location]
        location_label = location
    elif remote_value is True:
        locations = ["Worldwide"]
        location_label = "Worldwide · Remoto"
    else:
        locations = []
        location_label = None

    tags = job.get("tags")
    tag_values = (
        [str(value).strip() for value in tags if str(value).strip()]
        if isinstance(tags, list)
        else []
    )
    job_types = job.get("job_types")
    type_values = (
        [str(value).strip() for value in job_types if str(value).strip()]
        if isinstance(job_types, list)
        else []
    )
    description = _plain_text(str(job.get("description") or ""))[:_DESCRIPTION_LIMIT]
    searchable = " ".join((title, company, location, description, *tag_values, *type_values))
    level = next(
        (name for name, terms in _ALLOWED_LEVELS.items() if _has_term(searchable, terms)),
        None,
    )
    return {
        "external_id": external_id,
        "title": title,
        "company_name": company,
        "description": description,
        "job_url": job_url,
        "application_url": job_url,
        "location_label": location_label,
        "locations": locations,
        "work_mode": work_mode,
        "level": level,
        "technologies": _extract_technologies(searchable),
        "activities": list(dict.fromkeys([*tag_values, *type_values])),
        "education_requirements": [],
        "salary_min": None,
        "salary_max": None,
        "salary_currency": None,
        "published_at": _published_at(job.get("created_at")),
        "source_updated_at": _published_at(job.get("created_at")),
        "availability_status": "unknown",
        "availability_evidence": None,
        "raw_payload": {
            "slug": slug,
            "remote": remote_value if isinstance(remote_value, bool) else None,
            "location": location,
            "tags": tag_values[:40],
            "job_types": type_values[:20],
        },
    }


def _validate_source(source: Mapping[str, Any]) -> None:
    ensure_source_collection_allowed(dict(source))
    parsed = urlparse(str(source.get("base_url") or "").rstrip("/"))
    if (parsed.scheme, parsed.netloc, parsed.path) != (
        "https",
        "www.arbeitnow.com",
        "",
    ):
        raise ArbeitnowAPIError(
            "A URL configurada para Arbeitnow não corresponde à origem oficial."
        )
    if source.get("robots_target_url") != ARBEITNOW_API_URL:
        raise ArbeitnowAPIError(
            "O endpoint aprovado no robots.txt não corresponde à API Arbeitnow."
        )


def _read_page(response: httpx.Response) -> dict[str, Any]:
    if response.history or 300 <= response.status_code < 400:
        raise ArbeitnowAPIError(
            "Arbeitnow redirecionou a API; a consulta foi interrompida."
        )
    if response.status_code >= 400:
        raise ArbeitnowAPIError(f"Arbeitnow respondeu HTTP {response.status_code}.")
    if "application/json" not in response.headers.get("content-type", "").casefold():
        raise ArbeitnowAPIError("Arbeitnow retornou conteúdo que não é JSON.")
    if len(response.content) > _MAX_RESPONSE_BYTES:
        raise ArbeitnowAPIError("A resposta da API Arbeitnow excedeu o limite de 8 MiB.")
    try:
        payload = response.json()
    except ValueError as exc:
        raise ArbeitnowAPIError("Arbeitnow retornou JSON inválido.") from exc
    if not isinstance(payload, dict) or not isinstance(payload.get("data"), list):
        raise ArbeitnowAPIError("Arbeitnow retornou uma estrutura JSON inesperada.")
    links = payload.get("links")
    if links is not None and not isinstance(links, dict):
        raise ArbeitnowAPIError("Arbeitnow retornou metadados de paginação inválidos.")
    return payload


def fetch_arbeitnow_vacancies(
    source: Mapping[str, Any],
    *,
    filters: Mapping[str, str] | None = None,
    max_pages: int = 3,
    client: httpx.Client | None = None,
) -> list[dict[str, Any]]:
    """Fetch a bounded number of API pages and apply JobMatch filters locally."""
    _validate_source(source)
    if not 1 <= max_pages <= _MAX_PAGES:
        raise ValueError(f"max_pages deve estar entre 1 e {_MAX_PAGES}.")
    query_filters = dict(filters or {})
    unknown = set(query_filters) - {"tag", "level", "type"}
    if unknown:
        raise ValueError(
            f"Filtros Arbeitnow não reconhecidos: {', '.join(sorted(unknown))}."
        )
    tag = str(query_filters.get("tag") or "").strip()
    level = str(query_filters.get("level") or "").strip()
    job_type = str(query_filters.get("type") or "").strip()
    if tag and len(tag) > 140:
        raise ValueError("A palavra-chave para Arbeitnow é muito longa.")
    if level and level not in _ALLOWED_LEVELS:
        raise ValueError("O nível profissional selecionado não é válido.")
    if job_type and job_type not in _ALLOWED_TYPES:
        raise ValueError("O tipo de contratação selecionado não é válido.")

    owns_client = client is None
    api_client = client or httpx.Client(timeout=35.0, follow_redirects=False)
    results: list[dict[str, Any]] = []
    seen_slugs: set[str] = set()
    has_next = False
    try:
        for page in range(1, max_pages + 1):
            try:
                response = api_client.get(
                    ARBEITNOW_API_URL,
                    params={"page": page} if page > 1 else None,
                    headers={
                        "Accept": "application/json",
                        "User-Agent": settings.user_agent,
                    },
                )
            except httpx.HTTPError as exc:
                raise ArbeitnowAPIError(
                    f"Falha de comunicação com Arbeitnow: {exc.__class__.__name__}."
                ) from exc
            payload = _read_page(response)
            next_link = (payload.get("links") or {}).get("next")
            has_next = bool(next_link)
            for item in payload["data"]:
                if not isinstance(item, dict):
                    continue
                slug = str(item.get("slug") or "").strip()
                if not slug or slug in seen_slugs:
                    continue
                vacancy = _normalize_job(item)
                if vacancy is None:
                    continue
                searchable = " ".join(
                    (
                        vacancy["title"],
                        vacancy["company_name"],
                        vacancy["description"],
                        " ".join(vacancy["activities"]),
                    )
                )
                if tag and not search_query_matches(
                    tag, searchable, vacancy["technologies"]
                ):
                    continue
                if level and not _has_term(searchable, _ALLOWED_LEVELS[level]):
                    continue
                if job_type and not _has_term(searchable, _ALLOWED_TYPES[job_type]):
                    continue
                seen_slugs.add(slug)
                results.append(vacancy)
            if not has_next:
                return results
        return ArbeitnowPartialResults(results) if has_next else results
    finally:
        if owns_client:
            api_client.close()
