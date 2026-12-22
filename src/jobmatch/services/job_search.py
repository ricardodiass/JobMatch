"""Orchestrate approved manual vacancy searches across explicit adapters."""

from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from jobmatch.models import JobPosting, JobSource, Profile, SearchRun
from jobmatch.services.arbeitnow_adapter import fetch_arbeitnow_vacancies
from jobmatch.services.empregando_brasil_adapter import fetch_empregando_brasil_vacancies
from jobmatch.services.himalayas_adapter import fetch_himalayas_vacancies
from jobmatch.services.huork_adapter import fetch_huork_vacancies
from jobmatch.services.jobicy_adapter import fetch_jobicy_vacancies
from jobmatch.services.matching_engine import load_matching_config, score_job
from jobmatch.services.profile_matcher import load_approved_profile
from jobmatch.services.remoteok_adapter import fetch_remoteok_vacancies
from jobmatch.services.source_policy import (
    CollectionBlockedError,
    ensure_source_collection_allowed,
)
from jobmatch.services.vacancy_filters import filter_vacancies
from jobmatch.services.vacancy_repository import upsert_match_result, upsert_vacancy
from jobmatch.services.weworkremotely_adapter import fetch_weworkremotely_vacancies

# Static allowlist: no adapter can be selected from arbitrary user input.
SOURCE_FETCHERS: dict[str, Callable[..., list[dict[str, Any]]]] = {
    "Arbeitnow": fetch_arbeitnow_vacancies,
    "Himalayas": fetch_himalayas_vacancies,
    "Huork": fetch_huork_vacancies,
    "Jobicy": fetch_jobicy_vacancies,
    "Empregando Brasil": fetch_empregando_brasil_vacancies,
    "Remote OK": fetch_remoteok_vacancies,
    "We Work Remotely": fetch_weworkremotely_vacancies,
}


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
        "title": posting.title,
        "description": posting.description,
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
    source_name: str = "Jobicy",
    max_pages: int = 3,
    now: datetime | None = None,
    triggered_by: str = "manual",
    fetcher: Callable[..., list[dict[str, Any]]] | None = None,
    start_cursor: str | None = None,
) -> SearchRun:
    """Fetch a bounded result set from one approved source and persist its matches.

    A SearchRun is committed before the external request so failures remain
    auditable. Posting and match writes are atomic; a failed run never exposes
    a partially persisted batch.
    """
    if triggered_by not in {"manual", "scheduled"}:
        raise ValueError("Origem de busca inválida.")
    if source_name not in SOURCE_FETCHERS:
        raise ValueError("A plataforma selecionada não possui integração de busca.")

    current_time = now or datetime.now(UTC)
    if current_time.tzinfo is None:
        current_time = current_time.replace(tzinfo=UTC)

    profile_record = session.scalar(select(Profile).order_by(Profile.id.desc()).limit(1))
    if profile_record is None or profile_record.review_status != "approved":
        raise ValueError("Cadastre, importe e aprove seu perfil antes de pesquisar vagas.")

    profile_data = load_approved_profile(profile_path)
    matching_config = load_matching_config()

    source = session.scalar(select(JobSource).where(JobSource.name == source_name))
    if source is None:
        raise ValueError(f"A fonte {source_name} não está cadastrada no catálogo.")
    if source.enabled is not True or source.compliance_status != "approved":
        raise CollectionBlockedError(
            f"A fonte {source.name} ainda não foi aprovada e habilitada em Fontes. "
            "Nenhuma consulta foi feita."
        )
    ensure_source_collection_allowed(
        _source_policy_data(source), now=current_time, collection_scope=triggered_by
    )

    if source_name in {
        "Remote OK",
        "We Work Remotely",
        "Empregando Brasil",
    }:
        max_pages = 1

    selected_fetcher = fetcher or SOURCE_FETCHERS[source_name]
    query_parameters = {
        **filters,
        "source_name": source.name,
        "max_pages": max_pages,
    }
    previous_runs = session.scalars(
        select(SearchRun)
        .where(
            SearchRun.source_id == source.id,
            SearchRun.triggered_by == triggered_by,
            SearchRun.status == "completed",
            SearchRun.collection_complete.is_(True),
        )
        .order_by(SearchRun.created_at.desc())
        .limit(30)
    ).all()
    previous_complete_run = next(
        (
            previous
            for previous in previous_runs
            if previous.query_parameters == query_parameters
        ),
        None,
    )

    run = SearchRun(
        source_id=source.id,
        triggered_by=triggered_by,
        status="running",
        query_parameters=query_parameters,
        started_at=current_time,
        cursor_in=start_cursor,
    )
    session.add(run)
    session.commit()
    run_id = run.id

    try:
        adapter_filters = {
            key: value
            for key, value in filters.items()
            if key not in {"location", "work_mode"}
        }
        fetch_options = {
            "filters": adapter_filters,
            "max_pages": max_pages,
        }
        if start_cursor and source_name == "Jobicy":
            fetch_options["start_cursor"] = start_cursor
        if (
            source_name == "Jobicy"
            and triggered_by == "scheduled"
            and selected_fetcher is fetch_jobicy_vacancies
        ):
            fetch_options["allow_partial"] = True
        vacancies = selected_fetcher(_source_policy_data(source), **fetch_options)
        collection_is_partial = bool(getattr(vacancies, "is_partial", False))
        next_cursor = getattr(vacancies, "next_cursor", None)
        vacancies = filter_vacancies(vacancies, filters)

        created_count = 0
        updated_count = 0
        duplicate_count = 0
        posting_ids: set[int] = set()
        for vacancy in vacancies:
            result = upsert_vacancy(session, source, vacancy, now=current_time)
            if result.created:
                created_count += 1
            elif result.modified:
                updated_count += 1

            canonical_posting = result.posting
            if result.duplicate_of_id is not None:
                duplicate_count += 1
                canonical_posting = session.get(JobPosting, result.duplicate_of_id)
                if canonical_posting is None:
                    raise RuntimeError(
                        "A vaga principal de um anúncio duplicado não foi encontrada."
                    )

            posting_ids.add(canonical_posting.id)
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
        stored_run.status = "partial" if collection_is_partial else "completed"
        stored_run.posting_ids = sorted(posting_ids)
        stored_run.collection_complete = not collection_is_partial
        stored_run.cursor_out = next_cursor if collection_is_partial else None
        if not collection_is_partial and previous_complete_run is not None:
            stored_run.not_seen_posting_ids = sorted(
                set(previous_complete_run.posting_ids or []) - posting_ids
            )
        if collection_is_partial:
            stored_run.error_message = (
                "Coleta parcial: limite de páginas atingido; os anúncios recebidos "
                "foram preservados e a próxima execução poderá continuar a atualização."
            )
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
            stored_run.cursor_out = start_cursor
            stored_run.error_message = str(exc)[:2000]
            stored_run.finished_at = datetime.now(UTC)
            session.commit()
        raise
