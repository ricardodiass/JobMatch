"""Execute one auditable automatic Jobicy search pass per hour."""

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
from jobmatch.services.job_search import run_manual_search
from jobmatch.services.source_policy import (
    CollectionBlockedError,
    ensure_source_collection_allowed,
)

AUTOMATION_SETTINGS_ID = 1
MINIMUM_INTERVAL = timedelta(hours=1)
AUTOMATED_MAX_PAGES = 2
MAX_KEYWORDS = 6


def normalize_automation_keywords(values: list[str]) -> list[str]:
    """Normalize and validate the bounded list of scheduled Jobicy query terms."""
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
            automation.last_run_status = "blocked"
            automation.last_run_summary = "Perfil profissional ainda não aprovado."
            session.commit()
            return "blocked"

        if not current_profile_path.is_file():
            automation.last_run_status = "blocked"
            automation.last_run_summary = "Arquivo do perfil aprovado não foi encontrado."
            session.commit()
            return "blocked"

        source = session.scalar(select(JobSource).where(JobSource.name == "Jobicy"))
        if source is None:
            automation.last_run_status = "blocked"
            automation.last_run_summary = "Fonte Jobicy não cadastrada."
            session.commit()
            return "blocked"

        try:
            ensure_source_collection_allowed(
                _source_policy_data(source),
                now=current_time,
            )
        except CollectionBlockedError as exc:
            automation.last_run_status = "blocked"
            automation.last_run_summary = str(exc)[:1000]
            session.commit()
            return "blocked"

        try:
            keywords = normalize_automation_keywords(list(automation.keywords or []))
        except ValueError as exc:
            automation.last_run_status = "blocked"
            automation.last_run_summary = str(exc)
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
        )
        session.commit()
        if claim.rowcount != 1:
            return "not_due"

        session.expire_all()
        automation = session.get(AutomationSettings, AUTOMATION_SETTINGS_ID)
        if automation is None:
            return "settings_missing"

        profile_id = profile.id
        source_id = source.id
        del profile_id, source_id  # The search service independently reloads approved state.
        successful_runs = 0
        failed_runs = 0
        received = 0
        created = 0
        updated = 0
        failures: list[str] = []

        for index, keyword in enumerate(keywords):
            if index:
                sleeper(1.0)
            try:
                run = search_runner(
                    session,
                    profile_path=current_profile_path,
                    filters={"tag": keyword, "order": "match"},
                    max_pages=AUTOMATED_MAX_PAGES,
                    now=current_time,
                    triggered_by="scheduled",
                )
                successful_runs += 1
                received += run.records_received
                created += run.postings_created
                updated += run.postings_updated
            except Exception as exc:
                session.rollback()
                failed_runs += 1
                failures.append(f"{keyword}: {str(exc)[:180]}")

        automation = session.get(AutomationSettings, AUTOMATION_SETTINGS_ID)
        if automation is None:
            session.rollback()
            return "settings_missing"

        if failed_runs == 0:
            automation.last_run_status = "completed"
        elif successful_runs:
            automation.last_run_status = "partial"
        else:
            automation.last_run_status = "failed"

        summary = (
            f"{successful_runs}/{len(keywords)} consultas concluídas; "
            f"{received} anúncios recebidos; {created} novos; {updated} atualizados; "
            f"{failed_runs} falha(s)."
        )
        if failures:
            summary = f"{summary} " + " | ".join(failures)
        automation.last_run_summary = summary[:2000]
        session.commit()
        return automation.last_run_status
