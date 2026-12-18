"""Compliant client for the public We Work Remotely DevOps RSS feed."""

import re
import xml.etree.ElementTree as ET
from collections.abc import Mapping
from datetime import UTC
from email.utils import parsedate_to_datetime
from html.parser import HTMLParser
from typing import Any
from urllib.parse import urlparse

import httpx

from jobmatch.config import settings
from jobmatch.services.profile_builder import SKILL_PATTERNS
from jobmatch.services.search_query import search_query_matches
from jobmatch.services.source_policy import ensure_source_collection_allowed

WEWORKREMOTELY_RSS_URL = (
    "https://weworkremotely.com/categories/remote-devops-sysadmin-jobs.rss"
)
_MAX_PAGES = 1
_MAX_FEED_BYTES = 10 * 1024 * 1024
_DESCRIPTION_LIMIT = 500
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


class WeWorkRemotelyFeedError(RuntimeError):
    """Raised when the official We Work Remotely RSS feed is invalid or unavailable."""


class _DescriptionParser(HTMLParser):
    """Extract a compact text excerpt while ignoring scripts and styles."""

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
    if (parsed.scheme, parsed.netloc, parsed.path) != (
        "https",
        "weworkremotely.com",
        "",
    ):
        raise WeWorkRemotelyFeedError(
            "A URL configurada para We Work Remotely não é a origem oficial."
        )
    if source.get("robots_target_url") != WEWORKREMOTELY_RSS_URL:
        raise WeWorkRemotelyFeedError(
            "O endpoint aprovado no robots.txt não corresponde ao feed oficial DevOps."
        )


def _official_job_url(value: Any) -> str:
    raw_url = str(value or "").strip()
    parsed = urlparse(raw_url)
    try:
        valid_port = parsed.port is None
    except ValueError:
        valid_port = False
    if (
        parsed.scheme != "https"
        or parsed.hostname != "weworkremotely.com"
        or not valid_port
        or parsed.username is not None
        or parsed.password is not None
        or not parsed.path.startswith("/remote-jobs/")
        or len(parsed.path.strip("/").split("/")) < 2
    ):
        raise WeWorkRemotelyFeedError(
            "We Work Remotely retornou um anúncio sem link HTTPS oficial válido."
        )
    return raw_url


def _child_text(item: ET.Element, name: str) -> str:
    for child in item:
        if child.tag.rsplit("}", 1)[-1].casefold() == name.casefold():
            return (child.text or "").strip()
    return ""


def _published_at(value: str) -> str | None:
    if not value.strip():
        return None
    try:
        parsed = parsedate_to_datetime(value)
    except (TypeError, ValueError, OverflowError):
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=UTC)
    return parsed.astimezone(UTC).isoformat()


def _normalize_job(item: ET.Element) -> dict[str, Any]:
    raw_title = _child_text(item, "title")
    company_name, separator, title = raw_title.partition(": ")
    if not separator or not company_name.strip() or not title.strip():
        company_name = "Não informado"
        title = raw_title
    company_name = company_name.strip()
    title = title.strip()
    if not title:
        raise WeWorkRemotelyFeedError("We Work Remotely retornou um anúncio sem título.")

    job_url = _official_job_url(_child_text(item, "link"))
    external_id = urlparse(job_url).path.rstrip("/").split("/")[-1]
    if not external_id:
        raise WeWorkRemotelyFeedError("O anúncio da We Work Remotely não possui identificador.")

    description_html = _child_text(item, "description")
    description = _plain_text(description_html)[:_DESCRIPTION_LIMIT]
    region = _child_text(item, "region")
    country = _child_text(item, "country")
    state = _child_text(item, "state")
    category = _child_text(item, "category")
    job_type = _child_text(item, "type")
    raw_skills = _child_text(item, "skills")
    skills = [skill.strip() for skill in raw_skills.split(",") if skill.strip()]
    locations = [value for value in (region, state, country) if value]
    location_label = ", ".join(dict.fromkeys(locations)) or "Remoto"
    searchable_text = " ".join(
        (title, company_name, description, category, job_type, *skills)
    )

    level = next(
        (
            normalized
            for normalized, terms in _ALLOWED_LEVELS.items()
            if _has_term(searchable_text, terms)
        ),
        None,
    )
    activities = [value for value in (category, job_type) if value]
    activities.extend(skills[:30])

    return {
        "external_id": external_id,
        "title": title,
        "company_name": company_name,
        "description": description,
        "job_url": job_url,
        "application_url": job_url,
        "location_label": location_label,
        "locations": locations,
        "work_mode": "remoto",
        "level": level,
        "technologies": _extract_technologies(searchable_text),
        "activities": activities,
        "education_requirements": [],
        "salary_min": None,
        "salary_max": None,
        "salary_currency": None,
        "published_at": _published_at(_child_text(item, "pubDate")),
        "source_updated_at": None,
        "availability_status": "unknown",
        "availability_evidence": None,
        "raw_payload": {
            "category": category,
            "type": job_type,
            "region": region,
            "country": country,
            "state": state,
            "skills": skills[:30],
            "source_feed": WEWORKREMOTELY_RSS_URL,
        },
    }


