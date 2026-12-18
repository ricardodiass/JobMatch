from pathlib import Path

import yaml

PROJECT_ROOT = Path(__file__).resolve().parents[1]


def _yaml(path: str) -> dict:
    return yaml.safe_load((PROJECT_ROOT / path).read_text(encoding="utf-8"))


def test_local_compose_uses_postgres_and_binds_app_to_loopback() -> None:
    compose = _yaml("compose.yaml")
    app = compose["services"]["app"]
    database = compose["services"]["db"]

    assert app["environment"]["APP_ENV"] == "development"
    assert app["environment"]["DATABASE_URL"].startswith("postgresql+psycopg://")
    assert app["environment"]["CSRF_SECRET_KEY"] == "${CSRF_SECRET_KEY:-}"
    assert app["ports"] == ["127.0.0.1:8000:8000"]
    assert app["depends_on"]["db"]["condition"] == "service_healthy"
    assert app["read_only"] is True
    assert "jobmatch_private:/app/data/private" in app["volumes"]
    assert database["image"].startswith("postgres:")
    assert "jobmatch_postgres:/var/lib/postgresql/data" in database["volumes"]
    assert "ports" not in database
    healthcheck = database["healthcheck"]["test"][1]
    assert "$POSTGRES_USER" in healthcheck
    assert "$POSTGRES_DB" in healthcheck


def test_production_compose_requires_authentication_and_secure_csrf_cookie() -> None:
    compose = _yaml("compose.production.yaml")
    environment = compose["services"]["app"]["environment"]

    assert environment["APP_ENV"] == "production"
    assert environment["CSRF_COOKIE_SECURE"] == "true"
    assert "${AUTH_USERNAME:?" in environment["AUTH_USERNAME"]
    assert "${AUTH_PASSWORD:?" in environment["AUTH_PASSWORD"]
    assert "${CSRF_SECRET_KEY:?" in environment["CSRF_SECRET_KEY"]


def test_docker_image_runs_as_non_root_and_has_healthcheck() -> None:
    dockerfile = (PROJECT_ROOT / "Dockerfile").read_text(encoding="utf-8")

    assert "USER jobmatch" in dockerfile
    assert "HEALTHCHECK" in dockerfile
    assert "jobmatch.main:app" in dockerfile
    assert "COPY" in dockerfile
    assert "COPY --chown=jobmatch:jobmatch scripts/ ./scripts/" in dockerfile
    assert ".env" not in dockerfile


def test_environment_templates_contain_only_placeholders() -> None:
    development = (PROJECT_ROOT / ".env.docker.example").read_text(encoding="utf-8")
    production = (PROJECT_ROOT / ".env.production.example").read_text(encoding="utf-8")

    assert "POSTGRES_PASSWORD=replace-with-" in development
    assert "AUTH_PASSWORD=replace-with-" in production
    assert "CSRF_SECRET_KEY=replace-with-" in production
    assert "CSRF_SECRET_KEY=replace-with-" in development


def test_dockerignore_excludes_real_environment_files() -> None:
    dockerignore = (PROJECT_ROOT / ".dockerignore").read_text(encoding="utf-8")

    assert ".env.*" in dockerignore
    assert "!.env.docker.example" not in dockerignore
    assert "!.env.production.example" not in dockerignore


def test_migration_inputs_and_backups_are_ignored_by_git_and_docker() -> None:
    gitignore = (PROJECT_ROOT / ".gitignore").read_text(encoding="utf-8")
    dockerignore = (PROJECT_ROOT / ".dockerignore").read_text(encoding="utf-8")

    for directory in ("migration-input/", "migration-backups/"):
        assert directory in gitignore
        assert directory.rstrip("/") in dockerignore
