"""Profile intake routes for the local web interface."""

from decimal import Decimal, InvalidOperation
from pathlib import Path

from fastapi import APIRouter, Depends, File, Form, Request, UploadFile
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy import select
from sqlalchemy.orm import Session
from starlette.templating import Jinja2Templates

from jobmatch.config import settings
from jobmatch.database import get_db
from jobmatch.models import Profile
from jobmatch.services.profile_input import (
    normalize_github_profile_url,
    store_resume,
    validate_resume_file,
)

router = APIRouter()
PROJECT_ROOT = Path(__file__).resolve().parents[3]
templates = Jinja2Templates(directory=str(PROJECT_ROOT / "templates"))


@router.get("/", response_class=HTMLResponse)
def index(request: Request, db: Session = Depends(get_db)) -> HTMLResponse:
    profile = db.scalar(select(Profile).order_by(Profile.id.desc()).limit(1))
    return templates.TemplateResponse(
        request=request,
        name="index.html",
        context={"profile": profile, "message": None, "error": None},
    )


@router.post("/profile", response_class=HTMLResponse)
async def save_profile(
    request: Request,
    resume: UploadFile = File(...),
    github_url: str = Form(...),
    career_goal: str = Form(...),
    desired_level: str = Form(...),
    work_mode: str = Form(...),
    locations: str = Form(""),
    salary_min: str = Form(""),
    priorities: str = Form(""),
    db: Session = Depends(get_db),
) -> HTMLResponse:
    """Validate the intake form and store its data locally."""
    try:
        normalized_github_url = normalize_github_profile_url(github_url)
        content = await resume.read(settings.max_resume_size_bytes + 1)
        suffix = validate_resume_file(
            resume.filename or "",
            content,
            settings.max_resume_size_bytes,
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

        stored_name = store_resume(content, suffix, settings.storage_dir)
        profile = db.scalar(select(Profile).order_by(Profile.id.desc()).limit(1))

        if profile is None:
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
            previous_file = settings.storage_dir / "resumes" / profile.resume_stored_name
            profile.github_url = normalized_github_url
            profile.career_goal = career_goal.strip()
            profile.desired_level = desired_level
            profile.work_mode = work_mode
            profile.locations = locations.strip()
            profile.salary_min = salary_value
            profile.priorities = priorities.strip()
            profile.resume_original_name = Path(resume.filename or "curriculo").name
            profile.resume_stored_name = stored_name
            profile.review_status = "awaiting_import"

        db.commit()
        if previous_file is not None and previous_file.exists():
            previous_file.unlink()
        return RedirectResponse(url="/?saved=1", status_code=303)

    except ValueError as exc:
        return templates.TemplateResponse(
            request=request,
            name="index.html",
            context={"profile": None, "message": None, "error": str(exc)},
            status_code=400,
        )
    finally:
        await resume.close()
