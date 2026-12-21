"""Private job application tracking and status transitions."""

from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from jobmatch.models import JobApplication, JobPosting

APPLICATION_PRIORITIES = {
    "high": "Alta",
    "normal": "Normal",
    "low": "Baixa",
}

APPLICATION_STATUSES = {
    "interested": "Interessado",
    "preparing": "Preparando candidatura",
    "applied": "Candidatado",
    "interview": "Entrevista",
    "offer": "Oferta recebida",
    "rejected": "Não selecionado",
    "withdrawn": "Desistiu",
}
_APPLIED_STATUSES = {"applied", "interview", "offer", "rejected", "withdrawn"}
MAX_APPLICATION_NOTES_LENGTH = 5000


def save_application(
    session: Session,
    *,
    profile_id: int,
    posting_id: int,
    now: datetime | None = None,
    priority: str = "normal",
) -> tuple[JobApplication, bool]:
    """Save a vacancy for follow-up without downgrading an existing application."""
    if priority not in APPLICATION_PRIORITIES:
        raise ValueError("Selecione uma prioridade válida para a candidatura.")
    current_time = now or datetime.now(UTC)
    existing = session.scalar(
        select(JobApplication).where(
            JobApplication.profile_id == profile_id,
            JobApplication.job_posting_id == posting_id,
        )
    )
    if existing is not None:
        return existing, False

    posting = session.get(JobPosting, posting_id)
    if posting is None:
        raise ValueError("A oportunidade não foi encontrada.")
    if posting.duplicate_of_id is not None:
        posting_id = posting.duplicate_of_id
        existing = session.scalar(
            select(JobApplication).where(
                JobApplication.profile_id == profile_id,
                JobApplication.job_posting_id == posting_id,
            )
        )
        if existing is not None:
            return existing, False

    application = JobApplication(
        profile_id=profile_id,
        job_posting_id=posting_id,
        status="interested",
        priority=priority,
        notes="",
        status_changed_at=current_time,
    )
    session.add(application)
    session.flush()
    return application, True


def update_application(
    session: Session,
    *,
    application_id: int,
    profile_id: int,
    status: str,
    notes: str,
    priority: str | None = None,
    now: datetime | None = None,
) -> JobApplication:
    """Update a user's own application state and notes with strict validation."""
    if status not in APPLICATION_STATUSES:
        raise ValueError("Selecione um status válido para a candidatura.")
    if priority is not None and priority not in APPLICATION_PRIORITIES:
        raise ValueError("Selecione uma prioridade válida para a candidatura.")
    clean_notes = notes.strip()
    if len(clean_notes) > MAX_APPLICATION_NOTES_LENGTH:
        raise ValueError(
            f"As observações devem ter no máximo {MAX_APPLICATION_NOTES_LENGTH} caracteres."
        )

    application = session.scalar(
        select(JobApplication).where(
            JobApplication.id == application_id,
            JobApplication.profile_id == profile_id,
        )
    )
    if application is None:
        raise ValueError("A candidatura não foi encontrada no seu perfil.")

    current_time = now or datetime.now(UTC)
    if application.status != status:
        application.status = status
        application.status_changed_at = current_time
    application.notes = clean_notes
    if priority is not None:
        application.priority = priority
    if status in _APPLIED_STATUSES and application.applied_at is None:
        application.applied_at = current_time
    session.flush()
    return application

 
def delete_application(session: Session, *, application_id: int, profile_id: int) -> None:
    """Remove only the private follow-up record, never the source posting."""
    application = session.scalar(
        select(JobApplication).where(
            JobApplication.id == application_id,
            JobApplication.profile_id == profile_id,
        )
    )
    if application is None:
        raise ValueError("A candidatura não foi encontrada no seu perfil.")
    session.delete(application)
    session.flush()
