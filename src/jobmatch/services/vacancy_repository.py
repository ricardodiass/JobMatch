"""Persist normalized vacancy records and explainable compatibility results."""

from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal, InvalidOperation
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from jobmatch.models import JobMatchResult, JobMatchSnapshot, JobPosting, JobSource
from jobmatch.services.source_policy import ensure_source_collection_allowed
from jobmatch.services.vacancy_identity import (
    are_likely_duplicates,
    build_duplicate_fingerprint,
    classify_recruiter_signal,
    normalize_job_url,
)


@dataclass(frozen=True)
class VacancyUpsertResult:
    """Outcome of inserting or refreshing a vacancy."""

    posting: JobPosting
    created: bool
    duplicate_of_id: int | None
    modified: bool = False


def _as_datetime(value: datetime | str | None) -> datetime | None:
    if value is None or value == "":
        return None
    if isinstance(value, str):
        try:
            value = datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError as exc:
            raise ValueError(f"Data inválida recebida da fonte: {value}") from exc
    if value.tzinfo is None:
        value = value.replace(tzinfo=UTC)
    return value


def _as_decimal(value: Any, field_name: str) -> Decimal | None:
    if value is None or value == "":
        return None
    try:
        result = Decimal(str(value))
    except (InvalidOperation, ValueError) as exc:
        raise ValueError(f"Valor inválido para {field_name}.") from exc
    if not result.is_finite() or result < 0:
        raise ValueError(f"{field_name} deve ser um número não negativo.")
    return result


def _as_string_list(value: Any) -> list[str]:
    if value is None:
        return []
    if isinstance(value, str):
        return [part.strip() for part in value.split(";") if part.strip()]
    if isinstance(value, list):
        return [str(part).strip() for part in value if part is not None and str(part).strip()]
    raise ValueError("Campos de lista da vaga devem ser textos ou listas de textos.")


def _source_policy_data(source: JobSource) -> dict[str, Any]:
    return {
        "name": source.name,
        "access_method": source.access_method,
        "enabled": source.enabled,
        "compliance_status": source.compliance_status,
        "documentation_url": source.documentation_url,
        "terms_url": source.terms_url,
        "robots_url": source.robots_url,
        "robots_target_url": source.robots_target_url,
        "robots_check_status": source.robots_check_status,
        "robots_checked_at": source.robots_checked_at,
        "robots_checked_path": source.robots_checked_path,
        "terms_reviewed_at": source.terms_reviewed_at,
        "last_compliance_check_at": source.last_compliance_check_at,
    }


