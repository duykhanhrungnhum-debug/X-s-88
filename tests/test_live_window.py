from datetime import datetime, time
from zoneinfo import ZoneInfo

from scraper.collect_live import SourceDateMismatchError
from scraper.live_window import run_window

VN = ZoneInfo("Asia/Ho_Chi_Minh")


class FakeClock:
    def __init__(self, value):
        self.value = value
        self.sleeps = []

    def now(self):
        return self.value

    def sleep(self, seconds):
        self.sleeps.append(seconds)
        from datetime import timedelta
        self.value += timedelta(seconds=seconds)


def test_window_waits_until_start_and_polls_only_selected_region():
    clock = FakeClock(datetime(2026, 12, 4, 16, 10, tzinfo=VN))
    calls = []

    def collect(region, draw_date):
        calls.append((region, draw_date, clock.now()))
        return ["draw-1"] if len(calls) == 2 else []

    summary = run_window(
        region="mien-nam",
        start=time(16, 11),
        end=time(16, 13),
        poll_seconds=60,
        now_fn=clock.now,
        sleep_fn=clock.sleep,
        collect_fn=collect,
        log_fn=lambda _: None,
    )

    assert [call[0] for call in calls] == ["mien-nam", "mien-nam", "mien-nam"]
    assert [call[2].strftime("%H:%M") for call in calls] == ["16:11", "16:12", "16:13"]
    assert summary.attempts == 3
    assert summary.published_draws == 1
    assert summary.not_ready == 2


def test_expired_window_skips_without_crawling():
    clock = FakeClock(datetime(2026, 12, 4, 16, 36, tzinfo=VN))
    calls = []

    summary = run_window(
        region="mien-nam",
        start=time(16, 15),
        end=time(16, 35),
        now_fn=clock.now,
        sleep_fn=clock.sleep,
        collect_fn=lambda region, day: calls.append(region) or ["should-not-run"],
        log_fn=lambda _: None,
    )

    assert calls == []
    assert summary.attempts == 0
    assert clock.sleeps == []


def test_source_date_mismatch_is_not_treated_as_technical_failure():
    clock = FakeClock(datetime(2026, 12, 4, 17, 15, tzinfo=VN))
    calls = []

    def collect(region, draw_date):
        calls.append(region)
        raise SourceDateMismatchError("source has not published this region yet")

    summary = run_window(
        region="mien-trung",
        start=time(17, 15),
        end=time(17, 16),
        poll_seconds=60,
        now_fn=clock.now,
        sleep_fn=clock.sleep,
        collect_fn=collect,
        log_fn=lambda _: None,
    )

    assert calls == ["mien-trung", "mien-trung"]
    assert summary.not_ready == 2
    assert summary.errors == 0
