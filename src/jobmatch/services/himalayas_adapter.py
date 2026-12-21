"""Compliant client for the public Himalayas remote jobs API."""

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

HIMALAYAS_SEARCH_URL = "https://himalayas.app/jobs/api/search"
_MAX_PAGES = 3
_MAX_RESPONSE_BYTES = 5 * 1024 * 1024
_DESCRIPTION_LIMIT = 2200
_LEVEL_FILTERS = {
    "entry-level": "Entry-level",
    "junior": "Entry-level",
    "midweight": "Mid-level",
    "senior": "Senior",
    "director": "Director",
}
_TYPE_FILTERS = {
    "full-time": "Full Time",
    "part-time": "Part Time",
    "contract": "Contractor",
    "internship": "Intern",
}


class HimalayasAPIError(RuntimeError):
    """Raised when the Himalayas API returns an invalid or unsuccessful response."""


class HimalayasPartialResults(list[dict[str, Any]]):
    """A bounded search that may have additional pages not yet collected."""

    is_partial = True


class _DescriptionParser(HTMLParser):
    """Convert the sanitized API HTML description to plain text."""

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


def _official_himalayas_url(value: Any, *, field: str) -> str:
    raw = str(value or "").strip()
    parsed = urlparse(raw)
    try:
        valid_port = parsed.port is None
    except ValueError:
        valid_port = False
    if (
        parsed.scheme != "https"
        or parsed.hostname != "himalayas.app"
        or not valid_port
        or parsed.username is not None
        or parsed.password is not None
        or not parsed.path.startswith("/companies/")
    ):
        raise HimalayasAPIError(
            f"Himalayas retornou um {field} que não é um link HTTPS oficial válido."
        )
    return raw


def _application_url(value: Any) -> str:
    raw = str(value or "").strip()
    parsed = urlparse(raw)
    try:
        valid_port = parsed.port is None
    except ValueError:
        valid_port = False
    if (
        parsed.scheme != "https"
        or parsed.hostname != "himalayas.app"
        or not valid_port
        or parsed.username is not None
        or parsed.password is not None
        or not parsed.path.startswith("/companies/")
    ):
        raise HimalayasAPIError(
            "Himalayas retornou um applicationLink que não é uma URL oficial válida."
        )
    return raw


def _timestamp(value: Any) -> str | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or value <= 0:
        return None
    try:
        return datetime.fromtimestamp(value, tz=UTC).isoformat()
    except (OverflowError, OSError, ValueError):
        return None


def _safe_money(value: Any) -> int | float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return value if value >= 0 else None


def _normalize_job(
    job: Mapping[str, Any],
    *,
    now: datetime,
) -> dict[str, Any] | None:
    guid = str(job.get("guid") or "").strip()
    title = str(job.get("title") or "").strip()
    if not guid or not title:
        return None
    job_url = _official_himalayas_url(guid, field="guid")
    application_url = _application_url(job.get("applicationLink"))
    expiry = job.get("expiryDate")
    if isinstance(expiry, (int, float)) and not isinstance(expiry, bool):
        try:
            if datetime.fromtimestamp(expiry, tz=UTC) <= now:
                return None
        except (OverflowError, OSError, ValueError):
            pass

    restrictions = job.get("locationRestrictions")
    if isinstance(restrictions, list):
        countries = [str(value).strip().upper() for value in restrictions if str(value).strip()]
    else:
        countries = []
    country_names = {\n        "BR": "Brasil",\n        "BRAZIL": "Brasil",\n        "US": "Estados Unidos",\n        "UNITED STATES": "Estados Unidos",\n        "PT": "Portugal",\n    }
    locations = [country_names.get(value, value) for value in countries]
    if not locations:
        locations = ["Worldwide"]
    location_label = ", ".join(locations) if locations else "Remoto"

    raw_seniority = job.get("seniority")
    seniority = [str(value).strip() for value in raw_seniority] if isinstance(
        raw_seniority, list
    ) else []
    level = next(
        (
            normalized
            for original, normalized in (
                ("Entry-level", "entry-level"),
                ("Mid-level", "midweight"),
                ("Senior", "senior"),
                ("Director", "director"),
                ("Manager", "director"),
                ("Executive", "director"),
            )
            if original in seniority
        ),
        None,
    )
    employment_type = str(job.get("employmentType") or "").strip()
    categories = job.get("categories")
    parent_categories = job.get("parentCategories")
    category_values = (
        [str(item).strip() for item in categories if str(item).strip()]
        if isinstance(categories, list)
        else []
    )
    parent_values = (
        [str(item).strip() for item in parent_categories if str(item).strip()]
        if isinstance(parent_categories, list)
        else []
    )
    description = _plain_text(str(job.get("description") or job.get("excerpt") or ""))[
        :_DESCRIPTION_LIMIT
    ]
    company = str(job.get("companyName") or "").strip() or "Não informado"
    searchable = " ".join(
        (title, company, description, employment_type, *category_values, *parent_values)
    )
    currency = str(job.get("currency") or "").strip().upper() or None
    return {
        "external_id": hashlib.sha256(guid.encode("utf-8")).hexdigest(),
        "title": title,
        "company_name": company,
        "description": description,
        "job_url": job_url,
        # The Himalayas API terms require this exact applicationLink for Apply actions.
        "application_url": application_url,
        "location_label": location_label,
        "locations": locations,
        "work_mode": "remoto",
        "level": level,
        "technologies": _extract_technologies(searchable),
        "activities": list(dict.fromkeys([*parent_values, *category_values, employment_type])),
        "education_requirements": [],
        "salary_min": _safe_money(job.get("minSalary")),
        "salary_max": _safe_money(job.get("maxSalary")),
        "salary_currency": currency,
        "published_at": _timestamp(job.get("pubDate")),
        "source_updated_at": _timestamp(job.get("pubDate")),
        "availability_status": "unknown",
        "availability_evidence": None,
        "raw_payload": {
            "guid": guid,
            "company_slug": str(job.get("companySlug") or ""),
            "employment_type": employment_type,
            "seniority": seniority,
            "location_restrictions": countries,
            "timezone_restrictions": job.get("timezoneRestrictions") or [],
            "categories": category_values,
            "parent_categories": parent_values,
            "salary_period": str(job.get("salaryPeriod") or "annual"),
            "expiry_date": expiry,
        },
    }


