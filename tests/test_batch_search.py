from datetime import UTC, datetime
from pathlib import Path

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from jobmatch.database import Base
from jobmatch.models import SearchBatch, SearchRun
from jobmatch.services.batch_search import run_multi_source_search

NOW = datetime(2026, 12, 17, 12, 0, tzinfo=UTC)


@pytest.fixture
def db_engine():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    yield engine
    engine.dispose()


def _fake_runner(session, *, source_name, now, triggered_by, **kwargs):
    if source_name == "Remote OK":
        raise RuntimeError("Remote OK indisponível")
    run = SearchRun(
        source_id=None,
        triggered_by=triggered_by,
        status="completed",
        query_parameters={"tag": "python", "source_name": source_name},
        records_received=4,
        postings_created=2,
        postings_updated=1,
        duplicates_detected=1,
        started_at=now,
        finished_at=now,
    )
    session.add(run)
    session.commit()
    return run


def test_multi_source_search_keeps_success_when_one_source_fails(db_engine) -> None:
    with Session(db_engine) as session:
        batch = run_multi_source_search(
            session,
            profile_path=Path("profile.yaml"),
            source_names=["Jobicy", "Remote OK", "We Work Remotely"],
            filters={"tag": "python"},
            now=NOW,
            search_runner=_fake_runner,
        )

        assert batch.status == "partial"
        assert batch.source_names == ["Jobicy", "Remote OK", "We Work Remotely"]
        assert batch.successful_source_names == ["Jobicy", "We Work Remotely"]
        assert len(batch.search_run_ids) == 2
        assert batch.failures == [
            {"source": "Remote OK", "message": "Remote OK indisponível"}
        ]
        assert batch.records_received == 8
        assert batch.postings_created == 4
        runs = session.scalars(select(SearchRun)).all()
        assert len(runs) == 2


def test_multi_source_search_marks_complete_when_all_sources_succeed(db_engine) -> None:
    with Session(db_engine) as session:
        batch = run_multi_source_search(
            session,
            profile_path=Path("profile.yaml"),
            source_names=["Jobicy", "We Work Remotely"],
            filters={"tag": "devops"},
            now=NOW,
            search_runner=_fake_runner,
        )

        assert batch.status == "completed"
        assert batch.failures == []
        assert len(batch.search_run_ids) == 2


@pytest.mark.parametrize(
    "names",
    [[], ["Unknown Source"]],
)
def test_multi_source_search_rejects_empty_or_invalid_source_lists(db_engine, names) -> None:
    with Session(db_engine) as session:
        with pytest.raises(ValueError):
            run_multi_source_search(
                session,
                profile_path=Path("profile.yaml"),
                source_names=names,
                filters={"tag": "python"},
                now=NOW,
                search_runner=_fake_runner,
            )


def test_multi_source_search_deduplicates_repeated_source_names(db_engine) -> None:
    with Session(db_engine) as session:
        batch = run_multi_source_search(
            session,
            profile_path=Path("profile.yaml"),
            source_names=["Jobicy", "Jobicy"],
            filters={"tag": "python"},
            now=NOW,
            search_runner=_fake_runner,
        )

        assert batch.status == "completed"
        assert batch.source_names == ["Jobicy"]
        assert batch.successful_source_names == ["Jobicy"]
        assert len(batch.search_run_ids) == 1


def test_multi_source_search_marks_failed_when_every_source_fails(db_engine) -> None:
    def failing_runner(session, *, source_name, **kwargs):
        raise RuntimeError(f"{source_name} indisponível")

    with Session(db_engine) as session:
        batch = run_multi_source_search(
            session,
            profile_path=Path("profile.yaml"),
            source_names=["Jobicy", "Remote OK"],
            filters={"tag": "python"},
            now=NOW,
            search_runner=failing_runner,
        )

        assert batch.status == "failed"
        assert batch.successful_source_names == []
        assert len(batch.failures) == 2
        assert batch.search_run_ids == []
