"""Execute auditable automatic searches across every approved source."""

from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path
from time import sleep as sleep_seconds
from typing import Any

from sqlalchemy import or_, select, update
from sqlalchemy.orm import Session, sessionmaker

from jobmatch.config import settings
from jobmatch.database import SessionLocal
from jobmatch.models import AutomationSettings, JobSource, Profile, SearchRun
from jobmatch.services.job_search import SOURCE_FETCHERS, run_manual_search
from jobmatch.services.source_policy import (
    CollectionBlockedError,
    ensure_source_collection_allowed,
)

AUTOMATION_SETTINGS_ID = 1
MINIMUM_INTERVAL = timedelta(hours=1)
AUTOMATED_MAX_PAGES = 2
MAX_KEYWORDS = 6


def normalize_automation_keywords(values: list[str]) -> list[str]:
    """Normalize and validate the bounded list of scheduled query terms."""
    normalized: list[str] = []
    seen: set[str] = set()
    for raw_value in values:
        value = " ".join(str(raw_value).split())
        if not value:
            continue
        if not 2 <= len(value) <= 80:
            raise ValueError("Cada palavra-chave deve ter entre 2 e 80 caracteres.")
        key = value.casefold()
        if key not in seen:
            normalized.append(value)
            seen.add(key)
    if not 1 <= len(normalized) <= MAX_KEYWORDS:
        raise ValueError(f"Informe entre 1 e {MAX_KEYWORDS} palavras-chave.")
    return normalized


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


def ensure_automation_settings(session: Session) -> AutomationSettings:
    """Return the singleton automation preferences row, creating it disabled."""
    automation = session.get(AutomationSettings, AUTOMATION_SETTINGS_ID)
    if automation is None:
        automation = AutomationSettings(
            id=AUTOMATION_SETTINGS_ID,
            enabled=False,
            keywords=["python", "backend", "devops", "linux"],
            last_run_status="never",
        )
        session.add(automation)
        session.flush()
    return automation