def _validate_source(source: Mapping[str, Any]) -> None:
    ensure_source_collection_allowed(dict(source))
    parsed = urlparse(str(source.get("base_url") or "").rstrip("/"))
    if (parsed.scheme, parsed.netloc, parsed.path) != ("https", "himalayas.app", ""):
        raise HimalayasAPIError(
            "A URL configurada para Himalayas não corresponde à origem oficial."
        )
    if source.get("robots_target_url") != HIMALAYAS_SEARCH_URL:
        raise HimalayasAPIError(
            "O endpoint aprovado no robots.txt não corresponde à API de busca Himalayas."
        )


def _read_page(response: httpx.Response) -> dict[str, Any]:
    if response.history or 300 <= response.status_code < 400:
        raise HimalayasAPIError("Himalayas redirecionou a API; a consulta foi interrompida.")
    if response.status_code >= 400:
        retry = response.headers.get("Retry-After")
        suffix = f" Aguarde {retry}s antes de tentar novamente." if retry else ""
        raise HimalayasAPIError(
            f"Himalayas respondeu HTTP {response.status_code}.{suffix}"
        )
    if "application/json" not in response.headers.get("content-type", "").casefold():
        raise HimalayasAPIError("Himalayas retornou conteúdo que não é JSON.")
    if len(response.content) > _MAX_RESPONSE_BYTES:
        raise HimalayasAPIError("A resposta da API Himalayas excedeu o limite de 5 MiB.")
    try:
        payload = response.json()
    except ValueError as exc:
        raise HimalayasAPIError("Himalayas retornou JSON inválido.") from exc
    if not isinstance(payload, dict) or not isinstance(payload.get("jobs"), list):
        raise HimalayasAPIError("Himalayas retornou uma estrutura JSON inesperada.")
    return payload


def fetch_himalayas_vacancies(
    source: Mapping[str, Any],
    *,
    filters: Mapping[str, str] | None = None,
    max_pages: int = 3,
    client: httpx.Client | None = None,
    now: datetime | None = None,
) -> list[dict[str, Any]]:
    """Fetch up to three Brazil-eligible pages, preserving official Apply links."""
    _validate_source(source)
    if not 1 <= max_pages <= _MAX_PAGES:
        raise ValueError(f"max_pages deve estar entre 1 e {_MAX_PAGES}.")
    query_filters = dict(filters or {})
    unknown = set(query_filters) - {"tag", "level", "type"}
    if unknown:
        raise ValueError(
            f"Filtros Himalayas não reconhecidos: {', '.join(sorted(unknown))}."
        )
    tag = str(query_filters.get("tag") or "").strip()
    level = str(query_filters.get("level") or "").strip()
    job_type = str(query_filters.get("type") or "").strip()
    if tag and len(tag) > 140:
        raise ValueError("A palavra-chave para Himalayas é muito longa.")
    if level and level not in _LEVEL_FILTERS:
        raise ValueError("O nível profissional selecionado não é válido.")
    if job_type and job_type not in _TYPE_FILTERS:
        raise ValueError("O tipo de contratação selecionado não é válido.")

    params: dict[str, Any] = {"country": "BR", "sort": "recent"}
    if tag and "," not in tag and ";" not in tag and " ou " not in tag.casefold():
        params["q"] = tag
    if level:
        params["seniority"] = _LEVEL_FILTERS[level]
    if job_type:
        params["employment_type"] = _TYPE_FILTERS[job_type]

    current_time = now or datetime.now(UTC)
    if current_time.tzinfo is None:
        current_time = current_time.replace(tzinfo=UTC)
    owns_client = client is None
    api_client = client or httpx.Client(timeout=30.0, follow_redirects=False)
    results: list[dict[str, Any]] = []
    seen_guids: set[str] = set()
    reached_end = False
    try:
        for page in range(1, max_pages + 1):
            try:
                response = api_client.get(
                    HIMALAYAS_SEARCH_URL,
                    params={**params, "page": page},
                    headers={
                        "Accept": "application/json",
                        "User-Agent": settings.user_agent,
                    },
                )
            except httpx.HTTPError as exc:
                raise HimalayasAPIError(
                    f"Falha de comunicação com Himalayas: {exc.__class__.__name__}."
                ) from exc
            payload = _read_page(response)
            jobs = payload["jobs"]
            if not jobs:
                reached_end = True
                break
            for item in jobs:
                if not isinstance(item, dict):
                    continue
                guid = str(item.get("guid") or "").strip()
                if not guid or guid in seen_guids:
                    continue
                vacancy = _normalize_job(item, now=current_time)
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
                if level and not any(
                    value.casefold() == _LEVEL_FILTERS[level].casefold()
                    for value in (item.get("seniority") or [])
                    if isinstance(value, str)
                ):
                    continue
                if job_type and item.get("employmentType") != _TYPE_FILTERS[job_type]:
                    continue
                seen_guids.add(guid)
                results.append(vacancy)
        if reached_end:
            return results
        return HimalayasPartialResults(results)
    finally:
        if owns_client:
            api_client.close()
