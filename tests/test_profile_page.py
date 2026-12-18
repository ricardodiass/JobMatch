from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from jobmatch.database import Base, get_db
from jobmatch.main import app


def test_profile_setup_initially_shows_only_resume_upload() -> None:
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    test_session = sessionmaker(bind=engine, autoflush=False, autocommit=False)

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
    assert "Envie seu currículo" in response.text
    assert 'action="/profile/upload"' in response.text
    assert 'name="resume"' in response.text
    assert 'name="github_url"' not in response.text
    assert 'name="career_goal"' not in response.text
    assert 'name="desired_level"' not in response.text
    assert 'name="work_mode"' not in response.text
    assert "01 <span>/ 04</span>" in response.text
    assert "Seu currículo permanece sob seu controle" in response.text