def run_scheduled_search_cycle(
    *,
    session_factory: sessionmaker[Session] = SessionLocal,
    profile_path: Path | None = None,
    now: datetime | None = None,
    search_runner: Callable[..., SearchRun] = run_manual_search,
    sleeper: Callable[[float], None] = sleep_seconds,
) -> str:
    """Run one multi-keyword pass, guarded by an atomic one-hour database claim.

    The preference is disabled by default. A cycle is claimed before network
    requests, so restarts or multiple local app processes cannot accidentally
    start another automatic pass during the same hour.
    """
    current_time = now or datetime.now(UTC)
    if current_time.tzinfo is None:
        current_time = current_time.replace(tzinfo=UTC)
    current_profile_path = profile_path or settings.storage_dir / "profile.yaml"

    with session_factory() as session:
        automation = ensure_automation_settings(session)
        session.commit()
        if not automation.enabled:
            return "disabled"

        profile = session.scalar(select(Profile).order_by(Profile.id.desc()).limit(1))
        if profile is None or profile.review_status != "approved":
            automation.enabled = False
            automation.last_run_status = "blocked"
            automation.last_run_summary = (
                "Pesquisa automática pausada: o perfil profissional não está aprovado."
            )
            session.commit()
            return "blocked"

        if not current_profile_path.is_file():
            automation.enabled = False
            automation.last_run_status = "blocked"
            automation.last_run_summary = (
                "Pesquisa automática pausada: o arquivo do perfil aprovado não foi encontrado."
            )
            session.commit()
            return "blocked"

        sources = [
            source
            for source in session.scalars(select(JobSource).order_by(JobSource.name)).all()
            if source.name in SOURCE_FETCHERS
        ]
        eligible_sources: list[JobSource] = []
        blocked_sources: list[str] = []
        skipped_enabled_sources: list[str] = []
        for source in sources:
            try:
                ensure_source_collection_allowed(
                    _source_policy_data(source),
                    now=current_time,
                    collection_scope="scheduled",
                )
            except CollectionBlockedError as exc:
                blocked_sources.append(str(exc)[:180])
                if source.enabled and source.compliance_status == "approved":
                    skipped_enabled_sources.append(source.name)
                continue
            eligible_sources.append(source)

        if not eligible_sources:
            automation.enabled = False
            automation.last_run_status = "blocked"
            automation.last_run_summary = (
                "Pesquisa automática pausada: nenhuma fonte integrada está aprovada, "
                "habilitada e com revisão válida. "
                + " | ".join(blocked_sources[:4])
            )[:2000]
            session.commit()
            return "blocked"

        try:
            keywords = normalize_automation_keywords(list(automation.keywords or []))
        except ValueError as exc:
            automation.enabled = False
            automation.last_run_status = "blocked"
            automation.last_run_summary = (
                f"Pesquisa automática pausada: configuração de termos inválida. {exc}"
            )
            session.commit()
            return "blocked"

        cutoff = current_time - MINIMUM_INTERVAL
        claim = session.execute(
            update(AutomationSettings)
            .where(
                AutomationSettings.id == AUTOMATION_SETTINGS_ID,
                AutomationSettings.enabled.is_(True),
                or_(
                    AutomationSettings.last_run_at.is_(None),
                    AutomationSettings.last_run_at <= cutoff,
                ),
            )
            .values(
                last_run_at=current_time,
                last_run_status="running",
                last_run_summary="Ciclo automático iniciado.",
            )
            .execution_options(synchronize_session=False)
        )
        session.commit()
        if claim.rowcount != 1:
            return "not_due"

        session.expire_all()
        automation = session.get(AutomationSettings, AUTOMATION_SETTINGS_ID)
        if automation is None:
            return "settings_missing"

        successful_runs = 0
        failed_runs = 0
        partial_runs = 0
        received = 0
        created = 0
        updated = 0
        failures: list[str] = []

        total_queries = len(eligible_sources) * len(keywords)
        query_index = 0
        for source in eligible_sources:
            source_max_pages = AUTOMATED_MAX_PAGES if source.name == "Jobicy" else 1
            for keyword in keywords:
                if query_index:
                    sleeper(1.0)
                query_index += 1
                start_cursor = None
                if source.name == "Jobicy":
                    expected_query = {
                        "tag": keyword,
                        "order": "match",
                        "source_name": source.name,
                        "max_pages": source_max_pages,
                    }
                    recent_source_runs = session.scalars(
                        select(SearchRun)
                        .where(
                            SearchRun.source_id == source.id,
                            SearchRun.triggered_by == "scheduled",
                        )
                        .order_by(SearchRun.created_at.desc())
                        .limit(30)
                    ).all()
                    previous_run = next(
                        (
                            previous
                            for previous in recent_source_runs
                            if previous.query_parameters == expected_query
                        ),
                        None,
                    )
                    if previous_run is not None:
                        if previous_run.status == "partial":
                            start_cursor = previous_run.cursor_out
                        elif previous_run.status == "failed":
                            start_cursor = previous_run.cursor_in

                try:
                    runner_options = {
                        "profile_path": current_profile_path,
                        "filters": {"tag": keyword, "order": "match"},
                        "source_name": source.name,
                        "max_pages": source_max_pages,
                        "now": current_time,
                        "triggered_by": "scheduled",
                    }
                    if start_cursor:
                        runner_options["start_cursor"] = start_cursor
                    run = search_runner(session, **runner_options)
                    successful_runs += 1
                    if getattr(run, "status", "completed") == "partial":
                        partial_runs += 1
                    received += run.records_received
                    created += run.postings_created
                    updated += run.postings_updated
                except Exception as exc:
                    session.rollback()
                    failed_runs += 1
                    failures.append(f"{source.name}/{keyword}: {str(exc)[:160]}")

        automation = session.get(AutomationSettings, AUTOMATION_SETTINGS_ID)
        if automation is None:
            session.rollback()
            return "settings_missing"

        if failed_runs == 0 and partial_runs == 0 and not skipped_enabled_sources:
            automation.last_run_status = "completed"
        elif successful_runs:
            automation.last_run_status = "partial"
        else:
            automation.last_run_status = "failed"

        summary = (
            f"{successful_runs}/{total_queries} consultas concluídas em "
            f"{len(eligible_sources)} fonte(s); "
            f"{received} anúncios recebidos; {created} novos; {updated} atualizados; "
            f"{partial_runs} coleta(s) parcial(is); {failed_runs} falha(s)."
        )
        if skipped_enabled_sources:
            summary += (
                " Fontes habilitadas não consultadas por restrições de coleta: "
                + ", ".join(skipped_enabled_sources)
                + ". "
                + " | ".join(blocked_sources)
            )
        if failures:
            summary = f"{summary} " + " | ".join(failures)
        automation.last_run_summary = summary[:2000]
        session.commit()
        return automation.last_run_status
