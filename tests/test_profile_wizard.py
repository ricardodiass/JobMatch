from pathlib import Path

import yaml
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from jobmatch.config import settings
from jobmatch.database import Base, get_db
from jobmatch.main import app
from jobmatch.models import Profile
from jobmatch.services.github_importer import GitHubProfile, GitHubRepository
from security_helpers import post_with_csrf


def _wizard_client(tmp_path: Path, monkeypatch):
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    monkeypatch.setattr(settings, "storage_dir", tmp_path)

    def override_get_db():
        with factory() as session:
            yield session

    app.dependency_overrides[get_db] = override_get_db
    return TestClient(app), factory, engine


def test_profile_wizard_starts_with_only_the_resume_step(
    tmp_path: Path,
    monkeypatch,
) -> None:
    client, _factory, engine = _wizard_client(tmp_path, monkeypatch)
    try:
        response = client.get("/")

        assert response.status_code == 200
        assert 'action="/profile/upload"' in response.text
        assert 'name="resume"' in response.text
        assert 'name="github_url"' not in response.text
        assert 'name="career_goal"' not in response.text
        assert 'name="desired_level"' not in response.text
        assert "Envie seu currículo" in response.text
        assert "01 <span>/ 04</span>" in response.text
    finally:
        client.close()
        app.dependency_overrides.pop(get_db, None)
        engine.dispose()


def test_profile_wizard_moves_only_after_each_confirmation_and_reports_both_sources(
    tmp_path: Path,
    monkeypatch,
) -> None:
    client, factory, engine = _wizard_client(tmp_path, monkeypatch)
    resume_text = """Formação Acadêmica
Tecnologia em Análise e Desenvolvimento de Sistemas
Experiência Profissional
Atuação com Linux, monitoramento, infraestrutura e automação.
Certificações
Linux Avançado
Idiomas
Inglês intermediário
Competências
Python, Docker, Kubernetes, Grafana, Zabbix
"""
    github_profile = GitHubProfile(
        username="sample-infra",
        profile_url="https://github.com/sample-infra",
        display_name="Sample Infrastructure",
        bio="Infrastructure and DevOps projects",
        location="Brazil",
        public_repositories_count=2,
        repository_limit_reached=False,
        repositories=[
            GitHubRepository(
                name="infra-monitor",
                full_name="sample-infra/infra-monitor",
                url="https://github.com/sample-infra/infra-monitor",
                description="Linux infrastructure monitoring",
                language="Python",
                topics=["devops", "monitoring"],
                updated_at="2026-12-10T10:00:00Z",
                readme="Built with Python, Docker and Grafana.",
            ),
            GitHubRepository(
                name="automation-lab",
                full_name="sample-infra/automation-lab",
                url="https://github.com/sample-infra/automation-lab",
                description="Infrastructure automation",
                language="Shell",
                topics=["ansible", "automation"],
                updated_at="2026-12-11T10:00:00Z",
                readme="Linux administration scripts.",
            ),
        ],
    )
    monkeypatch.setattr(
        "jobmatch.web.routes.extract_resume_text",
        lambda _path: resume_text,
    )
    monkeypatch.setattr(
        "jobmatch.web.routes.import_public_github_profile",
        lambda *_args, **_kwargs: github_profile,
    )

    try:
        first_page = client.get("/")
        assert 'name="resume"' in first_page.text
        assert 'name="github_url"' not in first_page.text

        upload = post_with_csrf(
            client,
            "/profile/upload",
            path="/",
            files={
                "resume": (
                    "curriculo.pdf",
                    b"%PDF-1.7 fake test resume",
                    "application/pdf",
                )
            },
        )
        assert upload.status_code == 200
        assert 'name="github_url"' in upload.text
        assert 'name="career_goal"' not in upload.text
        assert "Currículo recebido" in upload.text

        github = post_with_csrf(
            client,
            "/profile/github",
            path="/",
            data={"github_url": "https://github.com/sample-infra"},
        )
        assert github.status_code == 200
        assert 'name="career_goal"' in github.text
        assert 'name="desired_level"' in github.text
        assert 'name="resume"' not in github.text
        assert "O que você está buscando?" in github.text

        preferences = post_with_csrf(
            client,
            "/profile/preferences",
            path="/",
            data={
                "career_goal": "DevOps e infraestrutura",
                "desired_level": "estagio",
                "work_mode": "hibrido",
                "locations": "Brasília - DF; remoto no Brasil",
                "salary_min": "",
                "priorities": "Linux, redes e automação",
            },
        )
        assert preferences.status_code == 200
        assert "Tudo pronto para analisar" in preferences.text
        assert 'action="/profile/analyze"' in preferences.text

        with factory() as session:
            profile = session.scalar(select(Profile))
            assert profile is not None
            assert profile.review_status == "ready_to_analyze"
            assert profile.github_url == "https://github.com/sample-infra"
            assert profile.career_goal == "DevOps e infraestrutura"

        analysis = post_with_csrf(
            client,
            "/profile/analyze",
            path="/",
        )
        assert analysis.status_code == 200
        assert "Feedback do currículo" in analysis.text
        assert "Feedback do GitHub" in analysis.text
        assert "2" in analysis.text
        assert "Experiência" in analysis.text or "Experiências" in analysis.text
        assert "Python" in analysis.text
        assert "Aguardando sua revisão" in analysis.text
        assert "Revisar dados e aprovar" in analysis.text

        with factory() as session:
            profile = session.scalar(select(Profile))
            assert profile is not None
            assert profile.review_status == "awaiting_review"

        review_page = client.get("/profile/review")
        assert review_page.status_code == 200
        assert 'name="profile_yaml"' in review_page.text
        draft_content = (
            tmp_path / "profile-draft.yaml"
        ).read_text(encoding="utf-8")
        draft_data = yaml.safe_load(draft_content)
        assert draft_data["sources"]["resume"]["text_characters"] == len(resume_text)

        approval = post_with_csrf(
            client,
            "/profile/approve",
            path="/profile/review",
            data={"profile_yaml": draft_content},
        )
        assert approval.status_code == 200
        assert "Perfil aprovado" in approval.text
        assert "Etapas concluídas: 5 de 5" in approval.text
        assert "Ver oportunidades" in approval.text
        assert (tmp_path / "profile.yaml").is_file()
    finally:
        client.close()
        app.dependency_overrides.pop(get_db, None)
        engine.dispose()


