import yaml
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from jobmatch.config import settings
from jobmatch.database import Base, get_db
from jobmatch.main import app
from jobmatch.models import JobMatchResult, JobPosting, JobSource, Profile


def read_project_file(relative_path: str) -> str:
    from pathlib import Path

    root = Path(__file__).resolve().parents[1]
    return (root / relative_path).read_text(encoding="utf-8")


def test_profile_status_shows_five_stepper_and_real_development_skills(
    tmp_path, monkeypatch
) -> None:
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    test_session = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    monkeypatch.setattr(settings, "storage_dir", tmp_path)

    profile_data = {
        "schema_version": 1,
        "profile_status": "approved",
        "personal": {"email": "sample@example.com", "phone": "11999999999"},
        "sources": {
            "resume": {"filename": "cv.pdf", "text_characters": 1200},
            "github": {
                "username": "sample",
                "profile_url": "https://github.com/sample",
                "public_repositories_count": 3,
                "repositories_imported": 2,
                "repository_limit_reached": False,
            },
        },
        "experience": ["Administração de Linux"],
        "education": ["Tecnologia em ADS"],
        "certifications": ["Linux Avançado"],
        "languages": ["Inglês intermediário"],
        "skills": [
            {
                "name": f"Skill {index:02d}",
                "classification": "comprovada",
                "evidence": [
                    {"source": "curriculum", "classification": "declarada"},
                    {"source": "github_language", "classification": "comprovada"},
                ],
            }
            for index in range(1, 11)
        ],
        "github": {
            "repositories": [
                {
                    "language": "Python",
                    "topics": [
                        "devops", "linux", "automation", "cloud", "docker",
                        "kubernetes", "monitoring", "security", "api", "testing",
                    ],
                },
                {"language": "Shell", "topics": ["linux", "automation"]},
            ]
        },
        "preferences": {
            "career_goal": "DevOps",
            "desired_level": "junior",
            "work_mode": "remoto",
            "locations": ["Brasília - DF"],
        },
    }
    (tmp_path / "profile.yaml").write_text(
        yaml.safe_dump(profile_data, allow_unicode=True, sort_keys=False),
        encoding="utf-8",
    )

    with test_session() as session:
        profile = Profile(
            github_url="https://github.com/sample",
            career_goal="DevOps",
            desired_level="junior",
            work_mode="remoto",
            locations="Brasília - DF",
            priorities="Linux",
            resume_original_name="cv.pdf",
            resume_stored_name="cv.pdf",
            review_status="approved",
        )
        source = JobSource(
            name="Example",
            access_method="api",
            base_url="https://example.com",
            documentation_url="https://example.com/docs",
            terms_url="https://example.com/terms",
            robots_url="https://example.com/robots.txt",
            compliance_status="pending_robots_review",
            enabled=False,
        )
        session.add_all([profile, source])
        session.flush()

        missing_skills = [
            ["Python", "Docker", "Linux"],
            ["Docker", "Linux", "Kubernetes"],
            ["Docker", "Kubernetes", "Terraform"],
        ]
        for index, missing in enumerate(missing_skills, start=1):
            posting = JobPosting(
                source_id=source.id,
                external_id=f"profile-status-{index}",
                duplicate_fingerprint=f"{index:064x}",
                title=f"DevOps Engineer {index}",
                company_name="Example Tech",
                description="A vacancy with enough source data.",
                job_url=f"https://example.com/jobs/{index}",
                application_url=f"https://example.com/jobs/{index}/apply",
                location_label="Brasil",
                work_mode="remoto",
                level="junior",
                technologies=["Python", "Linux"],
                availability_status="active",
            )
            session.add(posting)
            session.flush()
            session.add(
                JobMatchResult(
                    profile_id=profile.id,
                    job_posting_id=posting.id,
                    score=80 + index,
                    criterion_scores={"metadata": {"data_coverage": 75}},
                    requirements_met=["Python"],
                    requirements_missing=missing,
                    activity_keywords_matched=[],
                    activity_keywords_missing=[],
                    explanation="A match with sufficient data coverage.",
                )
            )
        session.commit()

    def override_get_db():
        with test_session() as session:
            yield session

    app.dependency_overrides[get_db] = override_get_db
    try:
        with TestClient(app) as client:
            response = client.get("/profile/status")
    finally:
        app.dependency_overrides.pop(get_db, None)
        engine.dispose()

    assert response.status_code == 200
    assert 'class="profile-process-stepper"' in response.text
    assert response.text.count('data-process-step') == 5
    assert "Perfil aprovado" in response.text
    assert 'class="profile-report-status-card"' not in response.text
    assert "Etapas concluídas: 5 de 5" not in response.text
    assert "class=\"profile-report-next-combined\"" in response.text
    assert "class=\"profile-report-title-row\"" in response.text
    stepper = response.text.split('class="profile-process-stepper"', 1)[1].split("</ol>", 1)[0]
    assert "<small>" not in stepper
    assert 'aria-label="Etapas do perfil"' in response.text
    assert response.text.count('class="profile-approved-badge') == 1
    assert 'class="profile-metric-number"' in response.text
    assert "Ver todas (10)" in response.text
    assert "Ver todos (10)" in response.text
    assert 'class="profile-development-skills"' in response.text
    assert "Docker" in response.text
    assert "Linux" in response.text
    assert "Kubernetes" in response.text
    assert "Identificada como requisito em 3 vaga(s)" in response.text
    assert "A ausência no currículo não significa" in response.text


def test_profile_report_combines_next_steps_and_uses_single_line_stepper() -> None:
    template = read_project_file("templates/profile_status.html")
    css = read_project_file("static/css/redesign.css")

    assert 'class="profile-report-next profile-report-next-combined"' in template
    assert "Atualizar meu perfil" in template
    assert "Ver oportunidades" in template
    assert 'aria-label="{{ step.label }} — {% if step.done %}Concluída' in template
    assert ".profile-process-stepper::before" in css
    assert ".profile-process-stepper li small { display: none; }" in css
    assert "grid-template-columns: repeat(5, minmax(0, 1fr));" in css
