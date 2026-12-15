"""Vacancy deduplication and evidence-based recruiter signal helpers."""

import hashlib
import re
import unicodedata
from datetime import UTC, datetime, timedelta
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse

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
