"""Profile intake, import and review routes for the local web interface."""

from collections import Counter
from datetime import UTC, datetime, timedelta
from decimal import Decimal, InvalidOperation
from pathlib import Path
from urllib.parse import quote, urlencode

import httpx
import yaml
from fastapi import APIRouter, Depends, File, Form, Request, UploadFile
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse, Response
from sqlalchemy import String, and_, case, cast, func, or_, select
from sqlalchemy.orm import Session
from starlette.templating import Jinja2Templates

from jobmatch.config import settings
from jobmatch.database import get_db
from jobmatch.models import (
    AutomationSettings,
    AvailabilityCheckRun,
    JobApplication,
    JobMatchResult,
    JobPosting,
    JobSource,
    Profile,
    SearchBatch,
    SearchRun,
)
from jobmatch.services.application_tracker import (
    APPLICATION_PRIORITIES,
    APPLICATION_STATUSES,
    delete_application,
    save_application,
    update_application,
)
from jobmatch.services.automation_scheduler import AVAILABILITY_SCHEDULER_JOB_ID
from jobmatch.services.batch_search import run_multi_source_search
from jobmatch.services.github_importer import import_public_github_profile
from jobmatch.services.job_search import SOURCE_FETCHERS, run_manual_search
from jobmatch.services.jobicy_status_sync import refresh_jobicy_availability
from jobmatch.services.profile_builder import build_profile_draft, serialize_profile_yaml
from jobmatch.services.profile_feedback import build_profile_feedback
from jobmatch.services.profile_input import (
    normalize_github_profile_url,
    store_resume,
    validate_resume_file,
)
from jobmatch.services.profile_matcher import recalculate_profile_matches
from jobmatch.services.resume_parser import extract_resume_text
from jobmatch.services.robots_inspector import inspect_robots_policy
from jobmatch.services.scheduled_availability import MINIMUM_AVAILABILITY_INTERVAL
from jobmatch.services.scheduled_search import (
    MINIMUM_INTERVAL,
    ensure_automation_settings,
    normalize_automation_keywords,
)
from jobmatch.services.source_policy import (
    CollectionBlockedError,
    ensure_source_collection_allowed,
)
from jobmatch.web.formatters import (
    decode_entities,
    format_level,
    format_local_datetime,
    format_location,
    format_match_criteria,
    format_number,
    format_plural,
    format_relative_date,
    format_relative_days,
    format_salary,
    salary_tooltip,
)

router = APIRouter()
PROJECT_ROOT = Path(__file__).resolve().parents[3]
def _csrf_context(request: Request) -> dict[str, str]:
    """Expose the per-request CSRF token to every server-rendered form."""
    return {"csrf_token": getattr(request.state, "csrf_token", "")}


templates = Jinja2Templates(
    directory=str(PROJECT_ROOT / "templates"),
    context_processors=[_csrf_context],
)
templates.env.filters.update({
    "html_text": decode_entities,
    "salary": format_salary,
    "salary_tooltip": salary_tooltip,
    "location_label": format_location,
    "level_label": format_level,
    "number": format_number,
    "plural": format_plural,
    "relative_days": format_relative_days,
    "relative_date": format_relative_date,
    "local_datetime": format_local_datetime,
    "match_criteria": format_match_criteria,
})


STALE_UNAPPROVED_PROFILE_SUMMARY = "Perfil profissional ainda não aprovado."


def _development_skill_recommendations(
    db: Session,
    profile_id: int,
    *,
    limit: int = 5,
) -> list[dict[str, str | int]]:
    """Rank missing skills from recent, well-covered compatible vacancies."""
    development_rows = db.execute(
        select(JobMatchResult, JobPosting)
        .join(JobPosting, JobMatchResult.job_posting_id == JobPosting.id)
        .where(
            JobMatchResult.profile_id == profile_id,
            JobMatchResult.score >= 60,
            JobPosting.duplicate_of_id.is_(None),
            JobPosting.availability_status.in_(["active", "unknown"]),
        )
        .order_by(JobMatchResult.score.desc(), JobPosting.first_seen_at.desc())
        .limit(20)
    ).all()
    skill_frequency: Counter[str] = Counter()
    for result, _posting in development_rows:
        coverage = float(
            ((result.criterion_scores or {}).get("metadata") or {}).get(
                "data_coverage", 0
            )
        )
        if coverage < 40:
            continue
        skill_frequency.update(
            {
                str(skill).strip()
                for skill in result.requirements_missing or []
                if str(skill).strip()
            }
        )
    return [
        {"skill": skill, "vacancy_count": count}
        for skill, count in skill_frequency.most_common(limit)
    ]


def _posting_freshness_metadata(posting: JobPosting, *, now: datetime) -> dict[str, str | int]:
    """Separate publication age, first discovery and last source observation."""
    first_seen = posting.first_seen_at
    published_at = posting.published_at
    last_seen = posting.last_seen_at
    values = (first_seen, published_at, last_seen)
    normalized = []
    for value in values:
        if value is None:
            normalized.append(None)
        elif value.tzinfo is None:
            normalized.append(value.replace(tzinfo=UTC))
        else:
            normalized.append(value.astimezone(UTC))
    first_seen, published_at, last_seen = normalized
    current_time = now.astimezone(UTC) if now.tzinfo else now.replace(tzinfo=UTC)

    discovery_days = max(0, (current_time - first_seen).days)
    age_reference = published_at or first_seen
    publication_age_days = max(0, (current_time - age_reference).days)
    unseen_days = max(0, (current_time - last_seen).days)

    return {
        "discovery_label": (
            "Recém-descoberta" if discovery_days <= 7 else "Já conhecida"
        ),
        "age_label": (
            "Anúncio antigo" if publication_age_days >= 30 else "Anúncio recente"
        ),
        "unseen_days": unseen_days,
    }


def _latest_profile(db: Session) -> Profile | None:
    return db.scalar(select(Profile).order_by(Profile.id.desc()).limit(1))


def _clear_resolved_automation_profile_block(
    db: Session, profile: Profile | None
) -> None:
    """Clear only the stale scheduler block after the same profile is approved."""
    if profile is None or profile.review_status != "approved":
        return
    automation = db.get(AutomationSettings, 1)
    if (
        automation is not None
        and automation.last_run_status == "blocked"
        and automation.last_run_summary.strip() == STALE_UNAPPROVED_PROFILE_SUMMARY
    ):
        automation.last_run_status = "never"
        automation.last_run_summary = ""


