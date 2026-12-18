from pathlib import Path

from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from jobmatch.config import settings
from jobmatch.database import Base, get_db
from jobmatch.main import app
from jobmatch.models import Profile
from security_helpers import post_with_csrf


def _profile_client(tmp_path: Path, monkeypatch):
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


def _profile_payload() -> dict[str, str]:
    return {
        "github_url": "https://github.com/example-user",
        "career_goal": "DevOps e infraestrutura",
        "desired_level": "estagio",
        "work_mode": "hibrido",
        "locations": "Brasília - DF",
        "salary_min": "",
        "priorities": "Linux, redes e automação",
    }


def test_existing_profile_can_be_saved_without_reuploading_resume(
    tmp_path: Path,
    monkeypatch,
) -> None:
    client, factory, engine = _profile_client(tmp_path, monkeypatch)
    resume_dir = tmp_path / "resumes"
    resume_dir.mkdir()
    resume_path = resume_dir / "existing-resume.pdf"
    original_resume = b"%PDF-1.7 original saved resume"
    resume_path.write_bytes(original_resume)

    with factory() as session:
        session.add(
            Profile(
                github_url="https://github.com/old-user",
                career_goal="Desenvolvimento",
                desired_level="junior",
                work_mode="remoto",
                locations="São Paulo",
                priorities="Python",
                resume_original_name="curriculo-anterior.pdf",
                resume_stored_name=resume_path.name,
                review_status="approved",
            )
        )
        session.commit()

    try:
        restarted = post_with_csrf(
            client,
            "/profile/restart",
            path="/",
        )
        assert restarted.status_code == 200
        page = client.get("/")
        assert page.status_code == 200
        assert "Currículo já armazenado" in page.text
        resume_input = next(
            line for line in page.text.splitlines() if 'id="resume"' in line
        )
        assert "required" not in resume_input

        response = post_with_csrf(
            client,
            "/profile",
            path="/",
            data=_profile_payload(),
            files={"resume": ("", b"", "application/pdf")},
        )

        assert response.status_code == 200
        assert response.history
        assert response.history[0].status_code == 303
        assert response.history[0].headers["location"] == "/?saved=1"
        assert response.url.path == "/"
        assert response.url.query == b"saved=1"
        assert resume_path.read_bytes() == original_resume

        with factory() as session:
            profile = session.scalar(select(Profile))
            assert profile is not None
            assert profile.github_url == "https://github.com/example-user"
            assert profile.career_goal == "DevOps e infraestrutura"
            assert profile.resume_original_name == "curriculo-anterior.pdf"
            assert profile.resume_stored_name == "existing-resume.pdf"
            assert profile.review_status == "awaiting_import"
    finally:
        client.close()
        app.dependency_overrides.pop(get_db, None)
        engine.dispose()


def test_existing_profile_can_replace_its_saved_resume(
    tmp_path: Path,
    monkeypatch,
) -> None:
    client, factory, engine = _profile_client(tmp_path, monkeypatch)
    resume_dir = tmp_path / "resumes"
    resume_dir.mkdir()
    previous_path = resume_dir / "previous.pdf"
    previous_path.write_bytes(b"%PDF-1.7 previous resume")

    with factory() as session:
        session.add(
            Profile(
                github_url="https://github.com/example-user",
                career_goal="DevOps",
                desired_level="estagio",
                work_mode="hibrido",
                locations="Brasília",
                priorities="Linux",
                resume_original_name="previous.pdf",
                resume_stored_name=previous_path.name,
                review_status="approved",
            )
        )
        session.commit()

    replacement_bytes = b"%PDF-1.7 replacement resume"
    try:
        response = post_with_csrf(
            client,
            "/profile",
            path="/",
            data=_profile_payload(),
            files={"resume": ("new-curriculo.pdf", replacement_bytes, "application/pdf")},
        )

        assert response.status_code == 200
        assert response.history
        assert response.history[0].status_code == 303
        assert response.history[0].headers["location"] == "/?saved=1"
        with factory() as session:
            profile = session.scalar(select(Profile))
            assert profile is not None
            assert profile.resume_original_name == "new-curriculo.pdf"
            assert profile.resume_stored_name != previous_path.name
            new_path = resume_dir / profile.resume_stored_name
            assert new_path.read_bytes() == replacement_bytes
        assert not previous_path.exists()
    finally:
        client.close()
        app.dependency_overrides.pop(get_db, None)
        engine.dispose()


def test_first_profile_save_still_requires_a_resume(
    tmp_path: Path,
    monkeypatch,
) -> None:
    client, factory, engine = _profile_client(tmp_path, monkeypatch)
    try:
        response = post_with_csrf(
            client,
            "/profile",
            path="/",
            data=_profile_payload(),
            files={"resume": ("", b"", "application/pdf")},
        )

        assert response.status_code == 400
        assert "No primeiro cadastro, o envio do currículo é obrigatório." in response.text
        with factory() as session:
            assert session.scalar(select(Profile)) is None
    finally:
        client.close()
        app.dependency_overrides.pop(get_db, None)
        engine.dispose()
