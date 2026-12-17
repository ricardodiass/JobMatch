"""Compliant client for Adzuna's official job search API."""

import re
from collections.abc import Mapping
from html.parser import HTMLParser
from time import sleep as sleep_seconds
from typing import Any
from urllib.parse import urlparse

import httpx

from jobmatch.config import settings
from jobmatch.services.profile_builder import SKILL_PATTERNS
from jobmatch.services.source_policy import ensure_source_collection_allowed

_ALLOWED_LEVELS = {
    "entry-level": "entry level",
    "junior": "junior",
    "midweight": "pleno",
    "senior": "senior",
    "director": "diretor",
}
_ALLOWED_TYPES = {"contract", "full-time", "internship", "part-time"}
_MAX_PAGES = 1
_RESULTS_PER_PAGE = 20


class AdzunaAPIError(RuntimeError):
    """Raised when Adzuna returns an invalid or unsuccessful API response."""


class _TextParser(HTMLParser):
    """Extract readable text from an HTML job description."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self.ignored = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag.casefold() in {"script", "style"}:
            self.ignored += 1
        elif not self.ignored and tag.casefold() in {"p", "br", "li", "div", "h1", "h2"}:
            self.parts.append(" ")

    def handle_endtag(self, tag: str) -> None:
        if tag.casefold() in {"script", "style"} and self.ignored:
            self.ignored -= 1
        elif not self.ignored and tag.casefold() in {"p", "br", "li", "div", "h1", "h2"}:
            self.parts.append(" ")

    def handle_data(self, data: str) -> None:
        if not self.ignored and data.strip():
            self.parts.append(data.strip())


def _plain_text(value: str) -> str:
    parser = _TextParser()
    parser.feed(value)
    parser.close()
    return " ".join(" ".join(parser.parts).split())


def _extract_technologies(description: str) -> list[str]:
    return sorted(
        skill
        for skill, patterns in SKILL_PATTERNS.items()
        if any(re.search(pattern, description, re.IGNORECASE) for pattern in patterns)
    )


def _infer_work_mode(text: str) -> str | None:
    normalized = text.casefold()
    if re.search(r"\b(remoto|remote|home office|work from home)\b", normalized):
        return "remoto"
    if re.search(r"\b(hibrido|híbrido|hybrid)\b", normalized):
        return "hibrido"
    if re.search(r"\b(presencial|on[- ]site|onsite)\b", normalized):
        return "presencial"
    return None


def _infer_level(text: str) -> str | None:
    normalized = text.casefold()
    patterns = (
        ("estagio", r"\b(estagio|estágio|intern(ship)?)\b"),
        ("junior", r"\b(junior|júnior|jr\.?|entry[- ]level)\b"),
        ("pleno", r"\b(pleno|mid[- ]level|midweight)\b"),
        ("senior", r"\b(senior|sênior|sr\.?)\b"),
        ("director", r"\b(diretor|director|head of)\b"),
    )
    for label, pattern in patterns:
        if re.search(pattern, normalized):
            return label
    return None


def _validate_source(source: Mapping[str, Any]) -> str:
    ensure_source_collection_allowed(dict(source))
    base_url = str(source.get("base_url") or "").rstrip("/")
    parsed = urlparse(base_url)
    if (parsed.scheme, parsed.netloc, parsed.path) != (
        "https",
        "api.adzuna.com",
        "/v1/api",
    ):
        raise AdzunaAPIError("A URL configurada para Adzuna não é o endpoint oficial.")
    country = settings.adzuna_country.strip().lower()
    if not re.fullmatch(r"[a-z]{2}", country):
        raise AdzunaAPIError("O código de país configurado para Adzuna é inválido.")
    expected_target = f"{base_url}/jobs/{country}/search/1"
    if source.get("robots_target_url") != expected_target:
        raise AdzunaAPIError(
            "O endpoint aprovado no robots.txt não corresponde ao país configurado."
        )
    if not settings.adzuna_app_id.strip() or not settings.adzuna_app_key.strip():
        raise AdzunaAPIError(
            "Configure ADZUNA_APP_ID e ADZUNA_APP_KEY no arquivo .env antes da busca."
        )
    return country


def _normalize_job(job: Mapping[str, Any], *, country: str) -> dict[str, Any]:
    external_id = job.get("id")
    title = str(job.get("title") or "").strip()
    raw_url = str(job.get("redirect_url") or "").strip()
    parsed_url = urlparse(raw_url)
    host = (parsed_url.hostname or "").casefold()
    is_adzuna_host = (
        host in {"adzuna.com", "adzuna.co.uk", "adzuna.com.br", "adzuna.co.za",
                 "adzuna.nl", "adzuna.it", "adzuna.fr", "adzuna.de", "adzuna.pl"}
        or any(
            host.endswith(f".{domain}")
            for domain in {"adzuna.com", "adzuna.co.uk", "adzuna.com.br",
                           "adzuna.co.za", "adzuna.nl", "adzuna.it",
                           "adzuna.fr", "adzuna.de", "adzuna.pl"}
        )
    )
    if (
        external_id is None
        or not title
        or parsed_url.scheme not in {"http", "https"}
        or not is_adzuna_host
        or parsed_url.username is not None
        or parsed_url.password is not None
    ):
        raise AdzunaAPIError(
            "A API Adzuna retornou uma vaga sem ID, título ou link oficial válido."
        )

    if parsed_url.scheme == "http":
        raw_url = parsed_url._replace(scheme="https").geturl()

    description = _plain_text(str(job.get("description") or ""))
    company = job.get("company") if isinstance(job.get("company"), dict) else {}
    location = job.get("location") if isinstance(job.get("location"), dict) else {}
    areas = location.get("area") if isinstance(location.get("area"), list) else []
    location_label = str(location.get("display_name") or "").strip()
    searchable_text = f"{title} {description}"

    currency = {
        "br": "BRL",
        "us": "USD",
        "gb": "GBP",
        "ca": "CAD",
        "au": "AUD",
        "de": "EUR",
        "fr": "EUR",
        "es": "EUR",
        "it": "EUR",
        "nl": "EUR",
        "in": "INR",
        "za": "ZAR",
        "mx": "MXN",
    }.get(country)

    return {
        "external_id": str(external_id),
        "title": title,
        "company_name": str(company.get("display_name") or "Não informado").strip(),
        "description": description,
        "job_url": raw_url,
        "application_url": None,
        "location_label": location_label or None,
        "locations": [str(item) for item in areas if str(item).strip()],
        "work_mode": _infer_work_mode(f"{location_label} {searchable_text}"),
        "level": _infer_level(searchable_text),
        "technologies": _extract_technologies(description),
        "activities": [],
        "salary_min": job.get("salary_min"),
        "salary_max": job.get("salary_max"),
        "salary_currency": currency,
        "published_at": job.get("created"),
        "source_updated_at": None,
        "availability_status": "unknown",
        "availability_evidence": None,
        "raw_payload": dict(job),
    }


def fetch_adzuna_vacancies(
    source: Mapping[str, Any],
    *,
    filters: Mapping[str, str] | None = None,
    max_pages: int = 3,
    client: httpx.Client | None = None,
    sleeper=sleep_seconds,
) -> list[dict[str, Any]]:
    """Fetch one reviewed page of Brazilian or configured-country Adzuna listings."""
    country = _validate_source(source)
    if not 1 <= max_pages <= _MAX_PAGES:
        raise ValueError(f"max_pages deve estar entre 1 e {_MAX_PAGES}.")

    query_filters = dict(filters or {})
    unknown = set(query_filters) - {"tag", "level", "type", "where"}
    if unknown:
        raise ValueError(f"Filtros Adzuna não reconhecidos: {', '.join(sorted(unknown))}.")

    tag = str(query_filters.get("tag") or "").strip()
    if not 2 <= len(tag) <= 140:
        raise ValueError("Informe uma palavra-chave válida para a busca Adzuna.")

    level = str(query_filters.get("level") or "").strip()
    if level and level not in _ALLOWED_LEVELS:
        raise ValueError("O nível selecionado não é válido para a busca Adzuna.")
    job_type = str(query_filters.get("type") or "").strip()
    if job_type and job_type not in _ALLOWED_TYPES:
        raise ValueError("O tipo de contratação selecionado não é válido.")

    query_parts = [tag]
    if level:
        query_parts.append(_ALLOWED_LEVELS[level])
    if job_type == "internship":
        query_parts.append("estágio internship")

    params: dict[str, Any] = {
        "app_id": settings.adzuna_app_id,
        "app_key": settings.adzuna_app_key,
        "results_per_page": _RESULTS_PER_PAGE,
        "what": " ".join(query_parts),
        "where": str(query_filters.get("where") or "Brazil").strip(),
        "sort_by": "date",
        "content-type": "application/json",
    }
    if job_type == "full-time":
        params["full_time"] = 1
    elif job_type == "part-time":
        params["part_time"] = 1
    elif job_type == "contract":
        params["contract"] = 1

    owns_client = client is None
    api_client = client or httpx.Client(timeout=25.0)
    results: list[dict[str, Any]] = []
    seen_ids: set[str] = set()
    base_url = str(source["base_url"]).rstrip("/")
    try:
        for page in range(1, max_pages + 1):
            if page > 1:
                sleeper(1.0)
            try:
                response = api_client.get(
                    f"{base_url}/jobs/{country}/search/{page}",
                    params=params,
                    headers={"Accept": "application/json", "User-Agent": settings.user_agent},
                )
            except httpx.HTTPError as exc:
                raise AdzunaAPIError(
                    f"Falha de comunicação com Adzuna: {exc.__class__.__name__}."
                ) from exc

            if response.status_code >= 400:
                retry_after = response.headers.get("Retry-After")
                suffix = f" Tente novamente após {retry_after}." if retry_after else ""
                raise AdzunaAPIError(
                    f"Adzuna respondeu HTTP {response.status_code}.{suffix}"
                )
            if "application/json" not in response.headers.get("content-type", "").casefold():
                raise AdzunaAPIError("Adzuna retornou conteúdo que não é JSON.")
            try:
                payload = response.json()
            except ValueError as exc:
                raise AdzunaAPIError("Adzuna retornou JSON inválido.") from exc
            jobs = payload.get("results") if isinstance(payload, dict) else None
            if not isinstance(jobs, list):
                raise AdzunaAPIError("A resposta Adzuna não contém uma lista de vagas.")

            for job in jobs:
                if not isinstance(job, dict):
                    raise AdzunaAPIError("Adzuna retornou um registro de vaga inválido.")
                normalized = _normalize_job(job, country=country)
                if normalized["external_id"] not in seen_ids:
                    seen_ids.add(normalized["external_id"])
                    results.append(normalized)
            if len(jobs) < _RESULTS_PER_PAGE:
                break
    finally:
        if owns_client:
            api_client.close()

    return results