def upsert_vacancy(
    session: Session,
    source: JobSource,
    payload: dict[str, Any],
    *,
    now: datetime | None = None,
) -> VacancyUpsertResult:
    """Insert or refresh one normalized vacancy after the source policy gate.

    The caller controls commit/rollback so a full source fetch can be stored atomically.
    """
    current_time = now or datetime.now(UTC)
    if current_time.tzinfo is None:
        current_time = current_time.replace(tzinfo=UTC)
    ensure_source_collection_allowed(_source_policy_data(source), now=current_time)

    if source.id is None:
        raise ValueError("A fonte precisa estar persistida antes de importar vagas.")

    external_id = str(payload.get("external_id") or "").strip()
    title = str(payload.get("title") or "").strip()
    if not external_id or len(external_id) > 180:
        raise ValueError("A vaga precisa de um identificador externo válido (até 180 caracteres).")
    if not title or len(title) > 255:
        raise ValueError("A vaga precisa de um título válido (até 255 caracteres).")

    job_url = normalize_job_url(str(payload.get("job_url") or ""))
    if not job_url:
        raise ValueError("A vaga precisa de um link HTTP/HTTPS válido.")
    raw_application_url = payload.get("application_url")
    application_url = None
    if raw_application_url:
        application_url = normalize_job_url(str(raw_application_url))
        if not application_url:
            raise ValueError("O link de candidatura informado é inválido.")

    company_name = str(payload.get("company_name") or "Não informado").strip()
    locations = _as_string_list(payload.get("locations"))
    location_label = str(
        payload.get("location_label") or ", ".join(locations) or ""
    ).strip() or None
    salary_min = _as_decimal(payload.get("salary_min"), "Salário mínimo")
    salary_max = _as_decimal(payload.get("salary_max"), "Salário máximo")
    if salary_min is not None and salary_max is not None and salary_min > salary_max:
        raise ValueError("O salário mínimo não pode ser maior que o salário máximo.")

    published_at = _as_datetime(payload.get("published_at"))
    source_updated_at = _as_datetime(payload.get("source_updated_at"))
    recruiter_activity_checked_at = _as_datetime(
        payload.get("recruiter_activity_checked_at")
    )
    recruiter_name = str(payload.get("recruiter_name") or "").strip() or None
    recruiter_activity_evidence = (
        str(payload.get("recruiter_activity_evidence") or "").strip() or None
    )
    recruiter_activity_source_url = (
        normalize_job_url(str(payload.get("recruiter_activity_source_url") or ""))
        or None
    )
    if payload.get("recruiter_activity_source_url") and not recruiter_activity_source_url:
        raise ValueError("O link da evidência pública do recrutador é inválido.")

    recruiter_signal_status = classify_recruiter_signal(
        recruiter_name=recruiter_name,
        activity_evidence=recruiter_activity_evidence,
        activity_source_url=recruiter_activity_source_url,
        activity_checked_at=recruiter_activity_checked_at,
        now=current_time,
    )

    availability_status = str(payload.get("availability_status") or "unknown")
    if availability_status not in {"active", "closed", "unknown"}:
        raise ValueError("Status de disponibilidade da vaga inválido.")

    duplicate_fingerprint = build_duplicate_fingerprint(
        title=title,
        company_name=company_name,
        location=location_label,
        job_url=job_url,
        application_url=application_url,
    )
    values: dict[str, Any] = {
        "duplicate_fingerprint": duplicate_fingerprint,
        "title": title,
        "company_name": company_name,
        "description": str(payload.get("description") or ""),
        "job_url": job_url,
        "application_url": application_url,
        "location_label": location_label,
        "locations": locations,
        "work_mode": payload.get("work_mode"),
        "level": payload.get("level"),
        "technologies": _as_string_list(payload.get("technologies")),
        "activities": _as_string_list(payload.get("activities")),
        "education_requirements": _as_string_list(
            payload.get("education_requirements")
        ),
        "salary_min": salary_min,
        "salary_max": salary_max,
        "salary_currency": payload.get("salary_currency"),
        "published_at": published_at,
        "source_updated_at": source_updated_at,
        "last_seen_at": current_time,
        "availability_status": availability_status,
        "availability_evidence": payload.get("availability_evidence"),
        "recruiter_name": recruiter_name,
        "recruiter_profile_url": payload.get("recruiter_profile_url"),
        "recruiter_signal_status": recruiter_signal_status,
        "recruiter_activity_evidence": recruiter_activity_evidence,
        "recruiter_activity_source_url": recruiter_activity_source_url,
        "recruiter_activity_checked_at": recruiter_activity_checked_at,
        "raw_payload": payload.get("raw_payload") or {},
    }

    existing = session.scalar(
        select(JobPosting).where(
            JobPosting.source_id == source.id,
            JobPosting.external_id == external_id,
        )
    )
    if existing is not None:
        # Unknown is not evidence: keep the last verified status and evidence.
        if availability_status == "unknown" and existing.availability_status != "unknown":
            values["availability_status"] = existing.availability_status
            values["availability_evidence"] = existing.availability_evidence
        modified = any(
            getattr(existing, field) != value
            for field, value in values.items()
            if field != "last_seen_at"
        )
        for field, value in values.items():
            setattr(existing, field, value)
        session.flush()
        return VacancyUpsertResult(
            existing,
            False,
            existing.duplicate_of_id,
            modified,
        )

    duplicate = session.scalar(
        select(JobPosting)
        .where(
            JobPosting.duplicate_fingerprint == duplicate_fingerprint,
            JobPosting.duplicate_of_id.is_(None),
        )
        .order_by(JobPosting.id.asc())
        .limit(1)
    )
    if duplicate is None:
        # Different providers often wrap the same opening in different URLs.
        # Compare only a bounded set of canonical records and require strong
        # company/title agreement before linking the new listing.
        candidate_payload = {
            "title": title,
            "company_name": company_name,
            "location_label": location_label,
            "locations": locations,
            "published_at": published_at,
        }
        candidates = session.scalars(
            select(JobPosting)
            .where(
                JobPosting.duplicate_of_id.is_(None),
                JobPosting.source_id != source.id,
            )
            .order_by(JobPosting.last_seen_at.desc())
            .limit(500)
        ).all()
        duplicate = next(
            (
                candidate
                for candidate in candidates
                if are_likely_duplicates(
                    candidate_payload,
                    {
                        "title": candidate.title,
                        "company_name": candidate.company_name,
                        "location_label": candidate.location_label,
                        "locations": candidate.locations,
                        "published_at": candidate.published_at,
                    },
                )
            ),
            None,
        )
    posting = JobPosting(
        source_id=source.id,
        external_id=external_id,
        duplicate_of_id=duplicate.id if duplicate else None,
        **values,
    )
    session.add(posting)
    session.flush()
    return VacancyUpsertResult(
        posting=posting,
        created=True,
        duplicate_of_id=posting.duplicate_of_id,
    )