def _matches_filters(
    vacancy: Mapping[str, Any],
    filters: Mapping[str, str],
) -> bool:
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


def fetch_weworkremotely_vacancies(
    source: Mapping[str, Any],
    *,
    filters: Mapping[str, str] | None = None,
    max_pages: int = 1,
    client: httpx.Client | None = None,
) -> list[dict[str, Any]]:
    """Fetch one reviewed RSS feed and filter compact, normalized records locally."""
    _validate_source(source)
    if max_pages != _MAX_PAGES:
        raise ValueError("max_pages deve ser igual a 1 para We Work Remotely.")

    query_filters = dict(filters or {})
    unknown = set(query_filters) - {"tag", "level", "type"}
    if unknown:
        raise ValueError(
            "Filtros We Work Remotely não reconhecidos: "
            f"{', '.join(sorted(unknown))}."
        )

    tag = str(query_filters.get("tag") or "").strip()
    if not 2 <= len(tag) <= 140:
        raise ValueError("Informe uma palavra-chave válida para a busca We Work Remotely.")
    level = str(query_filters.get("level") or "").strip()
    if level and level not in _ALLOWED_LEVELS:
        raise ValueError("O nível profissional selecionado não é válido.")
    job_type = str(query_filters.get("type") or "").strip()
    if job_type and job_type not in _ALLOWED_TYPES:
        raise ValueError("O tipo de contratação selecionado não é válido.")

    owns_client = client is None
    feed_client = client or httpx.Client(timeout=25.0, follow_redirects=False)
    try:
        try:
            with feed_client.stream(
                "GET",
                WEWORKREMOTELY_RSS_URL,
                headers={
                    "Accept": "application/rss+xml, application/xml;q=0.9",
                    "User-Agent": settings.user_agent,
                },
            ) as response:
                if response.history or 300 <= response.status_code < 400:
                    raise WeWorkRemotelyFeedError(
                        "We Work Remotely redirecionou o feed; a consulta foi interrompida."
                    )
                if response.status_code >= 400:
                    raise WeWorkRemotelyFeedError(
                        f"We Work Remotely respondeu HTTP {response.status_code}."
                    )
                content_type = response.headers.get("content-type", "").casefold()
                if "xml" not in content_type and "rss" not in content_type:
                    raise WeWorkRemotelyFeedError(
                        "We Work Remotely retornou conteúdo que não é XML/RSS."
                    )

                feed_payload = bytearray()
                for chunk in response.iter_bytes():
                    feed_payload.extend(chunk)
                    if len(feed_payload) > _MAX_FEED_BYTES:
                        raise WeWorkRemotelyFeedError(
                            "O feed We Work Remotely excedeu o limite de 10 MiB."
                        )
        except httpx.HTTPError as exc:
            raise WeWorkRemotelyFeedError(
                "Falha de comunicação com We Work Remotely: "
                f"{exc.__class__.__name__}."
            ) from exc

        try:
            root = ET.fromstring(feed_payload)
        except ET.ParseError as exc:
            raise WeWorkRemotelyFeedError(
                "We Work Remotely retornou um XML/RSS inválido."
            ) from exc

        if root.tag.rsplit("}", 1)[-1].casefold() != "rss":
            raise WeWorkRemotelyFeedError(
                "A resposta We Work Remotely não contém um feed RSS."
            )
        items = [
            element
            for element in root.iter()
            if element.tag.rsplit("}", 1)[-1].casefold() == "item"
        ]

        results: list[dict[str, Any]] = []
        seen_ids: set[str] = set()
        for item in items:
            vacancy = _normalize_job(item)
            external_id = vacancy["external_id"]
            if external_id in seen_ids or not _matches_filters(vacancy, query_filters):
                continue
            seen_ids.add(external_id)
            results.append(vacancy)
        return results
    finally:
        if owns_client:
            feed_client.close()
