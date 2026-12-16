from datetime import UTC, datetime

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from jobmatch.database import Base, get_db
from jobmatch.main import app
from jobmatch.models import AutomationSettings, JobSource, Profile

NOW = datetime.now(UTC)


def make_client():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, autoflush=False, autocommit=False)

    def override_get_db():
        with factory() as session:
            yield session

    app.dependency_overrides[get_db] = override_get_db
    client = TestClient(app)
    return client, factory, engine


def add_ready_state(factory, *, enabled: bool = False, approved_profile: bool = True) -> None:
    with factory() as session:
        if approved_profile:
            session.add(
                Profile(
                    github_url="https://github.com/example",
                    career_goal="Python e DevOps",
                    desired_level="junior",
                    work_mode="remoto",
                    locations="Brasil",
                    priorities="Python Linux DevOps",
                    resume_original_name="cv.pdf",
                    resume_stored_name="cv.pdf",
                    review_status="approved",
                )
            )
        session.add(
            JobSource(
                name="Jobicy",
                access_method="api",
                base_url="https://jobicy.com/api/jobs",
                documentation_url="https://jobicy.com/jobs-rss-feed",
                terms_url="https://jobicy.com/jobs-rss-feed#fair-use",
                robots_url="https://jobicy.com/robots.txt",
                robots_target_url="https://jobicy.com/api/jobs",
                compliance_status="approved",
                enabled=True,
                last_compliance_check_at=NOW,
                robots_check_status="allowed",
                robots_checked_at=NOW,
                robots_checked_path="https://jobicy.com/api/jobs",
                terms_reviewed_at=NOW,
            )
        )
        session.add(
            AutomationSettings(
                id=1,
                enabled=enabled,
                keywords=["python", "backend", "devops", "linux"],
            )
        )
        session.commit()


def test_dashboard_shows_automation_controls_and_default_is_paused() -> None:
    client, factory, engine = make_client()
    add_ready_state(factory, enabled=False)
    try:
        response = client.get("/dashboard")
    finally:
        app.dependency_overrides.pop(get_db, None)
        engine.dispose()

    assert response.status_code == 200
    assert "Pesquisa automática" in response.text
    assert "Pausada" in response.text
    assert "Ativar pesquisa automática" in response.text
    assert "Execuções automáticas" in response.text


def test_automation_can_be_enabled_and_terms_are_normalized() -> None:
    client, factory, engine = make_client()
    add_ready_state(factory)
    try:
        response = client.post(
            "/dashboard/automation",
            data={
                "action": "enable",
                "keywords": " Python \nbackend\nDEVOPS\npython\nlinux ",
            },
            follow_redirects=False,
        )
        with factory() as session:
            automation = session.get(AutomationSettings, 1)
            assert automation is not None
            assert automation.enabled is True
            assert automation.keywords == ["Python", "backend", "DEVOPS", "linux"]
    finally:
        app.dependency_overrides.pop(get_db, None)
        engine.dispose()

    assert response.status_code == 303
    assert "automation_message=" in response.headers["location"]


def test_automation_cannot_be_enabled_without_approved_profile() -> None:
    client, factory, engine = make_client()
    add_ready_state(factory, approved_profile=False)
    try:
        response = client.post(
            "/dashboard/automation",
            data={"action": "enable", "keywords": "python"},
            follow_redirects=False,
        )
        with factory() as session:
            automation = session.get(AutomationSettings, 1)
            assert automation is not None
            assert automation.enabled is False
    finally:
        app.dependency_overrides.pop(get_db, None)
        engine.dispose()

    assert response.status_code == 303
    assert "automation_error=" in response.headers["location"]


def test_automation_can_be_paused_without_resubmitting_keywords() -> None:
    client, factory, engine = make_client()
    add_ready_state(factory, enabled=True)
    try:
        response = client.post(
            "/dashboard/automation",
            data={"action": "disable"},
            follow_redirects=False,
        )
        with factory() as session:
            automation = session.get(AutomationSettings, 1)
            assert automation is not None
            assert automation.enabled is False
    finally:
        app.dependency_overrides.pop(get_db, None)
        engine.dispose()

    assert response.status_code == 303
    assert "automation_message=" in response.headers["location"]
