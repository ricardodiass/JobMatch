from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]


def test_ci_runs_coverage_gate_and_dependency_audit() -> None:
    workflow = yaml.safe_load(
        (ROOT / ".github/workflows/ci.yml").read_text(encoding="utf-8")
    )
    steps = workflow["jobs"]["quality"]["steps"]
    names = [step["name"] for step in steps]

    assert "Run Ruff" in names
    coverage_step = next(step for step in steps if step["name"] == "Run tests with coverage")
    assert "--cov=jobmatch" in coverage_step["run"]
    assert "--cov-fail-under=55" in coverage_step["run"]

    audit_step = next(step for step in steps if step["name"] == "Audit Python dependencies")
    assert "pip-audit --skip-editable" in audit_step["run"]


def test_dependabot_updates_python_and_github_actions_weekly() -> None:
    config = yaml.safe_load(
        (ROOT / ".github/dependabot.yml").read_text(encoding="utf-8")
    )
    ecosystems = {entry["package-ecosystem"] for entry in config["updates"]}
    assert ecosystems == {"pip", "github-actions"}
    assert all(entry["schedule"]["interval"] == "weekly" for entry in config["updates"])