def test_profile_wizard_can_continue_with_existing_resume_and_go_back(
    tmp_path: Path,
    monkeypatch,
) -> None:
    client, factory, engine = _wizard_client(tmp_path, monkeypatch)
    resume_dir = tmp_path / "resumes"
    resume_dir.mkdir()
    resume_path = resume_dir / "current.pdf"
    resume_path.write_bytes(b"%PDF-1.7 already saved")

    with factory() as session:
        session.add(
            Profile(
                github_url="https://github.com/previous",
                career_goal="DevOps",
                desired_level="junior",
                work_mode="remoto",
                locations="Brasília",
                priorities="Linux",
                resume_original_name="current.pdf",
                resume_stored_name=resume_path.name,
                review_status="awaiting_upload",
            )
        )
        session.commit()

    try:
        page = client.get("/")
        assert "Currículo já armazenado" in page.text
        assert 'name="resume"' in page.text
        assert "required" not in next(
            line for line in page.text.splitlines() if 'id="resume"' in line
        )

        continue_with_existing = post_with_csrf(
            client,
            "/profile/upload",
            path="/",
            files={"resume": ("", b"", "application/pdf")},
        )
        assert continue_with_existing.status_code == 200
        assert 'name="github_url"' in continue_with_existing.text

        back = post_with_csrf(
            client,
            "/profile/back",
            path="/",
            data={"previous": "upload"},
        )
        assert back.status_code == 200
        assert "Currículo já armazenado" in back.text

        with factory() as session:
            profile = session.scalar(select(Profile))
            assert profile is not None
            assert profile.resume_stored_name == "current.pdf"
            assert profile.review_status == "awaiting_upload"
    finally:
        client.close()
        app.dependency_overrides.pop(get_db, None)
        engine.dispose()