def _dashboard_live_context(db: Session) -> dict:
    """Collect current dashboard counters and source/availability readiness."""
    profile = _latest_profile(db)
    automation_settings = ensure_automation_settings(db)
    _clear_resolved_automation_profile_block(db, profile)
    db.commit()

    sources = [
        source
        for source in db.scalars(select(JobSource).order_by(JobSource.name)).all()
        if source.compliance_status != "retired"
    ]
    collectable_sources = [source for source in sources if _source_is_collectable(source)]
    searchable_sources = [
        source for source in collectable_sources if source.name in SOURCE_FETCHERS
    ]
    profile_saved = profile is not None
    profile_approved = profile_saved and profile.review_status == "approved"
    automation_profile_ready = bool(
        profile_approved and (settings.storage_dir / "profile.yaml").is_file()
    )
    automation_sources_ready = bool(searchable_sources)
    automation_operational = bool(
        automation_settings.enabled
        and automation_profile_ready
        and automation_sources_ready
    )
    total_postings = db.scalar(select(func.count(JobPosting.id))) or 0

    dashboard_match_count = 0
    dashboard_strong_match_count = 0
    dashboard_best_match_score = None
    dashboard_saved_count = 0
    if profile is not None and profile.review_status == "approved":
        unique_matches = (
            select(func.count(JobMatchResult.id))
            .join(JobPosting, JobMatchResult.job_posting_id == JobPosting.id)
            .where(
                JobMatchResult.profile_id == profile.id,
                JobPosting.duplicate_of_id.is_(None),
            )
        )
        dashboard_match_count = db.scalar(unique_matches) or 0
        dashboard_strong_match_count = db.scalar(
            unique_matches.where(JobMatchResult.score >= 85)
        ) or 0
        dashboard_best_match_score = db.scalar(
            select(func.max(JobMatchResult.score))
            .join(JobPosting, JobMatchResult.job_posting_id == JobPosting.id)
            .where(
                JobMatchResult.profile_id == profile.id,
                JobPosting.duplicate_of_id.is_(None),
            )
        )
        dashboard_saved_count = db.scalar(
            select(func.count(JobApplication.id)).where(
                JobApplication.profile_id == profile.id
            )
        ) or 0

    jobicy_source = next((source for source in sources if source.name == "Jobicy"), None)
    availability_status_counts = {
        "active": 0,
        "closed": 0,
        "unknown": 0,
        "total": 0,
    }

    automation_next_run_at = None
    last_automatic_run_at = automation_settings.last_run_at
    if (
        automation_operational
        and last_automatic_run_at is not None
    ):
        if last_automatic_run_at.tzinfo is None:
            last_automatic_run_at = last_automatic_run_at.replace(tzinfo=UTC)
        else:
            last_automatic_run_at = last_automatic_run_at.astimezone(UTC)
        automation_next_run_at = (
            last_automatic_run_at + MINIMUM_INTERVAL
        ).isoformat(timespec="seconds")

    availability_next_check_at = None
    last_availability_check_at = automation_settings.last_availability_check_at
    if last_availability_check_at is not None:
        if last_availability_check_at.tzinfo is None:
            last_availability_check_at = last_availability_check_at.replace(tzinfo=UTC)
        else:
            last_availability_check_at = last_availability_check_at.astimezone(UTC)
        availability_next_check_at = (
            last_availability_check_at + MINIMUM_AVAILABILITY_INTERVAL
        ).isoformat(timespec="seconds")
    if jobicy_source is not None:
        status_rows = db.execute(
            select(JobPosting.availability_status, func.count(JobPosting.id))
            .where(JobPosting.source_id == jobicy_source.id)
            .group_by(JobPosting.availability_status)
        ).all()
        for status, count in status_rows:
            normalized_status = status if status in {"active", "closed", "unknown"} else "unknown"
            availability_status_counts[normalized_status] += count
            availability_status_counts["total"] += count

    collectable_source_count = len(collectable_sources)
    sources_ready = collectable_source_count > 0
    jobicy_source_ready = (
        jobicy_source is not None and _source_is_collectable(jobicy_source)
    )
    status_check_ready = (
        jobicy_source is not None and _source_status_is_collectable(jobicy_source)
    )

    if profile is None:
        readiness_message = (
            "Para começar, configure seu perfil profissional e importe as informações "
            "do currículo e do GitHub."
        )
    elif profile.review_status != "approved":
        readiness_message = (
            "Seu perfil ainda precisa ser revisado e aprovado antes que a busca por "
            "oportunidades possa avançar."
        )
    elif searchable_sources:
        readiness_message = (
            "Seu perfil está aprovado e há fontes com adaptadores que passaram pela revisão local. "
            "Selecione uma plataforma para iniciar uma busca manual."
        )
    elif not collectable_sources:
        readiness_message = (
            "Nenhuma fonte está pronta para consulta. A busca permanece desativada até que "
            "as verificações técnicas e a revisão dos termos sejam concluídas."
        )
    else:
        readiness_message = (
            "Há fontes aprovadas, mas a busca manual ainda não está disponível para elas."
        )

    return {
        "profile": profile,
        "automation_settings": automation_settings,
        "sources": sources,
        "collectable_sources": collectable_sources,
        "collectable_source_count": collectable_source_count,
        "total_postings": total_postings,
        "dashboard_match_count": dashboard_match_count,
        "dashboard_strong_match_count": dashboard_strong_match_count,
        "dashboard_best_match_score": dashboard_best_match_score,
        "dashboard_saved_count": dashboard_saved_count,
        "searchable_sources": searchable_sources,
        "jobicy_source": jobicy_source,
        "jobicy_source_ready": jobicy_source_ready,
        "automation_sources_ready": automation_sources_ready,
        "automation_profile_ready": automation_profile_ready,
        "automation_operational": automation_operational,
        "status_check_ready": status_check_ready,
        "availability_status_counts": availability_status_counts,
        "availability_next_check_at": availability_next_check_at,
        "automation_next_run_at": automation_next_run_at,
        "profile_saved": profile_saved,
        "profile_approved": profile_approved,
        "sources_ready": sources_ready,
        "readiness_message": readiness_message,
    }


def _recent_unique_scheduled_runs(
    db: Session,
    *,
    limit: int = 8,
) -> list[SearchRun]:
    """Return the latest execution for each scheduled keyword, without changing audit rows."""
    candidates = db.scalars(
        select(SearchRun)
        .where(SearchRun.triggered_by == "scheduled")
        .order_by(SearchRun.created_at.desc(), SearchRun.id.desc())
        .limit(200)
    ).all()
    unique_runs: list[SearchRun] = []
    seen_keywords: set[str] = set()
    for run in candidates:
        parameters = run.query_parameters or {}
        raw_keyword = parameters.get("tag") if isinstance(parameters, dict) else None
        keyword = " ".join(str(raw_keyword or "").split())
        source_name = str(parameters.get("source_name") or "Fonte")
        key = (
            f"{source_name.casefold()}:{keyword.casefold()}"
            if keyword
            else f"run:{run.id}"
        )
        if key in seen_keywords:
            continue
        seen_keywords.add(key)
        unique_runs.append(run)
        if len(unique_runs) >= limit:
            break
    return unique_runs


@router.get("/applications", response_class=HTMLResponse)
def applications_page(
    request: Request,
    db: Session = Depends(get_db),
) -> HTMLResponse:
    """Show the private application pipeline for the currently approved profile."""
    profile = _latest_profile(db)
    rows = []
    application_counts = {status: 0 for status in APPLICATION_STATUSES}
    if profile is not None:
        rows = db.execute(
            select(JobApplication, JobPosting, JobSource)
            .join(JobPosting, JobApplication.job_posting_id == JobPosting.id)
            .join(JobSource, JobPosting.source_id == JobSource.id)
            .where(JobApplication.profile_id == profile.id)
            .order_by(
                case(
                    (JobApplication.priority == "high", 0),
                    (JobApplication.priority == "normal", 1),
                    else_=2,
                ),
                JobApplication.updated_at.desc(),
                JobApplication.id.desc(),
            )
        ).all()
        for application, _, _ in rows:
            if application.status in application_counts:
                application_counts[application.status] += 1

    return templates.TemplateResponse(
        request=request,
        name="applications.html",
        context={
            "profile": profile,
            "application_rows": [
                {"application": application, "posting": posting, "source": source}
                for application, posting, source in rows
            ],
            "application_statuses": APPLICATION_STATUSES,
            "application_priorities": APPLICATION_PRIORITIES,
            "application_counts": application_counts,
            "message": request.query_params.get("message"),
            "error": request.query_params.get("error"),
        },
    )


@router.post("/applications/{posting_id}/save")
def save_posting_for_follow_up(
    request: Request,
    posting_id: int,
    db: Session = Depends(get_db),
) -> RedirectResponse:
    """Save a vacancy and keep AJAX requests on the dashboard."""
    is_ajax = request.headers.get("x-requested-with") == "XMLHttpRequest"
    profile = _latest_profile(db)
    if profile is None or profile.review_status != "approved":
        message = quote("Aprove seu perfil antes de acompanhar oportunidades.")
        return RedirectResponse(url=f"/dashboard?search_error={message}", status_code=303)
    try:
        application, created = save_application(
            db,
            profile_id=profile.id,
            posting_id=posting_id,
        )
        db.commit()
        message = (
            "Oportunidade adicionada à sua jornada."
            if created
            else "Esta oportunidade já está salva na sua jornada."
        )
        target = "/dashboard" if is_ajax else "/applications"
        query_key = "application_save_message" if is_ajax else "message"
        return RedirectResponse(
            url=f"{target}?{query_key}={quote(message)}",
            status_code=303,
        )
    except ValueError as exc:
        db.rollback()
        target = "/dashboard" if is_ajax else "/applications"
        query_key = "application_save_error" if is_ajax else "error"
        return RedirectResponse(
            url=f"{target}?{query_key}={quote(str(exc)[:220])}",
            status_code=303,
        )


@router.post("/applications/{application_id}/delete")
def remove_application(
    application_id: int,
    confirm: str = Form(""),
    db: Session = Depends(get_db),
) -> RedirectResponse:
    """Delete a private follow-up after explicit confirmation."""
    profile = _latest_profile(db)
    if profile is None or profile.review_status != "approved":
        return RedirectResponse(
            url="/applications?error=" + quote("Perfil não aprovado."), status_code=303
        )
    if confirm != "yes":
        return RedirectResponse(
            url="/applications?error=" + quote("Confirme a exclusão."), status_code=303
        )
    try:
        delete_application(db, application_id=application_id, profile_id=profile.id)
        db.commit()
        return RedirectResponse(
            url="/applications?message=" + quote("Candidatura excluída do acompanhamento."),
            status_code=303,
        )
    except ValueError as exc:
        db.rollback()
        return RedirectResponse(url="/applications?error=" + quote(str(exc)), status_code=303)


