from datetime import datetime, timezone
from types import SimpleNamespace

import pytest

from app.business_time import (
    MAX_DAYS,
    ScheduleError,
    add_business_minutes,
    business_minutes_between,
    ensure_schedule,
    get_timezone,
)


def clock(value):
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def calendar(schedule=None, zone="UTC"):
    return SimpleNamespace(schedule_json=ensure_schedule(schedule), timezone=zone)


@pytest.mark.parametrize(
    "schedule",
    [
        {},
        {"0": []},
        {"7": [["09:00", "17:00"]]},
        {"0": [["9:00", "17:00"]]},
        {"0": [["17:00", "09:00"]]},
        {"0": [["09:00", "09:00"]]},
        {"0": [["09:00", "12:00"], ["11:00", "17:00"]]},
        {"0": [["09:00"]]},
        {"0": "09:00-17:00"},
        {"0": [["09:00", "24:00"]]},
    ],
)
def test_invalid_or_nonworking_schedule_rejects_before_arithmetic(schedule):
    with pytest.raises(ScheduleError):
        ensure_schedule(schedule)


def test_calendar_normalizes_order_without_mutating_the_input():
    source = {"0": [["13:00", "17:00"], ["09:00", "12:00"]]}
    result = ensure_schedule(source)
    assert result == {"0": [["09:00", "12:00"], ["13:00", "17:00"]]}
    assert source["0"][0] == ["13:00", "17:00"]


def test_weekend_and_seconds_carry_without_losing_partial_minutes():
    result = add_business_minutes(clock("2026-09-11T16:59:30Z"), 1, calendar())
    assert result == clock("2026-09-14T09:00:30Z")
    assert (
        business_minutes_between(clock("2026-09-11T16:59:30Z"), result, calendar()) == 1
    )


def test_lunch_break_is_not_counted():
    hours = calendar({"0": [["09:00", "12:00"], ["13:00", "17:00"]]})
    assert add_business_minutes(clock("2026-09-14T11:30:00Z"), 60, hours) == clock(
        "2026-09-14T13:30:00Z"
    )
    assert (
        business_minutes_between(
            clock("2026-09-14T11:30:00Z"), clock("2026-09-14T13:30:00Z"), hours
        )
        == 60
    )


@pytest.mark.parametrize("value", [-1, 1.5, True, 525601, "60"])
def test_duration_contract_is_bounded_whole_minutes(value):
    with pytest.raises(ScheduleError):
        add_business_minutes(clock("2026-09-09T09:00:00Z"), value, calendar())


def test_unknown_timezone_is_not_silently_changed_to_utc():
    with pytest.raises(ScheduleError):
        get_timezone("Missing/Not_A_Zone")


def test_zero_and_naive_sqlite_time_have_explicit_utc_behavior():
    start = datetime(2026, 9, 9, 9)
    assert add_business_minutes(start, 0, calendar()) == start.replace(
        tzinfo=timezone.utc
    )
    assert business_minutes_between(start, None, calendar()) is None
    assert business_minutes_between(start, start, calendar()) == 0


def test_sparse_calendar_rejects_a_duration_beyond_the_finite_horizon():
    hours = calendar({"0": [["09:00", "09:01"]]})
    with pytest.raises(ScheduleError, match="horizon"):
        add_business_minutes(clock("2026-09-09T09:00:00Z"), 10000, hours)


def test_report_interval_is_bounded():
    with pytest.raises(ScheduleError, match="horizon"):
        business_minutes_between(
            clock("2000-01-01T00:00:00Z"), clock("2026-01-01T00:00:00Z"), calendar()
        )


@pytest.mark.parametrize(
    "start,end,minutes",
    [
        ("2026-03-08T08:00:00Z", "2026-03-08T11:00:00Z", 180),
        ("2026-11-01T07:00:00Z", "2026-11-01T12:00:00Z", 300),
    ],
)
def test_daylight_saving_windows_use_elapsed_time(start, end, minutes):
    hours = calendar({"6": [["00:00", "04:00"]]}, "America/Los_Angeles")
    assert business_minutes_between(clock(start), clock(end), hours) == minutes
    assert add_business_minutes(clock(start), minutes, hours) == clock(end)


def test_nonexistent_clock_boundary_requires_calendar_review():
    hours = calendar({"6": [["02:30", "04:00"]]}, "America/Los_Angeles")
    with pytest.raises(ScheduleError, match="missing daylight-saving"):
        add_business_minutes(clock("2026-03-08T08:00:00Z"), 30, hours)


def test_ambiguous_boundary_uses_earlier_occurrence():
    hours = calendar({"6": [["01:00", "02:00"]]}, "America/Los_Angeles")
    assert (
        business_minutes_between(
            clock("2026-11-01T08:00:00Z"), clock("2026-11-01T10:00:00Z"), hours
        )
        == 120
    )
