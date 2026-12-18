from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from jobmatch.database import Base, get_db
from jobmatch.main import app
from jobmatch.models import Profile


def test_profile_setup_page_renders_guided_three_step_experience() -> None:
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    test_session = sessionmaker(bind=engine, autoflush=False, autocommit=False)

    with test_session() as session:
        session.add(
            Profile(
                github_url="https://github.com/example",
                career_goal="DevOps e infraestrutura",
                desired_level="estagio",
                work_mode="hibrido",
                locations="Brasília - DF",
                priorities="Linux, redes e automação",
                resume_original_name="curriculo.pdf",
                resume_stored_name="curriculo-test.pdf",
                review_status="approved",
            )
        )
        session.commit()

    def override_get_db():
        with test_session() as session:
            yield session

    app.dependency_overrides[get_db] = override_get_db
    try:
        with TestClient(app) as client:
            response = client.get("/")
    finally:
        app.dependency_overrides.pop(get_db, None)
        engine.dispose()

    assert response.status_code == 200
    assert 'class="profile-hero-progress"' in response.text
    assert response.text.count('data-step-panel="') == 3
    assert response.text.count("data-step-next") == 2
    assert response.text.count("data-step-prev") == 2
    assert "profile-stepper" in response.text
    assert 'data-profile-progress-fill' in response.text
    assert 'class="profile-guide-steps"' in response.text
    assert 'data-step-aside="0"' in response.text
    assert 'data-step-aside="1"' in response.text
    assert 'data-step-aside="2"' in response.text
    assert 'class="profile-extraction-grid"' in response.text
    assert "Experiências" in response.text
    assert "Formação" in response.text
    assert "Competências" in response.text
    assert "Complementos" in response.text
    assert 'data-step-jump="0"' in response.text
    assert 'data-step-jump="1"' in response.text
    assert 'data-step-jump="2"' in response.text
    assert 'data-profile-progress-fill' in response.text
    assert 'data-profile-form' in response.text
    assert 'action="/profile"' in response.text
    assert 'name="resume"' in response.text
    assert 'name="career_goal"' in response.text
    assert 'name="desired_level"' in response.text
    assert 'name="work_mode"' in response.text
    assert 'name="github_url"' in response.text
    assert ">DevOps e infraestrutura</textarea>" in response.text
    assert 'value="https://github.com/example"' in response.text
    assert "Analisar currículo e GitHub" in response.text
    assert "Perfil aprovado" in response.text