@router.post("/applications/{application_id}/update")
def update_application_status(
    application_id: int,
    status: str = Form(...),
    notes: str = Form(""),
    priority: str | None = Form(None),
    db: Session = Depends(get_db),
) -> RedirectResponse:
    """Persist a status transition and private notes for the current profile."""
    profile = _latest_profile(db)
    if profile is None or profile.review_status != "approved":
        message = quote("Aprove seu perfil para gerenciar candidaturas.")
        return RedirectResponse(url=f"/applications?error={message}", status_code=303)
    try:
        update_application(
            db,
            application_id=application_id,
            profile_id=profile.id,
            status=status,
            notes=notes,
            priority=priority,
        )
        db.commit()
        return RedirectResponse(
            url=f"/applications?message={quote('Acompanhamento atualizado.')}",
            status_code=303,
        )
    except ValueError as exc:
        db.rollback()
        return RedirectResponse(
            url=f"/applications?error={quote(str(exc)[:220])}",
            status_code=303,
        )


def _render_index(
    request: Request,
    db: Session,
    *,
    error: str | None = None,
    status_code: int = 200,
    stage: str | None = None,
) -> HTMLResponse:
    profile = _latest_profile(db)
    resume_path = (
        settings.storage_dir / "resumes" / profile.resume_stored_name
        if profile is not None and profile.resume_stored_name
        else None
    )
    has_existing_resume = resume_path is not None and resume_path.is_file()
    stage_by_status = {
        "awaiting_upload": "upload",
        "awaiting_github": "github",
        "awaiting_preferences": "preferences",
        "ready_to_analyze": "analyze",
        "awaiting_import": "analyze",
    }
    current_stage = stage or (
        stage_by_status.get(profile.review_status, "upload")
        if profile is not None
        else "upload"
    )
    return templates.TemplateResponse(
        request=request,
        name="index.html",
        context={
            "profile": profile,
            "error": error,
            "has_existing_resume": has_existing_resume,
            "stage": current_stage,
        },
        status_code=status_code,
    )


@router.get("/", response_class=HTMLResponse)
def index(request: Request, db: Session = Depends(get_db)) -> Response:
    profile = _latest_profile(db)
    if profile is not None and profile.review_status in {"awaiting_review", "approved"}:
        report_path = (
            settings.storage_dir / "profile.yaml"
            if profile.review_status == "approved"
            else settings.storage_dir / "profile-draft.yaml"
        )
        if report_path.is_file():
            return RedirectResponse(url="/profile/status", status_code=303)
        # Recover gracefully from older installations with a missing private YAML file.
        profile.review_status = "awaiting_import"
        db.commit()
    return _render_index(request, db)


@router.post("/profile/upload")
async def upload_profile_resume(
    request: Request,
    resume: UploadFile | None = File(None),
    db: Session = Depends(get_db),
) -> Response:
    """Save only the CV as the first step of the guided profile workflow."""
    profile = _latest_profile(db)
    current_resume_path = (
        settings.storage_dir / "resumes" / profile.resume_stored_name
        if profile is not None and profile.resume_stored_name
        else None
    )
    has_current_resume = current_resume_path is not None and current_resume_path.is_file()
    has_new_resume = resume is not None and bool(resume.filename)
    stored_name: str | None = None

    try:
        if has_new_resume and resume is not None:
            content = await resume.read(settings.max_resume_size_bytes + 1)
            suffix = validate_resume_file(
                resume.filename or "",
                content,
                settings.max_resume_size_bytes,
            )
            stored_name = store_resume(content, suffix, settings.storage_dir)
        elif not has_current_resume:
            raise ValueError("Envie seu currículo em PDF ou DOCX para continuar.")

        if profile is None:
            if stored_name is None or resume is None:
                raise ValueError("Envie seu currículo para iniciar seu perfil.")
            profile = Profile(
                github_url="https://github.com/pending",
                career_goal="",
                desired_level="indiferente",
                work_mode="indiferente",
                locations="",
                salary_min=None,
                priorities="",
                resume_original_name=Path(resume.filename or "curriculo").name,
                resume_stored_name=stored_name,
                review_status="awaiting_github",
            )
            db.add(profile)
            previous_file = None
        else:
            previous_file = current_resume_path if stored_name is not None else None
            if stored_name is not None and resume is not None:
                profile.resume_original_name = Path(resume.filename or "curriculo").name
                profile.resume_stored_name = stored_name
            profile.review_status = "awaiting_github"

        db.commit()
        cleanup_paths = [
            previous_file,
            settings.storage_dir / "profile.yaml",
            settings.storage_dir / "profile-draft.yaml",
        ]
        for cleanup_path in cleanup_paths:
            if cleanup_path is None:
                continue
            try:
                cleanup_path.unlink(missing_ok=True)
            except OSError:
                # The database status is no longer approved, so stale YAML cannot
                # be used for matching; preserve the newly committed resume.
                pass
        return RedirectResponse(url="/", status_code=303)
    except (ValueError, OSError) as exc:
        db.rollback()
        if stored_name:
            (settings.storage_dir / "resumes" / stored_name).unlink(missing_ok=True)
        return _render_index(request, db, error=str(exc), status_code=400, stage="upload")
    finally:
        if resume is not None:
            await resume.close()


@router.post("/profile/github")
def save_profile_github(
    request: Request,
    github_url: str = Form(...),
    db: Session = Depends(get_db),
) -> Response:
    """Save the public GitHub profile only after the CV step is confirmed."""
    profile = _latest_profile(db)
    if profile is None:
        return RedirectResponse(url="/", status_code=303)
    try:
        profile.github_url = normalize_github_profile_url(github_url)
    except ValueError as exc:
        return _render_index(request, db, error=str(exc), status_code=400, stage="github")

    profile.review_status = "awaiting_preferences"
    db.commit()
    return RedirectResponse(url="/", status_code=303)


@router.post("/profile/preferences")
def save_profile_preferences(
    request: Request,
    career_goal: str = Form(...),
    desired_level: str = Form(...),
    work_mode: str = Form(...),
    locations: str = Form(""),
    salary_min: str = Form(""),
    priorities: str = Form(""),
    db: Session = Depends(get_db),
) -> Response:
    """Save preferences as a separate confirmation step."""
    profile = _latest_profile(db)
    if profile is None:
        return RedirectResponse(url="/", status_code=303)

    if not career_goal.strip():
        return _render_index(
            request, db, error="Informe seu objetivo profissional.",
            status_code=400, stage="preferences",
        )
    if desired_level not in {"estagio", "trainee", "junior", "pleno", "senior", "indiferente"}:
        return _render_index(
            request, db, error="Selecione um nível profissional válido.",
            status_code=400, stage="preferences",
        )
    if work_mode not in {"remoto", "hibrido", "presencial", "indiferente"}:
        return _render_index(
            request, db, error="Selecione uma modalidade válida.",
            status_code=400, stage="preferences",
        )

    salary_value = None
    if salary_min.strip():
        try:
            salary_value = Decimal(salary_min.replace(",", "."))
        except InvalidOperation:
            return _render_index(
                request, db, error="Informe uma pretensão salarial válida.",
                status_code=400, stage="preferences",
            )
        if not salary_value.is_finite() or salary_value < 0:
            return _render_index(
                request, db, error="A pretensão salarial deve ser um número válido e não negativo.",
                status_code=400, stage="preferences",
            )

    profile.career_goal = career_goal.strip()
    profile.desired_level = desired_level
    profile.work_mode = work_mode
    profile.locations = locations.strip()
    profile.salary_min = salary_value
    profile.priorities = priorities.strip()
    profile.review_status = "ready_to_analyze"
    db.commit()
    return RedirectResponse(url="/", status_code=303)


@router.post("/profile/restart")
def restart_profile_workflow(db: Session = Depends(get_db)) -> RedirectResponse:
    """Begin an explicit profile update while preserving the stored CV until replacement."""
    profile = _latest_profile(db)
    if profile is None:
        return RedirectResponse(url="/", status_code=303)
    profile.review_status = "awaiting_upload"
    db.commit()
    return RedirectResponse(url="/", status_code=303)


@router.post("/profile/back")
def go_to_previous_profile_step(
    previous: str = Form(...),
    db: Session = Depends(get_db),
) -> RedirectResponse:
    """Return to a previously completed wizard step without discarding its data."""
    profile = _latest_profile(db)
    if profile is None:
        return RedirectResponse(url="/", status_code=303)
    previous_status = {
        "upload": "awaiting_upload",
        "github": "awaiting_github",
        "preferences": "awaiting_preferences",
    }
    status = previous_status.get(previous)
    if status is None:
        return RedirectResponse(url="/", status_code=303)
    profile.review_status = status
    db.commit()
    return RedirectResponse(url="/", status_code=303)


