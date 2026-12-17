"""Load and seed the reviewed candidate source catalog without enabling collectors."""

from pathlib import Path
from typing import Any

import yaml
from sqlalchemy import select
from sqlalchemy.orm import Session

from jobmatch.models import JobSource

PROJECT_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_CATALOG_PATH = PROJECT_ROOT / "config" / "sources.yaml"
RETIRED_SOURCE_NAMES = {"Adzuna", "Greenhouse Job Board API", "Remotive"}


def load_source_catalog(path: Path | None = None) -> list[dict[str, Any]]:
    """Load source definitions from YAML and validate their required references."""
    catalog_path = path or DEFAULT_CATALOG_PATH
    if not catalog_path.is_file():
        raise FileNotFoundError(f"Catálogo de fontes não encontrado: {catalog_path}")

    payload = yaml.safe_load(catalog_path.read_text(encoding="utf-8")) or {}
    definitions = payload.get("sources")
    if not isinstance(definitions, dict):
        raise ValueError("O catálogo precisa conter a seção sources.")

    sources = []
    for key, values in definitions.items():
        if not isinstance(values, dict):
            raise ValueError(f"Definição inválida para a fonte {key}.")
        required = (
            "name",
            "access_method",
            "base_url",
            "documentation_url",
            "terms_url",
            "robots_url",
        )
        missing = [field for field in required if not values.get(field)]
        if missing:
            raise ValueError(f"Fonte {key} sem campos obrigatórios: {', '.join(missing)}.")

        robots_target_url = str(values.get("robots_target_url") or "").strip()

        sources.append(
            {
                "key": key,
                "name": values["name"],
                "access_method": values["access_method"],
                "base_url": values["base_url"],
                "documentation_url": values["documentation_url"],
                "terms_url": values["terms_url"],
                "robots_url": values["robots_url"],
                "robots_target_url": robots_target_url,
                "status_robots_target_url": values.get("status_robots_target_url", ""),
                "risk_level": values.get("risk_level", "medium"),
                "compliance_status": values.get("compliance_status", "pending_review"),
                "compliance_notes": "\n".join(values.get("notes") or []),
                "attribution_text": values.get("attribution_text"),
            }
        )
    return sources


def seed_candidate_sources(session: Session, path: Path | None = None) -> int:
    """Insert missing source candidates, always disabled; preserve existing user review."""
    created_count = 0
    existing_sources = {
        source.name: source for source in session.scalars(select(JobSource)).all()
    }

    catalog = load_source_catalog(path)
    active_names = {item["name"] for item in catalog}
    for name, existing in existing_sources.items():
        if name in RETIRED_SOURCE_NAMES and name not in active_names:
            existing.enabled = False
            existing.compliance_status = "retired"
            existing.last_compliance_check_at = None
            existing.compliance_notes = (
                f"{existing.compliance_notes}\nFonte retirada do catálogo; "
                "registros históricos preservados.".strip()
            )

    for item in catalog:
        existing = existing_sources.get(item["name"])
        if existing is not None:
            if existing.compliance_status == "retired":
                existing.enabled = False
                existing.compliance_status = item["compliance_status"]
                existing.robots_check_status = "not_checked"
                existing.robots_checked_at = None
                existing.robots_checked_path = None
                existing.last_compliance_check_at = None
                existing.terms_reviewed_at = None
            configured_target = item["robots_target_url"]
            if existing.robots_target_url != configured_target:
                # A changed endpoint invalidates every prior review for that path.
                existing.enabled = False
                existing.compliance_status = item["compliance_status"]
                existing.robots_target_url = configured_target
                existing.robots_check_status = "not_checked"
                existing.robots_checked_at = None
                existing.robots_checked_path = None
                existing.robots_check_details = (
                    "O endpoint configurado mudou; uma nova revisão de robots.txt "
                    "e dos Termos de Uso é obrigatória."
                )
                existing.last_compliance_check_at = None
                existing.terms_reviewed_at = None
            configured_status_target = item.get("status_robots_target_url", "")
            if existing.status_robots_target_url != configured_status_target:
                existing.status_robots_target_url = configured_status_target
                existing.status_robots_check_status = "not_checked"
                existing.status_robots_checked_at = None
                existing.status_robots_checked_path = None
                existing.status_robots_check_details = ""
            continue
        item.pop("key")
        session.add(
            JobSource(
                **item,
                enabled=False,
                last_compliance_check_at=None,
            )
        )
        created_count += 1

    session.flush()
    return created_count
