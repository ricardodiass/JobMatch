import re
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import unquote

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from jobmatch.config import settings
from jobmatch.database import Base, get_db
from jobmatch.main import app
from jobmatch.models import AutomationSettings, JobSource, Profile, SearchRun
from jobmatch.services.automation_scheduler import AVAILABILITY_SCHEDULER_JOB_ID
from security_helpers import post_with_csrf

NOW = datetime.now(UTC)


@pytest.fixture
def automation_client(tmp_path: Path, monkeypatch):
    private_storage = tmp_path / "private"
    private_storage.mkdir()
    (private_storage / "profile.yaml").write_text(
        "profile_status: approved\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(settings, "storage_dir", private_storage)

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
    try:
        with TestClient(app) as client:
            yield client, factory
    finally:
        app.dependency_overrides.pop(get_db, None)
        engine.dispose()


def add_ready_state(
    factory,
    *,
    enabled: bool = False,
    approved_profile: bool = True,
    status_endpoint_approved: bool = False,
) -> None:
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
                status_robots_target_url="https://jobicy.com/api/jobs/status",
                status_robots_check_status=(
                    "allowed" if status_endpoint_approved else "not_checked"
                ),
                status_robots_checked_at=NOW if status_endpoint_approved else None,
                status_robots_checked_path=(
                    "https://jobicy.com/api/jobs/status"
                    if status_endpoint_approved
                    else None
                ),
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


def test_dashboard_shows_automation_controls_and_default_is_paused(
    automation_client,
) -> None:
    client, factory = automation_client
    add_ready_state(factory, enabled=False)

    response = client.get("/dashboard")

    assert response.status_code == 200
    assert "Pesquisa automática" in response.text
    assert "Pausada" in response.text
    assert "Ativar pesquisa automática" in response.text
    assert "Execuções automáticas" in response.text
    assert 'data-automation-form' in response.text
    assert 'data-automation-feedback' in response.text
    assert 'data-automation-keyword-input' in response.text
    assert 'data-automation-keyword-add' in response.text
    assert 'data-automation-keyword-chips' in response.text
    assert 'name="keywords"' in response.text
    assert 'hidden data-max-keywords="6"' in response.text
    assert "Adicione os termos que deseja pesquisar" in response.text
    assert "python" in response.text
    assert "backend" in response.text


def test_paused_automation_does_not_show_a_running_countdown(
    automation_client,
) -> None:
    client, factory = automation_client
    add_ready_state(factory, enabled=False)

    with factory() as session:
        automation = session.get(AutomationSettings, 1)
        assert automation is not None
        automation.last_run_at = NOW
        session.commit()

    response = client.get("/dashboard")

    assert response.status_code == 200
    assert 'data-search-countdown' not in response.text
    assert "Automação pausada" in response.text
    assert "Pausada" in response.text


def test_automation_waits_for_profile_file_and_does_not_offer_activation(
    automation_client,
) -> None:
    client, factory = automation_client
    add_ready_state(factory, enabled=True)
    (settings.storage_dir / "profile.yaml").unlink()

    response = client.get("/dashboard")

    assert response.status_code == 200
    assert "Arquivo do perfil aprovado não encontrado" in response.text
    assert "Aguardando pré-requisito" in response.text
    assert 'data-search-countdown' not in response.text
    assert re.search(r'data-automation-enable\s+disabled', response.text)
    assert "Desativar automação" in response.text


def test_live_overview_refreshes_automation_badge_and_controls(
    automation_client,
) -> None:
    client, factory = automation_client
    add_ready_state(factory, enabled=True)

    with factory() as session:
        automation = session.get(AutomationSettings, 1)
        assert automation is not None
        automation.enabled = False
        session.commit()

    response = client.get("/dashboard/live-overview")

    assert response.status_code == 200
    assert 'id="dashboard-automation-state-live"' in response.text
    assert 'data-automation-state-label>Pausada</span>' in response.text
    assert 'id="dashboard-automation-controls-live"' in response.text
    assert re.search(r'data-automation-disable[^>]*hidden', response.text, re.DOTALL)


def test_automation_history_shows_latest_unique_keywords_and_is_not_cached(
    automation_client,
) -> None:
    client, factory = automation_client
    add_ready_state(factory)

    with factory() as session:
        session.add_all(
            [
                SearchRun(
                    triggered_by="scheduled",
                    status="completed",
                    query_parameters={"tag": "Python", "source_name": "Jobicy"},
                    records_received=12,
                    postings_created=2,
                    created_at=datetime(2026, 12, 18, 9, 0, tzinfo=UTC),
                ),
                SearchRun(
                    triggered_by="scheduled",
                    status="completed",
                    query_parameters={"tag": " python ", "source_name": "Jobicy"},
                    records_received=28,
                    postings_created=5,
                    postings_updated=3,
                    created_at=datetime(2026, 12, 18, 10, 0, tzinfo=UTC),
                ),
                SearchRun(
                    triggered_by="scheduled",
                    status="partial",
                    query_parameters={"tag": "Linux", "source_name": "Remote OK"},
                    records_received=7,
                    postings_created=1,
                    created_at=datetime(2026, 12, 18, 11, 0, tzinfo=UTC),
                ),
            ]
        )
        session.commit()

    response = client.get("/dashboard/automation-history")

    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store, max-age=0"
    assert 'data-automation-history' in response.text
    assert 'data-automation-history-refresh' in response.text
    assert "2" in response.text
    assert response.text.count("<strong> python  · Jobicy</strong>") == 1
    assert (
        "28 anúncios recebidos · 5 vagas novas · 3 vagas atualizadas"
        in response.text
    )
    assert (
        "7 anúncios recebidos · 1 vaga nova · 0 vagas atualizadas"
        in response.text
    )
    assert "Parcial" in response.text
    assert "Atualiza automaticamente a cada minuto" in response.text


def test_automation_can_be_enabled_and_terms_are_normalized(
    automation_client,
) -> None:
    client, factory = automation_client
    add_ready_state(factory)

    response = post_with_csrf(
        client,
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

    assert response.status_code == 303
    assert "automation_message=" in response.headers["location"]
    assert response.headers["location"].endswith("#automation")


def test_automation_ajax_enable_returns_json_without_redirect(
    automation_client,
) -> None:
    client, factory = automation_client
    add_ready_state(factory)

    response = post_with_csrf(client, 
        "/dashboard/automation",
        data={"action": "enable", "keywords": "python\nbackend"},
        headers={
            "Accept": "application/json",
            "X-Requested-With": "XMLHttpRequest",
        },
        follow_redirects=False,
    )

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("application/json")
    assert response.json() == {
        "success": True,
        "message": (
            "Termos salvos. A pesquisa automática continua ativa e respeita "
            "o intervalo mínimo de uma hora."
        ),
        "enabled": True,
        "keywords": ["python", "backend"],
    }
    assert "location" not in response.headers


def test_automation_ajax_pause_returns_json_without_redirect(
    automation_client,
) -> None:
    client, factory = automation_client
    add_ready_state(factory, enabled=True)

    response = post_with_csrf(
        client,
        "/dashboard/automation",
        data={"action": "disable"},
        headers={"Accept": "application/json"},
        follow_redirects=False,
    )

    assert response.status_code == 200
    assert response.json()["success"] is True
    assert response.json()["enabled"] is False
    assert response.json()["message"] == "Pesquisa automática pausada."
    assert "location" not in response.headers


def test_automation_ajax_validation_error_returns_json(
    automation_client,
) -> None:
    client, factory = automation_client
    add_ready_state(factory)
    response = post_with_csrf(client, 
        "/dashboard/automation",
        data={"action": "enable", "keywords": ""},
        headers={"Accept": "application/json"},
        follow_redirects=False,
    )

    assert response.status_code == 400
    assert response.json()["success"] is False
    assert "palavras-chave" in response.json()["message"]
    assert "location" not in response.headers


def test_automation_cannot_be_enabled_without_approved_profile(
    automation_client,
) -> None:
    client, factory = automation_client
    add_ready_state(factory, approved_profile=False)

    response = post_with_csrf(client, 
        "/dashboard/automation",
        data={"action": "enable", "keywords": "python"},
        follow_redirects=False,
    )
    with factory() as session:
        automation = session.get(AutomationSettings, 1)
        assert automation is not None
        assert automation.enabled is False

    assert response.status_code == 303
    assert "automation_error=" in response.headers["location"]
    assert response.headers["location"].endswith("#automation")


def test_automation_cannot_be_enabled_when_approved_profile_file_is_missing(
    automation_client,
) -> None:
    client, factory = automation_client
    add_ready_state(factory)
    (settings.storage_dir / "profile.yaml").unlink()

    response = post_with_csrf(
        client,
        "/dashboard/automation",
        data={"action": "enable", "keywords": "python"},
        follow_redirects=False,
    )

    with factory() as session:
        automation = session.get(AutomationSettings, 1)
        assert automation is not None
        assert automation.enabled is False

    assert response.status_code == 303
    assert "automation_error=" in response.headers["location"]


def test_automation_cannot_be_enabled_when_source_is_disabled(
    automation_client,
) -> None:
    client, factory = automation_client
    add_ready_state(factory)
    with factory() as session:
        source = session.query(JobSource).filter_by(name="Jobicy").one()
        source.enabled = False
        session.commit()

    response = post_with_csrf(client, 
        "/dashboard/automation",
        data={"action": "enable", "keywords": "python"},
        follow_redirects=False,
    )
    with factory() as session:
        automation = session.get(AutomationSettings, 1)
        assert automation is not None
        assert automation.enabled is False

    assert response.status_code == 303
    assert "automation_error=" in response.headers["location"]


def test_automation_can_be_paused_without_resubmitting_keywords(
    automation_client,
) -> None:
    client, factory = automation_client
    add_ready_state(factory, enabled=True)

    response = post_with_csrf(client, 
        "/dashboard/automation",
        data={"action": "disable"},
        follow_redirects=False,
    )
    with factory() as session:
        automation = session.get(AutomationSettings, 1)
        assert automation is not None
        assert automation.enabled is False

    assert response.status_code == 303
    assert "automation_message=" in response.headers["location"]


def test_dashboard_shows_daily_availability_controls_and_disabled_default(
    automation_client,
) -> None:
    client, factory = automation_client
    add_ready_state(factory, status_endpoint_approved=True)

    response = client.get("/dashboard")

    assert response.status_code == 200
    assert "Verificação diária de disponibilidade" in response.text
    assert "No máximo uma vez a cada 24 horas" in response.text
    assert "Ativar verificação diária" in response.text

    with factory() as session:
        automation = session.get(AutomationSettings, 1)
        assert automation is not None
        assert automation.availability_auto_enabled is False


def test_daily_availability_automation_requires_status_robots_review(
    automation_client,
) -> None:
    client, factory = automation_client
    add_ready_state(factory, status_endpoint_approved=False)

    response = post_with_csrf(
        client,
        "/dashboard/availability-automation",
        data={"action": "enable"},
        follow_redirects=False,
    )

    assert response.status_code == 303
    assert "availability_automation_error=" in response.headers["location"]
    with factory() as session:
        automation = session.get(AutomationSettings, 1)
        assert automation is not None
        assert automation.availability_auto_enabled is False


def test_daily_availability_automation_can_be_enabled_and_paused(
    automation_client,
) -> None:
    client, factory = automation_client
    add_ready_state(factory, approved_profile=False, status_endpoint_approved=True)

    class RecordingScheduler:
        running = True

        def __init__(self) -> None:
            self.calls = []

        def modify_job(self, job_id, **changes) -> None:
            self.calls.append((job_id, changes))

    scheduler = RecordingScheduler()
    client.app.state.automation_scheduler = scheduler

    enabled = post_with_csrf(
        client,
        "/dashboard/availability-automation",
        data={"action": "enable"},
        follow_redirects=False,
    )
    assert enabled.status_code == 303
    assert "availability_automation_message=" in enabled.headers["location"]
    assert "primeira consulta foi agendada para agora" in unquote(enabled.headers["location"])
    assert len(scheduler.calls) == 1
    scheduled_job_id, scheduled_changes = scheduler.calls[0]
    assert scheduled_job_id == AVAILABILITY_SCHEDULER_JOB_ID
    assert scheduled_changes["next_run_time"].tzinfo is not None
    with factory() as session:
        automation = session.get(AutomationSettings, 1)
        assert automation is not None
        assert automation.availability_auto_enabled is True

    paused = post_with_csrf(
        client,
        "/dashboard/availability-automation",
        data={"action": "disable"},
        follow_redirects=False,
    )
    assert paused.status_code == 303
    assert "availability_automation_message=" in paused.headers["location"]
    with factory() as session:
        automation = session.get(AutomationSettings, 1)
        assert automation is not None
        assert automation.availability_auto_enabled is False