@router.post("/profile", response_class=HTMLResponse)
async def save_profile(
    request: Request,
    resume: UploadFile | None = File(None),
    github_url: str = Form(...),
    career_goal: str = Form(...),
    desired_level: str = Form(...),
    work_mode: str = Form(...),
    locations: str = Form(""),
    salary_min: str = Form(""),
    priorities: str = Form(""),
    db: Session = Depends(get_db),
) -> HTMLResponse:
    """Validate the intake form and store submitted data locally."""
    stored_name: str | None = None
    profile = _latest_profile(db)
    current_resume_path = (
        settings.storage_dir / "resumes" / profile.resume_stored_name
        if profile is not None and profile.resume_stored_name
        else None
    )
    has_current_resume = (
        current_resume_path is not None and current_resume_path.is_file()
    )
    has_new_resume = resume is not None and bool(resume.filename)

    try:
        normalized_github_url = normalize_github_profile_url(github_url)

        if has_new_resume:
            content = await resume.read(settings.max_resume_size_bytes + 1)
            suffix = validate_resume_file(
                resume.filename or "",
                content,
                settings.max_resume_size_bytes,
            )
        elif not has_current_resume:
            raise ValueError(
                "Selecione seu currículo em PDF ou DOCX. "
                "No primeiro cadastro, o envio do currículo é obrigatório."
            )

        salary_value = None
        if salary_min.strip():
            try:
                salary_value = Decimal(salary_min.replace(",", "."))
            except InvalidOperation as exc:
                raise ValueError("Informe uma pretensão salarial válida.") from exc
            if not salary_value.is_finite() or salary_value < 0:
                raise ValueError("A pretensão salarial deve ser um número válido e não negativo.")

        if not career_goal.strip():
            raise ValueError("Informe seu objetivo profissional.")
        if desired_level not in {"estagio", "trainee", "junior", "pleno", "senior", "indiferente"}:
            raise ValueError("Selecione um nível profissional válido.")
        if work_mode not in {"remoto", "hibrido", "presencial", "indiferente"}:
            raise ValueError("Selecione uma modalidade válida.")

        if has_new_resume and resume is not None:
            stored_name = store_resume(content, suffix, settings.storage_dir)

        if profile is None:
            if stored_name is None or resume is None:
                raise ValueError(
                    "Selecione seu currículo em PDF ou DOCX para criar o perfil."
                )
            profile = Profile(
                github_url=normalized_github_url,
                career_goal=career_goal.strip(),
                desired_level=desired_level,
                work_mode=work_mode,
                locations=locations.strip(),
                salary_min=salary_value,
                priorities=priorities.strip(),
                resume_original_name=Path(resume.filename or "curriculo").name,
                resume_stored_name=stored_name,
            )
            db.add(profile)
            previous_file = None
        else:
            previous_file = current_resume_path if stored_name is not None else None
            profile.github_url = normalized_github_url
            profile.career_goal = career_goal.strip()
            profile.desired_level = desired_level
            profile.work_mode = work_mode
            profile.locations = locations.strip()
            profile.salary_min = salary_value
            profile.priorities = priorities.strip()
            if stored_name is not None and resume is not None:
                profile.resume_original_name = Path(resume.filename or "curriculo").name
                profile.resume_stored_name = stored_name
            profile.review_status = "awaiting_import"

        db.commit()
        if previous_file is not None and previous_file.exists():
            previous_file.unlink()
        (settings.storage_dir / "profile.yaml").unlink(missing_ok=True)
        (settings.storage_dir / "profile-draft.yaml").unlink(missing_ok=True)
        return RedirectResponse(url="/?saved=1", status_code=303)
    except ValueError as exc:
        if stored_name:
            stored_path = settings.storage_dir / "resumes" / stored_name
            stored_path.unlink(missing_ok=True)
        return _render_index(request, db, error=str(exc), status_code=400)
    finally:
        if resume is not None:
            await resume.close()


@router.post("/profile/analyze")
def analyze_profile(
    request: Request,
    db: Session = Depends(get_db),
) -> RedirectResponse:
    """Extract the local resume and public GitHub data, then create a review draft."""
    profile = _latest_profile(db)
    if profile is None or profile.review_status not in {"ready_to_analyze", "awaiting_import"}:
        return RedirectResponse(url="/", status_code=303)

    resume_path = settings.storage_dir / "resumes" / profile.resume_stored_name
    if not resume_path.is_file():
        message = quote("O currículo armazenado não foi encontrado. Envie o arquivo novamente.")
        return RedirectResponse(url=f"/?import_error={message}", status_code=303)

    try:
        resume_text = extract_resume_text(resume_path)
        github = import_public_github_profile(
            profile.github_url,
            api_base_url=settings.github_api_base_url,
            user_agent=settings.user_agent,
        )
        draft = build_profile_draft(
            resume_text=resume_text,
            resume_filename=profile.resume_original_name,
            github=github,
            preferences={
                "career_goal": profile.career_goal,
                "desired_level": profile.desired_level,
                "work_mode": profile.work_mode,
                "locations": profile.locations,
                "salary_min": str(profile.salary_min) if profile.salary_min is not None else None,
                "priorities": profile.priorities,
            },
        )
        settings.storage_dir.mkdir(parents=True, exist_ok=True)
        (settings.storage_dir / "profile-draft.yaml").write_text(
            serialize_profile_yaml(draft),
            encoding="utf-8",
        )
        profile.review_status = "awaiting_review"
        db.commit()
        return RedirectResponse(url="/profile/status?analyzed=1", status_code=303)
    except (ValueError, httpx.HTTPError, OSError, yaml.YAMLError) as exc:
        message = quote(str(exc)[:180] or "Não foi possível importar os dados.")
        return RedirectResponse(url=f"/?import_error={message}", status_code=303)


@router.get("/profile/status", response_class=HTMLResponse)
def profile_status(request: Request, db: Session = Depends(get_db)) -> Response:
    """Show final workflow state and separate CV/GitHub feedback."""
    profile = _latest_profile(db)
    if profile is None or profile.review_status not in {"awaiting_review", "approved"}:
        return RedirectResponse(url="/", status_code=303)

    data_path = (
        settings.storage_dir / "profile.yaml"
        if profile.review_status == "approved"
        else settings.storage_dir / "profile-draft.yaml"
    )
    if not data_path.is_file():
        return RedirectResponse(url="/", status_code=303)

    try:
        profile_data = yaml.safe_load(data_path.read_text(encoding="utf-8"))
        if not isinstance(profile_data, dict):
            raise ValueError("O relatório do perfil está inválido.")
        feedback = build_profile_feedback(profile_data)
    except (OSError, yaml.YAMLError, ValueError):
        return RedirectResponse(url="/profile/review", status_code=303)

    approved = profile.review_status == "approved"
    development_skills = (
        _development_skill_recommendations(db, profile.id, limit=3)
        if approved
        else []
    )
    process_steps = [
        {"label": "Currículo enviado", "done": True},
        {"label": "GitHub conectado", "done": True},
        {"label": "Preferências definidas", "done": True},
        {"label": "Currículo e GitHub analisados", "done": True},
        {"label": "Dados revisados e aprovados", "done": approved},
    ]
    return templates.TemplateResponse(
        request=request,
        name="profile_status.html",
        context={
            "profile": profile,
            "feedback": feedback,
            "development_skills": development_skills,
            "approved": approved,
            "process_steps": process_steps,
            "analyzed": request.query_params.get("analyzed") == "1",
            "just_approved": request.query_params.get("approved") == "1",
        },
    )


@router.get("/profile/review", response_class=HTMLResponse)
def review_profile(request: Request, db: Session = Depends(get_db)) -> HTMLResponse:
    """Show the YAML draft for user review and correction."""
    profile = _latest_profile(db)
    draft_path = settings.storage_dir / "profile-draft.yaml"
    if profile is None or not draft_path.is_file():
        return RedirectResponse(url="/", status_code=303)

    draft_content = draft_path.read_text(encoding="utf-8")
    return templates.TemplateResponse(
        request=request,
        name="profile_review.html",
        context={
            "profile": profile,
            "draft_content": draft_content,
            "generated": request.query_params.get("generated") == "1",
            "error": None,
        },
    )


