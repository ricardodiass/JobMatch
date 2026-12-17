"""Aggregate one manual search request across several approved vacancy sources."""

from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy.orm import Session

from jobmatch.models import SearchBatch, SearchRun
from jobmatch.services.job_search import SOURCE_FETCHERS, run_manual_search


def run_multi_source_search(
    session: Session,
    *,
    profile_path: Path,
    source_names: list[str],
    filters: dict[str, str],
    max_pages: int = 3,
    now: datetime | None = None,
    search_runner: Callable[..., SearchRun] = run_manual_search,
) -> SearchBatch:
    """Search a bounded source list and preserve partial success per source.

    Each source run keeps its own audit record. The batch stores aggregate counts,
    successful run IDs and bounded failure messages so a source outage does not
    discard opportunities imported successfully by the other sources.
    """
    normalized_names = list(
        dict.fromkeys(name.strip() for name in source_names if name.strip())
    )
    if not normalized_names:
        raise ValueError("Selecione ao menos uma fonte para a busca.")
    unknown = set(normalized_names) - set(SOURCE_FETCHERS)
    if unknown:
        raise ValueError(f"Fontes sem adaptador: {', '.join(sorted(unknown))}.")
    if len(normalized_names) > len(SOURCE_FETCHERS):
        raise ValueError("A busca em lote excede a quantidade de fontes disponíveis.")
    if not 1 <= max_pages <= 3:
        raise ValueError("O limite de páginas por fonte deve ficar entre 1 e 3.")

    current_time = now or datetime.now(UTC)
    if current_time.tzinfo is None:
        current_time = current_time.replace(tzinfo=UTC)

    batch = SearchBatch(
        triggered_by="manual",
        status="running",
        query_parameters={"source_name": "__all__", **filters},
        source_names=normalized_names,
        successful_source_names=[],
        failures=[],
        search_run_ids=[],
        started_at=current_time,
    )
    session.add(batch)
    session.commit()
    batch_id = batch.id

    for source_name in normalized_names:
        try:
            run = search_runner(
                session,
                profile_path=profile_path,
                filters={
                    **filters,
                    **({"order": "match"} if source_name == "Jobicy" else {}),
                },
                source_name=source_name,
                max_pages=max_pages,
                now=current_time,
                triggered_by="manual",
            )
            stored_batch = session.get(SearchBatch, batch_id)
            if stored_batch is None:
                raise RuntimeError("O lote de busca desapareceu durante a execução.")
            stored_batch.search_run_ids = [*stored_batch.search_run_ids, run.id]
            stored_batch.successful_source_names = [
                *stored_batch.successful_source_names,
                source_name,
            ]
            stored_batch.records_received += run.records_received
            stored_batch.postings_created += run.postings_created
            stored_batch.postings_updated += run.postings_updated
            stored_batch.duplicates_detected += run.duplicates_detected
            session.commit()
        except Exception as exc:
            session.rollback()
            stored_batch = session.get(SearchBatch, batch_id)
            if stored_batch is None:
                raise RuntimeError("O lote de busca desapareceu após uma falha.") from exc
            stored_batch.failures = [
                *stored_batch.failures,
                {
                    "source": source_name,
                    "message": str(exc)[:500] or exc.__class__.__name__,
                },
            ]
            session.commit()

    stored_batch = session.get(SearchBatch, batch_id)
    if stored_batch is None:
        raise RuntimeError("O lote de busca não foi encontrado ao concluir.")
    successes = len(stored_batch.successful_source_names)
    failures = len(stored_batch.failures)
    if failures == 0:
        stored_batch.status = "completed"
    elif successes:
        stored_batch.status = "partial"
    else:
        stored_batch.status = "failed"
    stored_batch.finished_at = datetime.now(UTC)
    session.commit()
    session.refresh(stored_batch)
    return stored_batch
