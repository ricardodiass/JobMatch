from datetime import UTC, datetime, timedelta, timezone

from jobmatch.web.formatters import format_local_datetime


def test_local_datetime_converts_utc_and_naive_timestamps():
    assert format_local_datetime(datetime(2026, 12, 22, 20, 20, tzinfo=UTC)) == (
        "22/12/2026 às 17:20"
    )
    assert format_local_datetime(datetime(2026, 12, 22, 20, 20)) == "22/12/2026 às 17:20"


def test_local_datetime_handles_offsets_and_date_boundary():
    value = datetime(2026, 12, 23, 1, 0, tzinfo=timezone(timedelta(hours=2)))
    assert format_local_datetime(value) == "22/12/2026 às 20:00"
    assert format_local_datetime(None) == ""