@router.post("/profile/approve", response_class=HTMLResponse)
def approve_profile(
    request: Request,
    profile_yaml: str = Form(...),
    db: Session = Depends(get_db),
) -> HTMLResponse:
    """Validate the edited YAML and persist the approved local profile."""
    profile = _latest_profile(db)
    if profile is None:
        return RedirectResponse(url="/", status_code=303)
    if len(profile_yaml.encode("utf-8")) > 100_000:
        return _review_error(request, db, profile_yaml, "O YAML excede o limite de 100 KB.")

    try:
        parsed = yaml.safe_load(profile_yaml)
        if not isinstance(parsed, dict) or parsed.get("schema_version") != 1:
            raise ValueError("O arquivo precisa ser um perfil JobMatch válido (schema_version: 1).")
        if not isinstance(parsed.get("skills"), list):
            raise ValueError("A seção skills deve ser uma lista.")
        if not isinstance(parsed.get("preferences"), dict):
            raise ValueError("A seção preferences deve ser um objeto.")
        if not isinstance(parsed.get("personal"), dict):
            raise ValueError("A seção personal deve ser um objeto.")

        parsed["profile_status"] = "approved"
        parsed["approved_at"] = datetime.now(UTC).isoformat()
        approved_yaml = serialize_profile_yaml(parsed)
        settings.storage_dir.mkdir(parents=True, exist_ok=True)
        temporary_path = settings.storage_dir / "profile.yaml.tmp"
        temporary_path.write_text(approved_yaml, encoding="utf-8")
        temporary_path.replace(settings.storage_dir / "profile.yaml")
        (settings.storage_dir / "profile-draft.yaml").write_text(
            approved_yaml, encoding="utf-8"
        )
        profile.review_status = "approved"
        _clear_resolved_automation_profile_block(db, profile)
        db.commit()
        return RedirectResponse(url="/profile/status?approved=1", status_code=303)
    except (yaml.YAMLError, ValueError) as exc:
        return _review_error(request, db, profile_yaml, str(exc))


def _review_error(
    request: Request,
    db: Session,
    draft_content: str,
    error: str,
) -> HTMLResponse:
    return templates.TemplateResponse(
        request=request,
        name="profile_review.html",
        context={
            "profile": _latest_profile(db),
            "draft_content": draft_content,
            "generated": False,
            "error": error,
        },
        status_code=400,
    )



