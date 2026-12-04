from datetime import date, time

from scraper.daily_live import REGION_WINDOWS, run_day
from scraper.live_window import WindowSummary


def test_run_day_polls_regions_in_draw_order_with_short_interval():
    calls = []
    target = date(2026, 12, 4)

    def runner(**kwargs):
        calls.append(kwargs)
        return WindowSummary(
            region=kwargs["region"],
            draw_date=target,
            attempts=3,
            published_draws=1,
            not_ready=2,
            errors=0,
        )

    summaries = run_day(
        poll_seconds=10,
        target_date=target,
        window_runner=runner,
        log_fn=lambda _: None,
    )

    assert [call["region"] for call in calls] == [
        "mien-nam",
        "mien-trung",
        "mien-bac",
    ]
    assert [(call["start"], call["end"]) for call in calls] == list(
        (region, start, end)[1:] for region, start, end in REGION_WINDOWS
    )
    assert all(call["poll_seconds"] == 10 for call in calls)
    assert all(call["target_date"] == target for call in calls)
    assert len(summaries) == 3
    assert sum(item.attempts for item in summaries) == 9


def test_run_day_continues_to_later_regions_after_one_region_fails():
    calls = []

    def runner(**kwargs):
        calls.append(kwargs["region"])
        if kwargs["region"] == "mien-nam":
            raise RuntimeError("temporary source failure")
        return WindowSummary(
            region=kwargs["region"],
            draw_date=date(2026, 12, 4),
            attempts=1,
            published_draws=0,
            not_ready=1,
            errors=0,
        )

    summaries = run_day(
        poll_seconds=10,
        target_date=date(2026, 12, 4),
        window_runner=runner,
        log_fn=lambda _: None,
    )

    assert calls == ["mien-nam", "mien-trung", "mien-bac"]
    assert [item.region for item in summaries] == ["mien-trung", "mien-bac"]


def test_run_day_rejects_invalid_poll_interval():
    try:
        run_day(poll_seconds=0, window_runner=lambda **_: None)
    except ValueError as exc:
        assert "at least 1" in str(exc)
    else:
        raise AssertionError("poll_seconds=0 must be rejected")
