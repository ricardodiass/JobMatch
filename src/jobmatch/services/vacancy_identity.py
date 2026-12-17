"""Vacancy deduplication and evidence-based recruiter signal helpers."""

import hashlib
import re
import unicodedata
from datetime import UTC, datetime, timedelta
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse

_SENIORITY_TOKENS = {
    "estagio", "estagiario", "intern", "internship", "trainee",
    "junior", "jr", "pleno", "mid", "senior", "sr",
}
_COMPANY_SUFFIXES = {"ltda", "sa", "s a", "inc", "llc", "l l c", "corp", "corporation"}


TRACKING_PARAMETERS = {
    "fbclid",
    "gclid",
    "gh_src",
    "ref",
    "source",
    "tracking",
}


def normalize_text(value: str | None) -> str:
    """Normalize text for deterministic duplicate comparison."""
    if not value:
        return ""
    decomposed = unicodedata.normalize("NFKD", value.casefold())
    without_marks = "".join(char for char in decomposed if not unicodedata.combining(char))
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9]+", " ", without_marks)).strip()


def normalize_job_url(value: str | None) -> str:
    """Remove common tracking parameters while preserving job-identifying query values."""
    if not value:
        return ""
    parsed = urlparse(value.strip())
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        return ""

    query = [
        (key, item)
        for key, item in parse_qsl(parsed.query, keep_blank_values=True)
        if not key.casefold().startswith("utm_") and key.casefold() not in TRACKING_PARAMETERS
    ]
    normalized_path = parsed.path.rstrip("/") or "/"
    return urlunparse(
        (
            parsed.scheme.casefold(),
            parsed.netloc.casefold(),
            normalized_path,
            "",
            urlencode(sorted(query)),
            "",
        )
    )


def build_duplicate_fingerprint(
    *,
    title: str,
    company_name: str,
    location: str | None = None,
    job_url: str | None = None,
    application_url: str | None = None,
) -> str:
    """Build a stable SHA-256 key for duplicate detection across source listings."""
    normalized_urls = sorted(
        filter(None, {normalize_job_url(job_url), normalize_job_url(application_url)})
    )
    if normalized_urls:
        identity = "|".join(normalized_urls)
    else:
        identity = "|".join(
            [
                normalize_text(title),
                normalize_text(company_name),
                normalize_text(location),
            ]
        )
    return hashlib.sha256(identity.encode("utf-8")).hexdigest()


def _title_tokens(value: str | None) -> set[str]:
    """Return a title signature without common seniority labels."""
    return {
        token
        for token in normalize_text(value).split()
        if token not in _SENIORITY_TOKENS and len(token) > 1
    }


def _company_signature(value: str | None) -> str:
    tokens = normalize_text(value).split()
    if len(tokens) >= 2 and tokens[-2:] == ["s", "a"]:
        tokens = tokens[:-2]
    while tokens and tokens[-1] in {"ltda", "inc", "llc", "corp", "corporation"}:
        tokens.pop()
    return " ".join(tokens)


def _as_datetime(value: datetime | str | None) -> datetime | None:
    if value is None or value == "":
        return None
    if isinstance(value, str):
        try:
            value = datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError:
            return None
    if value.tzinfo is None:
        value = value.replace(tzinfo=UTC)
    return value


def are_likely_duplicates(
    first: dict,
    second: dict,
    *,
    max_publication_gap_days: int = 14,
) -> bool:
    """Conservatively identify cross-source duplicates with different URLs.

    Company and normalized title must strongly agree. Location conflicts or
    publication dates more than two weeks apart prevent automatic grouping.
    Missing location/date information is treated as unknown, not as a conflict.
    """
    first_company = _company_signature(str(first.get("company_name") or ""))
    second_company = _company_signature(str(second.get("company_name") or ""))
    if not first_company or first_company == "nao informado" or first_company != second_company:
        return False

    first_title = _title_tokens(str(first.get("title") or ""))
    second_title = _title_tokens(str(second.get("title") or ""))
    if len(first_title) < 2 or len(second_title) < 2:
        return False
    title_overlap = len(first_title & second_title) / len(first_title | second_title)
    if title_overlap < 0.8:
        return False

    first_location = normalize_text(
        str(first.get("location_label") or " ".join(first.get("locations") or []))
    )
    second_location = normalize_text(
        str(second.get("location_label") or " ".join(second.get("locations") or []))
    )
    if first_location and second_location:
        first_location_tokens = set(first_location.split())
        second_location_tokens = set(second_location.split())
        location_overlap = len(first_location_tokens & second_location_tokens) / len(
            first_location_tokens | second_location_tokens
        )
        if location_overlap < 0.6:
            return False

    first_published = _as_datetime(first.get("published_at"))
    second_published = _as_datetime(second.get("published_at"))
    if first_published and second_published:
        if abs(first_published - second_published) > timedelta(
            days=max_publication_gap_days
        ):
            return False

    return True


def classify_recruiter_signal(
    *,
    recruiter_name: str | None,
    activity_evidence: str | None,
    activity_source_url: str | None,
    activity_checked_at: datetime | None,
    now: datetime | None = None,
    recent_window_days: int = 30,
) -> str:
    """Classify only documented public signals; never infer recruiter activity from a job ad."""
    if activity_evidence and activity_source_url and activity_checked_at:
        current_time = now or datetime.now(UTC)
        checked_time = activity_checked_at
        if checked_time.tzinfo is None:
            checked_time = checked_time.replace(tzinfo=UTC)
        if current_time.tzinfo is None:
            current_time = current_time.replace(tzinfo=UTC)
        age = current_time - checked_time
        if timedelta(0) <= age <= timedelta(days=recent_window_days):
            return "recent_public_signal"

    if recruiter_name and recruiter_name.strip():
        return "identified"
    if activity_checked_at is not None:
        return "not_observed"
    return "unknown"
