"""Recalculate persisted matches using only the approved local profile YAML."""

from pathlib import Path
from typing import Any

import yaml
from sqlalchemy import select
from sqlalchemy.orm import Session

from jobmatch.models import JobPosting, Profile
from jobmatch.services.matching_engine import load_matching_config, score_job
from jobmatch.services.vacancy_repository import upsert_match_result


def load_approved_profile(profile_path: Path) -> dict[str, Any]:
    """Load a profile YAML file only when it has an explicit approved status."""
    if not profile_path.is_file():
        raise ValueError("Perfil aprovado não encontrado. Aprove seu perfil antes de calcular.")
    try:
        profile_data = yaml.safe_load(profile_path.read_text(encoding="utf-8"))
    except yaml.YAMLError as exc:
        raise ValueError("O arquivo de perfil aprovado contém YAML inválido.") from exc

    if not isinstance(profile_data, dict):
        raise ValueError("O arquivo de perfil aprovado está vazio ou inválido.")
    if profile_data.get("schema_version") != 1:
        raise ValueError("Versão do perfil incompatível com o motor de compatibilidade.")
    if profile_data.get("profile_status") != "approved":
        raise ValueError("O perfil ainda não foi aprovado na interface.")

    for key, expected_type in (
        ("skills", list),
        ("preferences", dict),
        ("personal", dict),
        ("education", list),
        ("experience", list),
    ):
        if not isinstance(profile_data.get(key), expected_type):
            raise ValueError(f"A seção {key} do perfil aprovado está inválida.")

    return profile_data


def recalculate_profile_matches(
    session: Session,
    *,
    profile_path: Path,
    matching_config_path: Path | None = None,
) -> int:
    """Re-score all non-duplicate stored vacancies for the latest approved profile.

    This function does not perform network requests or collect any external data.
    The caller owns the transaction and should commit or roll it back.
    """
    profile_record = session.scalar(
        select(Profile).order_by(Profile.id.desc()).limit(1)
    )
    if profile_record is None or profile_record.review_status != "approved":
        raise ValueError("Cadastre e aprove seu perfil antes de calcular compatibilidades.")

    profile_data = load_approved_profile(profile_path)
    matching_config = load_matching_config(matching_config_path)

    postings = session.scalars(
        select(JobPosting)
        .where(JobPosting.duplicate_of_id.is_(None))
        .order_by(JobPosting.id.asc())
    ).all()

    for posting in postings:
        job_data = {
            "title": posting.title,
            "description": posting.description,
            "technologies": posting.technologies,
            "activities": posting.activities,
            "level": posting.level,
            "work_mode": posting.work_mode,
            "locations": posting.locations,
            "education_requirements": posting.education_requirements,
        }
        match_data = score_job(profile_data, job_data, config=matching_config)
        upsert_match_result(
            session,
            profile_id=profile_record.id,
            posting_id=posting.id,
            result=match_data,
        )

    session.flush()
    return len(postings)