def _source_is_collectable(source: JobSource) -> bool:
    """Return whether a source currently passes the source compliance gate."""
    policy_data = {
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
    try:
        ensure_source_collection_allowed(policy_data)
    except CollectionBlockedError:
        return False
    return True


def _source_status_is_collectable(source: JobSource) -> bool:
    """Return whether the separate Jobicy status endpoint passes exact robots review."""
    if not _source_is_collectable(source) or not source.status_robots_target_url:
        return False
    policy_data = {
        "name": source.name,
        "access_method": source.access_method,
        "enabled": source.enabled,
        "compliance_status": source.compliance_status,
        "documentation_url": source.documentation_url,
        "terms_url": source.terms_url,
        "robots_url": source.robots_url,
        "robots_target_url": source.status_robots_target_url,
        "robots_check_status": source.status_robots_check_status,
        "robots_checked_at": source.status_robots_checked_at,
        "robots_checked_path": source.status_robots_checked_path,
        "terms_reviewed_at": source.terms_reviewed_at,
        "last_compliance_check_at": source.last_compliance_check_at,
    }
    try:
        ensure_source_collection_allowed(policy_data)
    except CollectionBlockedError:
        return False
    return True


@router.get("/dashboard", response_class=HTMLResponse)
def dashboard(request: Request, db: Session = Depends(get_db)) -> HTMLResponse:
    """Show stored job matches and the current collection readiness state."""
    live_context = _dashboard_live_context(db)
    profile = live_context["profile"]
    dashboard_search_query = " ".join(request.query_params.get("q", "").split())[:120]
    matching_recalculated_count = 0
    profile_path = settings.storage_dir / "profile.yaml"
    if (
        profile is not None
        and profile.review_status == "approved"
        and profile_path.is_file()
    ):
        stored_criteria = db.scalars(
            select(JobMatchResult.criterion_scores)
            .join(JobPosting, JobMatchResult.job_posting_id == JobPosting.id)
            .where(
                JobMatchResult.profile_id == profile.id,
                JobPosting.duplicate_of_id.is_(None),
            )
        ).all()
        has_outdated_matches = any(
            int(
                ((criteria or {}).get("metadata") or {}).get("version", 0)
            ) < 3
            for criteria in stored_criteria
        )
        if has_outdated_matches:
            try:
                matching_recalculated_count = recalculate_profile_matches(
                    db,
                    profile_path=profile_path,
                )
                db.commit()
                live_context = _dashboard_live_context(db)
                profile = live_context["profile"]
            except ValueError:
                db.rollback()

    scheduled_runs = _recent_unique_scheduled_runs(db)
    recent_search_batches = db.scalars(
        select(SearchBatch).order_by(SearchBatch.created_at.desc()).limit(6)
    ).all()
    availability_run = None
    availability_run_id = request.query_params.get("availability_run_id", "")
    if availability_run_id.isdigit():
        availability_run = db.get(AvailabilityCheckRun, int(availability_run_id))

    search_run = None
    search_run_id = request.query_params.get("search_run_id", "")
    if search_run_id.isdigit():
        search_run = db.get(SearchRun, int(search_run_id))
    search_batch = None
    search_batch_id = request.query_params.get("search_batch_id", "")
    if search_batch_id.isdigit():
        search_batch = db.get(SearchBatch, int(search_batch_id))
    batch_runs = []
    if search_batch is not None and search_batch.search_run_ids:
        batch_runs = db.scalars(
            select(SearchRun).where(SearchRun.id.in_(search_batch.search_run_ids))
        ).all()

    match_rows = []
    featured_matches = []
    applications_by_posting = {}
    if profile is not None and profile.review_status == "approved":
        applications_by_posting = {
            application.job_posting_id: application
            for application in db.scalars(
                select(JobApplication).where(JobApplication.profile_id == profile.id)
            ).all()
        }
        match_query = (
            select(JobMatchResult, JobPosting, JobSource)
            .join(JobPosting, JobMatchResult.job_posting_id == JobPosting.id)
            .join(JobSource, JobPosting.source_id == JobSource.id)
            .where(
                JobMatchResult.profile_id == profile.id,
                JobPosting.duplicate_of_id.is_(None),
            )
        )
        if search_batch is not None:
            batch_windows = [
                and_(
                    JobPosting.source_id == run.source_id,
                    JobPosting.last_seen_at >= run.started_at,
                    JobPosting.last_seen_at <= run.finished_at,
                )
                for run in batch_runs
                if run.status in {"completed", "partial"}
                and run.source_id is not None
                and run.started_at is not None
                and run.finished_at is not None
            ]
            if batch_windows:
                match_query = match_query.where(or_(*batch_windows))
            else:
                match_query = match_query.where(JobPosting.id == -1)
        elif search_run is not None and search_run.status in {"completed", "partial"}:
            if search_run.posting_ids or search_run.collection_complete:
                visible_ids = set(search_run.posting_ids or [])
                visible_ids.update(search_run.not_seen_posting_ids or [])
                match_query = match_query.where(JobPosting.id.in_(visible_ids))
            else:
                # Older runs use the original time-window membership fallback.
                match_query = match_query.where(
                    JobPosting.source_id == search_run.source_id,
                    JobPosting.last_seen_at >= search_run.started_at,
                    JobPosting.last_seen_at <= search_run.finished_at,
                )

        if dashboard_search_query:
            search_fields = (
                JobPosting.title,
                JobPosting.company_name,
                JobPosting.description,
                JobPosting.location_label,
                cast(JobPosting.locations, String),
                cast(JobPosting.technologies, String),
                cast(JobPosting.activities, String),
                cast(JobPosting.education_requirements, String),
                cast(JobMatchResult.requirements_met, String),
                cast(JobMatchResult.requirements_missing, String),
                JobSource.name,
            )
            for term in dashboard_search_query.split()[:10]:
                escaped_term = (
                    term.replace("\\", "\\\\")
                    .replace("%", "\\%")
                    .replace("_", "\\_")
                )
                pattern = f"%{escaped_term}%"
                match_query = match_query.where(
                    or_(*(field.ilike(pattern, escape="\\") for field in search_fields))
                )

        # Apply overview filters before counting and paginating, not just to the visible page.
        params = request.query_params
        mode = params.get("mode", "")
        level = params.get("level", "")
        score = params.get("score", "")
        city = " ".join(params.get("city", "").split())[:120]
        currency = params.get("currency", "BRL").upper()
        mode_patterns = {
            "remote": ("%remote%", "%remoto%", "%home office%"),
            "hybrid": ("%hybrid%", "%híbrido%", "%hibrido%"),
            "onsite": ("%onsite%", "%on-site%", "%on site%", "%presencial%"),
        }
        level_patterns = {
            "internship": ("%intern%", "%estágio%", "%estagio%", "%trainee%"),
            "junior": ("%junior%", "%júnior%", "%entry%", "%jr%"),
            "midweight": ("%mid%", "%pleno%"),
            "senior": ("%senior%", "%sênior%", "%sr%"),
            "director": ("%director%", "%diretor%", "%head%"),
        }
        if mode in mode_patterns:
            match_query = match_query.where(or_(
                *(JobPosting.work_mode.ilike(p) for p in mode_patterns[mode])
            ))
        if level in level_patterns:
            match_query = match_query.where(or_(
                *(JobPosting.level.ilike(p) for p in level_patterns[level])
            ))
        if score == "excellent":
            match_query = match_query.where(JobMatchResult.score >= 85)
        elif score == "good":
            match_query = match_query.where(JobMatchResult.score >= 65, JobMatchResult.score < 85)
        elif score == "regular":
            match_query = match_query.where(JobMatchResult.score < 65)
        if city:
            escaped = city.replace("!", "!!").replace("%", "!%").replace("_", "!_")
            pattern = f"%{escaped}%"
            match_query = match_query.where(or_(
                JobPosting.location_label.ilike(pattern, escape="!"),
                cast(JobPosting.locations, String).ilike(pattern, escape="!"),
            ))

        def salary_bound(key: str) -> Decimal | None:
            raw = params.get(key, "").strip()
            try:
                value = Decimal(raw)
                return value if value.is_finite() and value >= 0 else None
            except InvalidOperation:
                return None

        minimum, maximum = salary_bound("salary_min"), salary_bound("salary_max")
        if currency in {"BRL", "USD", "EUR", "GBP", "CAD", "AUD"} and (
            minimum is not None or maximum is not None or currency != "BRL"
        ):
            match_query = match_query.where(
                func.upper(JobPosting.salary_currency) == currency,
                or_(JobPosting.salary_min.is_not(None), JobPosting.salary_max.is_not(None)),
            )
            if minimum is not None:
                match_query = match_query.where(or_(
                    JobPosting.salary_max.is_(None), JobPosting.salary_max >= minimum
                ))
            if maximum is not None:
                match_query = match_query.where(or_(
                    JobPosting.salary_min.is_(None), JobPosting.salary_min <= maximum
                ))

        dashboard_sort = request.query_params.get("sort", "score")
        if dashboard_sort not in {"recent", "score", "published"}:
            dashboard_sort = "score"
        try:
            dashboard_page = max(1, int(request.query_params.get("page", "1")))
        except ValueError:
            dashboard_page = 1
        dashboard_page_size = 25
        dashboard_total = db.scalar(
            select(func.count()).select_from(match_query.order_by(None).subquery())
        ) or 0
        dashboard_pages = max(1, (dashboard_total + dashboard_page_size - 1) // dashboard_page_size)
        dashboard_page = min(dashboard_page, dashboard_pages)
        current_time = datetime.now(UTC)
        featured_rows = db.execute(
            match_query.where(
                JobPosting.availability_status.in_(["active", "unknown"])
            )
            .order_by(
                JobMatchResult.score.desc(),
                JobPosting.published_at.desc().nullslast(),
                JobPosting.last_seen_at.desc(),
            )
            .limit(3)
        ).all()
        for featured_result, featured_posting, featured_source in featured_rows:
            featured_matches.append(
                {
                    "result": featured_result,
                    "posting": featured_posting,
                    "source": featured_source,
                    **_posting_freshness_metadata(featured_posting, now=current_time),
                }
            )
        if dashboard_sort == "score":
            ordering = (JobMatchResult.score.desc(), JobPosting.published_at.desc())
        elif dashboard_sort == "published":
            ordering = (JobPosting.published_at.desc().nullslast(), JobPosting.last_seen_at.desc())
        else:
            ordering = (JobPosting.first_seen_at.desc(), JobPosting.published_at.desc().nullslast())
        rows = db.execute(
            match_query.order_by(*ordering)
            .offset((dashboard_page - 1) * dashboard_page_size)
            .limit(dashboard_page_size)
        ).all()
        for result, posting, source in rows:
            match_rows.append(
                {
                    "result": result,
                    "posting": posting,
                    "source": source,
                    "application": applications_by_posting.get(posting.id),
                    "not_seen_in_selected_run": (
                        search_run is not None
                        and posting.id in set(search_run.not_seen_posting_ids or [])
                    ),
                    **_posting_freshness_metadata(posting, now=current_time),
                }
            )

    development_skills = (
        _development_skill_recommendations(db, profile.id, limit=5)
        if profile is not None and profile.review_status == "approved"
        else []
    )

    latest_run = db.scalar(
        select(SearchRun).order_by(SearchRun.created_at.desc()).limit(1)
    )
    return templates.TemplateResponse(
        request=request,
        name="dashboard.html",
        context={
            **live_context,
            "match_rows": match_rows,
            "featured_matches": featured_matches,
            "development_skills": development_skills,
            "dashboard_page": (
                dashboard_page
                if profile is not None and profile.review_status == "approved"
                else 1
            ),
            "dashboard_pages": (
                dashboard_pages
                if profile is not None and profile.review_status == "approved"
                else 1
            ),
            "dashboard_total": (
                dashboard_total
                if profile is not None and profile.review_status == "approved"
                else 0
            ),
            "dashboard_sort": (
                dashboard_sort
                if profile is not None and profile.review_status == "approved"
                else "score"
            ),
            "dashboard_search_query": dashboard_search_query,
            "dashboard_filter_suffix": urlencode({
                key: request.query_params[key]
                for key in (
                    "q", "mode", "level", "score", "city", "currency", "salary_min", "salary_max"
                )
                if request.query_params.get(key)
            }),
            "matching_recalculated_count": matching_recalculated_count,
            "live_updated_at": datetime.now(UTC),
            "latest_run": latest_run,
            "search_run": search_run,
            "search_batch": search_batch,
            "selected_search_filters": (
                search_batch.query_parameters
                if search_batch is not None
                else search_run.query_parameters
                if search_run is not None
                else {}
            ),
            "search_error": request.query_params.get("search_error"),
            "availability_run": availability_run,
            "availability_error": request.query_params.get("availability_error"),
            "availability_automation_message": request.query_params.get(
                "availability_automation_message"
            ),
            "availability_automation_error": request.query_params.get(
                "availability_automation_error"
            ),
            "scheduled_runs": scheduled_runs,
            "history_updated_at": datetime.now(UTC),
            "recent_search_batches": recent_search_batches,
            "application_statuses": APPLICATION_STATUSES,
            "automation_message": request.query_params.get("automation_message"),
            "automation_error": request.query_params.get("automation_error"),
        },
    )




@router.get("/dashboard/live-overview", response_class=HTMLResponse)
def dashboard_live_overview(
    request: Request,
    db: Session = Depends(get_db),
) -> HTMLResponse:
    """Render current dashboard counters, readiness and availability without a page reload."""
    context = _dashboard_live_context(db)
    context["live_updated_at"] = datetime.now(UTC)
    response = templates.TemplateResponse(
        request=request,
        name="partials/dashboard_live_fragments.html",
        context=context,
    )
    response.headers["Cache-Control"] = "no-store, max-age=0"
    response.headers["Pragma"] = "no-cache"
    return response


@router.get("/dashboard/automation-history", response_class=HTMLResponse)
def automation_history_fragment(
    request: Request,
    db: Session = Depends(get_db),
) -> HTMLResponse:
    """Render fresh, deduplicated automatic-search history for lightweight polling."""
    response = templates.TemplateResponse(
        request=request,
        name="partials/automation_history.html",
        context={
            "scheduled_runs": _recent_unique_scheduled_runs(db),
            "history_updated_at": datetime.now(UTC),
        },
    )
    response.headers["Cache-Control"] = "no-store, max-age=0"
    response.headers["Pragma"] = "no-cache"
    return response


@router.post("/dashboard/search")
def search_jobs_manually(
    tag: str = Form(...),
    level: str = Form(""),
    job_type: str = Form(""),
    source_name: str = Form("Jobicy"),
    location: str = Form(""),
    work_mode: str = Form(""),
    db: Session = Depends(get_db),
) -> RedirectResponse:
    """Run a bounded, user-triggered search against an approved source adapter."""
    clean_tag = tag.strip()
    search_all_sources = source_name == "__all__"
    if not search_all_sources and source_name not in SOURCE_FETCHERS:
        message = quote("Selecione uma plataforma de busca válida.")
        return RedirectResponse(url=f"/dashboard?search_error={message}", status_code=303)
    if not 2 <= len(clean_tag) <= 140:
        message = quote("Informe um termo de busca com 2 a 140 caracteres.")
        return RedirectResponse(url=f"/dashboard?search_error={message}", status_code=303)
    clean_location = location.strip()
    if len(clean_location) > 100:
        message = quote("A localidade deve ter no máximo 100 caracteres.")
        return RedirectResponse(url=f"/dashboard?search_error={message}", status_code=303)
    if work_mode not in {"", "indiferente", "remoto", "hibrido", "presencial"}:
        message = quote("A modalidade de trabalho selecionada não é válida.")
        return RedirectResponse(url=f"/dashboard?search_error={message}", status_code=303)

    filters = {"tag": clean_tag}
    if clean_location:
        filters["location"] = clean_location
    if work_mode not in {"", "indiferente"}:
        filters["work_mode"] = work_mode
    if source_name == "Jobicy":
        filters["order"] = "match"
    if level:
        if level not in {"director", "entry-level", "junior", "midweight", "senior"}:
            message = quote("O nível profissional selecionado não é válido.")
            return RedirectResponse(url=f"/dashboard?search_error={message}", status_code=303)
        filters["level"] = level
    if job_type:
        if job_type not in {"contract", "full-time", "internship", "part-time"}:
            message = quote("O tipo de contratação selecionado não é válido.")
            return RedirectResponse(url=f"/dashboard?search_error={message}", status_code=303)
        filters["type"] = job_type

    try:
        if search_all_sources:
            eligible_sources = [
                source.name
                for source in db.scalars(
                    select(JobSource).order_by(JobSource.name)
                ).all()
                if source.name in SOURCE_FETCHERS and _source_is_collectable(source)
            ]
            batch = run_multi_source_search(
                db,
                profile_path=settings.storage_dir / "profile.yaml",
                source_names=eligible_sources,
                filters=filters,
                max_pages=3,
            )
            return RedirectResponse(
                url=f"/dashboard?search_batch_id={batch.id}#matches",
                status_code=303,
            )

        run = run_manual_search(
            db,
            profile_path=settings.storage_dir / "profile.yaml",
            filters=filters,
            source_name=source_name,
            max_pages=(
                1
                if source_name in {
                    "Remote OK",
                    "We Work Remotely",
                    "Empregando Brasil",
                }
                else 3
            ),
        )
        return RedirectResponse(
            url=f"/dashboard?search_run_id={run.id}#matches",
            status_code=303,
        )
    except (ValueError, RuntimeError, OSError, httpx.HTTPError) as exc:
        db.rollback()
        message = quote(str(exc)[:240] or "Não foi possível concluir a busca.")
        return RedirectResponse(url=f"/dashboard?search_error={message}", status_code=303)


def _automation_response(
    request: Request,
    *,
    message: str,
    enabled: bool,
    keywords: list[str],
    success: bool,
):
    """Return JSON for the in-place dashboard form, or a no-JS redirect."""
    if "application/json" in request.headers.get("accept", "").casefold():
        return JSONResponse(
            status_code=200 if success else 400,
            content={
                "success": success,
                "message": message,
                "enabled": enabled,
                "keywords": keywords,
            },
        )

    parameter = "automation_message" if success else "automation_error"
    return RedirectResponse(
        url=f"/dashboard?{parameter}={quote(message)}#automation",
        status_code=303,
    )


@router.post("/dashboard/automation")
def update_automation_settings(
    request: Request,
    action: str = Form(...),
    keywords: str = Form(""),
    db: Session = Depends(get_db),
) -> Response:
    """Update automatic search settings without requiring a full page reload."""
    automation = ensure_automation_settings(db)

    if action == "disable":
        automation.enabled = False
        db.commit()
        return _automation_response(
            request,
            message="Pesquisa automática pausada.",
            enabled=False,
            keywords=list(automation.keywords or []),
            success=True,
        )

    if action != "enable":
        return _automation_response(
            request,
            message="Ação de automação inválida.",
            enabled=automation.enabled,
            keywords=list(automation.keywords or []),
            success=False,
        )

    profile = _latest_profile(db)
    if profile is None or profile.review_status != "approved":
        db.rollback()
        return _automation_response(
            request,
            message="Aprove seu perfil antes de ativar a pesquisa automática.",
            enabled=automation.enabled,
            keywords=list(automation.keywords or []),
            success=False,
        )

    if not (settings.storage_dir / "profile.yaml").is_file():
        db.rollback()
        return _automation_response(
            request,
            message=(
                "O arquivo do perfil aprovado não foi encontrado. Reimporte e aprove "
                "seu perfil antes de ativar a pesquisa automática."
            ),
            enabled=automation.enabled,
            keywords=list(automation.keywords or []),
            success=False,
        )

    approved_automation_sources = [
        source
        for source in db.scalars(select(JobSource)).all()
        if source.name in SOURCE_FETCHERS and _source_is_collectable(source)
    ]
    if not approved_automation_sources:
        db.rollback()
        return _automation_response(
            request,
            message=(
                "Aprove e habilite ao menos uma fonte com integração automática "
                "na seção Fontes."
            ),
            enabled=automation.enabled,
            keywords=list(automation.keywords or []),
            success=False,
        )

    try:
        normalized_keywords = normalize_automation_keywords(keywords.splitlines())
    except ValueError as exc:
        db.rollback()
        return _automation_response(
            request,
            message=str(exc),
            enabled=automation.enabled,
            keywords=list(automation.keywords or []),
            success=False,
        )

    automation.keywords = normalized_keywords
    automation.enabled = True
    db.commit()
    return _automation_response(
        request,
        message=(
            "Termos salvos. A pesquisa automática continua ativa e respeita "
            "o intervalo mínimo de uma hora."
        ),
        enabled=True,
        keywords=normalized_keywords,
        success=True,
    )


@router.post("/dashboard/availability-automation")
def update_availability_automation(
    request: Request,
    action: str = Form(...),
    db: Session = Depends(get_db),
) -> RedirectResponse:
    """Enable or pause the opt-in daily Jobicy availability refresh."""
    automation = ensure_automation_settings(db)

    if action == "disable":
        automation.availability_auto_enabled = False
        db.commit()
        message = "Verificação diária de disponibilidade pausada."
        return RedirectResponse(
            url=f"/dashboard?availability_automation_message={quote(message)}#availability-automation",
            status_code=303,
        )

    if action != "enable":
        message = "Ação de verificação automática inválida."
        return RedirectResponse(
            url=f"/dashboard?availability_automation_error={quote(message)}#availability-automation",
            status_code=303,
        )

    source = db.scalar(select(JobSource).where(JobSource.name == "Jobicy"))
    if source is None or not _source_status_is_collectable(source):
        message = (
            "A fonte Jobicy e o endpoint de status precisam estar aprovados em Fontes "
            "antes de ativar a verificação diária."
        )
        return RedirectResponse(
            url=f"/dashboard?availability_automation_error={quote(message)}#availability-automation",
            status_code=303,
        )

    automation.availability_auto_enabled = True
    db.commit()

    # Do not make the user wait for the next hourly poll for the first check.
    scheduler = getattr(request.app.state, "automation_scheduler", None)
    if scheduler is not None and scheduler.running:
        scheduler.modify_job(
            AVAILABILITY_SCHEDULER_JOB_ID,
            next_run_time=datetime.now(UTC),
        )

    message = (
        "Verificação diária ativada. A primeira consulta foi agendada para agora; "
        "as próximas respeitarão o intervalo mínimo de 24 horas."
    )
    return RedirectResponse(
        url=f"/dashboard?availability_automation_message={quote(message)}#availability-automation",
        status_code=303,
    )


@router.post("/dashboard/verify-statuses")
def verify_jobicy_statuses(db: Session = Depends(get_db)) -> RedirectResponse:
    """Refresh persisted Jobicy availability after a separate exact robots check."""
    try:
        run = refresh_jobicy_availability(db)
        return RedirectResponse(
            url=f"/dashboard?availability_run_id={run.id}#matches",
            status_code=303,
        )
    except (ValueError, RuntimeError, OSError, httpx.HTTPError) as exc:
        db.rollback()
        message = quote(str(exc)[:240] or "Não foi possível verificar a disponibilidade.")
        return RedirectResponse(
            url=f"/dashboard?availability_error={message}#matches",
            status_code=303,
        )


@router.post("/dashboard/recalculate")
def recalculate_matches(
    db: Session = Depends(get_db),
) -> RedirectResponse:
    """Recalculate stored vacancies using the approved local profile, without network calls."""
    try:
        count = recalculate_profile_matches(
            db,
            profile_path=settings.storage_dir / "profile.yaml",
        )
        db.commit()
        return RedirectResponse(url=f"/dashboard?recalculated={count}", status_code=303)
    except ValueError as exc:
        db.rollback()
        message = quote(str(exc)[:180])
        return RedirectResponse(url=f"/dashboard?match_error={message}", status_code=303)



def _render_sources(
    request: Request,
    db: Session,
    *,
    message: str | None = None,
    error: str | None = None,
    status_code: int = 200,
) -> HTMLResponse:
    """Render the candidate-source catalog and its compliance review state."""
    sources = [
        source
        for source in db.scalars(select(JobSource).order_by(JobSource.name)).all()
        if source.compliance_status != "retired"
    ]
    posting_counts = dict(
        db.execute(
            select(JobPosting.source_id, func.count(JobPosting.id))
            .where(JobPosting.duplicate_of_id.is_(None))
            .group_by(JobPosting.source_id)
        ).all()
    )
    latest_collection = dict(
        db.execute(
            select(SearchRun.source_id, func.max(SearchRun.finished_at))
            .where(
                SearchRun.source_id.is_not(None),
                SearchRun.finished_at.is_not(None),
            )
            .group_by(SearchRun.source_id)
        ).all()
    )
    source_stats = {
        source.id: {
            "posting_count": int(posting_counts.get(source.id, 0)),
            "last_collection_at": latest_collection.get(source.id),
        }
        for source in sources
    }
    return templates.TemplateResponse(
        request=request,
        name="sources.html",
        context={
            "profile": _latest_profile(db),
            "sources": sources,
            "source_stats": source_stats,
            "message": message,
            "error": error,
        },
        status_code=status_code,
    )


@router.get("/sources", response_class=HTMLResponse)
def sources_page(request: Request, db: Session = Depends(get_db)) -> HTMLResponse:
    """Show source documentation, terms and robots review status."""
    return _render_sources(
        request,
        db,
        message=request.query_params.get("message"),
        error=request.query_params.get("error"),
    )


@router.post("/sources/{source_id}/inspect")
def inspect_source(source_id: int, db: Session = Depends(get_db)) -> RedirectResponse:
    """Check robots.txt for the exact configured endpoint and disable the source first."""
    source = db.get(JobSource, source_id)
    if source is None:
        return RedirectResponse(url="/sources?error=Fonte%20n%C3%A3o%20encontrada", status_code=303)
    if source.compliance_status == "retired":
        return RedirectResponse(
            url=f"/sources?error={quote('Esta fonte foi retirada do catálogo.')}",
            status_code=303,
        )
    if not source.robots_target_url.strip():
        message = (
            "O endpoint oficial ainda não foi fornecido. Solicite o acesso institucional "
            "antes de verificar robots.txt."
        )
        return RedirectResponse(
            url=f"/sources?error={quote(message)}",
            status_code=303,
        )

    source.enabled = False
    source.last_compliance_check_at = None
    source.terms_reviewed_at = None
    result = inspect_robots_policy(
        robots_url=source.robots_url,
        target_url=source.robots_target_url,
        user_agent=settings.user_agent,
    )
    checked_at = datetime.now(UTC)
    source.robots_check_status = result.status
    source.robots_checked_at = checked_at
    source.robots_checked_path = result.target_url
    source.robots_check_details = result.details

    if result.allowed:
        source.compliance_status = "pending_robots_review"
        message = "robots.txt permitiu o endpoint. Revise a documentação e os Termos de Uso."
    elif result.status == "blocked":
        source.compliance_status = "blocked_by_robots"
        message = "O endpoint foi bloqueado pelo robots.txt; a fonte continua desativada."
    else:
        source.compliance_status = "robots_check_error"
        message = "Não foi possível validar robots.txt; a fonte continua desativada."

    db.commit()
    return RedirectResponse(url=f"/sources?message={quote(message)}", status_code=303)


@router.post("/sources/{source_id}/inspect-status")
def inspect_source_status(source_id: int, db: Session = Depends(get_db)) -> RedirectResponse:
    """Inspect the Jobicy status endpoint without changing feed approval."""
    source = db.get(JobSource, source_id)
    if source is None:
        return RedirectResponse(url="/sources?error=Fonte%20não%20encontrada", status_code=303)
    if source.name != "Jobicy" or not source.status_robots_target_url:
        return RedirectResponse(
            url=f"/sources?error={quote('Esta fonte não possui endpoint de status configurado.')}",
            status_code=303,
        )

    result = inspect_robots_policy(
        robots_url=source.robots_url,
        target_url=source.status_robots_target_url,
        user_agent=settings.user_agent,
    )
    source.status_robots_check_status = result.status
    source.status_robots_checked_at = datetime.now(UTC)
    source.status_robots_checked_path = result.target_url
    source.status_robots_check_details = result.details
    db.commit()

    if result.allowed:
        message = (
            "robots.txt permitiu o endpoint de status. A verificação de disponibilidade "
            "ficará disponível após a aprovação da fonte."
        )
    elif result.status == "blocked":
        message = (
            "O endpoint de status foi bloqueado pelo robots.txt. A busca normal continua "
            "independente desta verificação."
        )
    else:
        message = (
            "Não foi possível validar robots.txt para o endpoint de status. A verificação "
            "de disponibilidade permanece desativada."
        )
    return RedirectResponse(url=f"/sources?message={quote(message)}", status_code=303)


@router.post("/sources/{source_id}/approve")
def approve_source(
    source_id: int,
    documentation_reviewed: str | None = Form(default=None),
    terms_reviewed: str | None = Form(default=None),
    db: Session = Depends(get_db),
) -> RedirectResponse:
    """Enable a source only after fresh robots permission and both manual attestations."""
    source = db.get(JobSource, source_id)
    if source is None:
        return RedirectResponse(url="/sources?error=Fonte%20n%C3%A3o%20encontrada", status_code=303)
    if source.compliance_status == "retired":
        return RedirectResponse(
            url=f"/sources?error={quote('Esta fonte foi retirada do catálogo.')}",
            status_code=303,
        )

    if not source.robots_target_url.strip():
        source.enabled = False
        source.compliance_status = "pending_institutional_access"
        source.last_compliance_check_at = None
        source.terms_reviewed_at = None
        db.commit()
        message = (
            "A fonte não pode ser habilitada sem o endpoint oficial "
            "e a autorização institucional."
        )
        return RedirectResponse(url=f"/sources?error={quote(message)}", status_code=303)

    now = datetime.now(UTC)
    source.enabled = False
    checked_at = source.robots_checked_at
    if checked_at is not None and checked_at.tzinfo is None:
        checked_at = checked_at.replace(tzinfo=UTC)
    robots_is_fresh = (
        checked_at is not None
        and timedelta(0) <= now - checked_at <= timedelta(days=30)
    )
    robots_is_valid = (
        source.robots_check_status == "allowed"
        and source.robots_checked_path == source.robots_target_url
        and robots_is_fresh
    )
    attestations_complete = (
        documentation_reviewed == "true" and terms_reviewed == "true"
    )

    if not robots_is_valid or not attestations_complete:
        source.compliance_status = (
            "pending_robots_review"
            if source.robots_check_status == "allowed"
            else source.compliance_status
        )
        source.last_compliance_check_at = None
        source.terms_reviewed_at = None
        db.commit()
        message = (
            "A fonte não foi habilitada. Confirme o endpoint exato, a validade da verificação "
            "e as duas revisões obrigatórias."
        )
        return RedirectResponse(url=f"/sources?error={quote(message)}", status_code=303)

    source.enabled = True
    source.compliance_status = "approved"
    source.last_compliance_check_at = now
    source.terms_reviewed_at = now
    db.commit()
    return RedirectResponse(
        url=f"/sources?message={quote('Fonte aprovada e habilitada.')}",
        status_code=303,
    )


@router.post("/sources/{source_id}/disable")
def disable_source(source_id: int, db: Session = Depends(get_db)) -> RedirectResponse:
    """Disable a candidate source without deleting its review history."""
    source = db.get(JobSource, source_id)
    if source is None:
        return RedirectResponse(url="/sources?error=Fonte%20n%C3%A3o%20encontrada", status_code=303)
    source.enabled = False
    db.commit()
    return RedirectResponse(
        url=f"/sources?message={quote('Fonte desativada.')}",
        status_code=303,
    )
