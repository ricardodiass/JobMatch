"""Orchestrate a user-triggered Jobicy search and persist its real results."""

from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from jobmatch.models import (
    JobPosting,
    JobSource,
    Profile,
    SearchRun,
)
from jobmatch.services.jobicy_adapter import fetch_jobicy_vacancies
from jobmatch.services.matching_engine import load_matching_config, score_job
from jobmatch.services.profile_matcher import load_approved_profile
from jobmatch.services.source_policy import CollectionBlockedError
from jobmatch.services.vacancy_repository import upsert_match_result, upsert_vacancy


def _source_policy_data(source: JobSource) -> dict[str, Any]:
    return {
        "name": source.name,
        "access_method": source.access_method,
        "base_url": source.base_url,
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


def _posting_match_data(posting: JobPosting) -> dict[str, Any]:
    return {
        "technologies": posting.technologies,
        "activities": posting.activities,
        "level": posting.level,
        "work_mode": posting.work_mode,
        "locations": posting.locations,
        "education_requirements": posting.education_requirements,
    }


def run_manual_search(
    session: Session,
    *,
    profile_path: Path,
    filters: dict[str, str],
    max_pages: int = 3,
    now: datetime | None = None,
    triggered_by: str = "manual",
    fetcher: Callable[..., list[dict[str, Any]]] = fetch_jobicy_vacancies,
) -> SearchRun:
    """Fetch a bounded Jobicy result set and persist vacancies and matches.

    A SearchRun is committed before the external request so failures remain
    auditable. Posting and match writes are atomic; a failed run never exposes
    a partially persisted batch.
    """
    if triggered_by not in {"manual", "scheduled"}:
        raise ValueError("Origem de busca inválida.")
    current_time = now or datetime.now(UTC)
    if current_time.tzinfo is None:
        current_time = current_time.replace(tzinfo=UTC)

    profile_record = session.scalar(select(Profile).order_by(Profile.id.desc()).limit(1))
    if profile_record is None or profile_record.review_status != "approved":
        raise ValueError("Cadastre, importe e aprove seu perfil antes de pesquisar vagas.")

    profile_data = load_approved_profile(profile_path)
    matching_config = load_matching_config()

    source = session.scalar(select(JobSource).where(JobSource.name == "Jobicy"))
    if source is None:
        raise ValueError("A fonte Jobicy não está cadastrada no catálogo.")
    if source.enabled is not True or source.compliance_status != "approved":
        raise CollectionBlockedError(
            "A fonte Jobicy ainda não foi aprovada e habilitada em Fontes. "
            "Nenhuma consulta foi feita."
        )

    query_parameters = {**filters, "max_pages": max_pages}
    run = SearchRun(
        source_id=source.id,
        triggered_by=triggered_by,
        status="running",
        query_parameters=query_parameters,
        started_at=current_time,
    )
    session.add(run)
    session.commit()
    run_id = run.id

    try:
        vacancies = fetcher(
            _source_policy_data(source),
            filters=filters,
            max_pages=max_pages,
        )

        created_count = 0
        updated_count = 0
        duplicate_count = 0
        for vacancy in vacancies:
            result = upsert_vacancy(session, source, vacancy, now=current_time)
            if result.created:
                created_count += 1
            else:
                updated_count += 1

            canonical_posting = result.posting
            if result.duplicate_of_id is not None:
                duplicate_count += 1
                canonical_posting = session.get(JobPosting, result.duplicate_of_id)
                if canonical_posting is None:
                    raise RuntimeError(
                        "A vaga principal de um anúncio duplicado não foi encontrada."
                    )

            match_data = score_job(
                profile_data,
                _posting_match_data(canonical_posting),
                config=matching_config,
            )
            upsert_match_result(
                session,
                profile_id=profile_record.id,
                posting_id=canonical_posting.id,
                result=match_data,
                now=current_time,
            )

        stored_run = session.get(SearchRun, run_id)
        if stored_run is None:
            raise RuntimeError("O registro da execução de busca desapareceu.")
        stored_run.status = "completed"
        stored_run.records_received = len(vacancies)
        stored_run.postings_created = created_count
        stored_run.postings_updated = updated_count
        stored_run.duplicates_detected = duplicate_count
        stored_run.finished_at = datetime.now(UTC)
        session.commit()
        return stored_run

    except CollectionBlockedError as exc:
        session.rollback()
        stored_run = session.get(SearchRun, run_id)
        if stored_run is not None:
            stored_run.status = "blocked"
            stored_run.error_message = str(exc)[:2000]
            stored_run.finished_at = datetime.now(UTC)
            session.commit()
        raise
    except Exception as exc:
        session.rollback()
        stored_run = session.get(SearchRun, run_id)
        if stored_run is not None:
            stored_run.status = "failed"
            stored_run.error_message = str(exc)[:2000]
            stored_run.finished_at = datetime.now(UTC)
            session.commit()
        raise