def upsert_match_result(
    session: Session,
    *,
    profile_id: int,
    posting_id: int,
    result: dict[str, Any],
    now: datetime | None = None,
) -> JobMatchResult:
    """Insert or refresh a persisted compatibility result."""
    try:
        score = Decimal(str(result["score"]))
    except (KeyError, InvalidOperation, ValueError) as exc:
        raise ValueError("Resultado de compatibilidade sem nota válida.") from exc
    if not score.is_finite() or not 0 <= score <= 100:
        raise ValueError("A nota de compatibilidade deve estar entre 0 e 100.")

    explanation = str(result.get("explanation") or "").strip()
    if not explanation:
        raise ValueError("O resultado precisa conter uma explicação.")

    values = {
        "score": score,
        "criterion_scores": result.get("criterion_scores") or {},
        "requirements_met": result.get("requirements_met") or [],
        "requirements_missing": result.get("requirements_missing") or [],
        "activity_keywords_matched": result.get("activity_keywords_matched") or [],
        "activity_keywords_missing": result.get("activity_keywords_missing") or [],
        "explanation": explanation,
        "evaluated_at": now or datetime.now(UTC),
    }
    existing = session.scalar(
        select(JobMatchResult).where(
            JobMatchResult.profile_id == profile_id,
            JobMatchResult.job_posting_id == posting_id,
        )
    )
    snapshot_needed = existing is None or any(
        getattr(existing, field) != value
        for field, value in values.items()
        if field != "evaluated_at"
    )
    if existing is None:
        existing = JobMatchResult(
            profile_id=profile_id,
            job_posting_id=posting_id,
            **values,
        )
        session.add(existing)
    else:
        for field, value in values.items():
            setattr(existing, field, value)

    session.flush()
    if snapshot_needed:
        metadata = values["criterion_scores"].get("metadata", {})
        session.add(
            JobMatchSnapshot(
                profile_id=profile_id,
                job_posting_id=posting_id,
                score=score,
                criterion_scores=values["criterion_scores"],
                requirements_met=values["requirements_met"],
                requirements_missing=values["requirements_missing"],
                activity_keywords_matched=values["activity_keywords_matched"],
                activity_keywords_missing=values["activity_keywords_missing"],
                explanation=explanation,
                matching_version=int(
                    result.get("matching_version") or metadata.get("version") or 1
                ),
                profile_fingerprint=metadata.get("profile_fingerprint"),
                config_fingerprint=metadata.get("config_fingerprint"),
                evaluated_at=values["evaluated_at"],
            )
        )
    session.flush()
    return existing
