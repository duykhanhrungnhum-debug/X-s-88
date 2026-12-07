from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from scraper.daily_live import REGIONS, run_day, run_once

VN = ZoneInfo("Asia/Ho_Chi_Minh")


class FakeClock:
    def __init__(self, value):
        self.value = value
        self.sleeps = []

    def now(self):
        return self.value

    def sleep(self, seconds):
        self.sleeps.append(seconds)
        self.value += timedelta(seconds=seconds)


def test_run_day_cycles_all_regions_in_order_until_session_end():
    clock = FakeClock(datetime(2026, 12, 4, 16, 0, tzinfo=VN))
    calls = []
    target = date(2026, 12, 4)

    def collect(region, draw_date):
        calls.append((region, draw_date, clock.now()))
        return [f"{region}-draw"]

    summary = run_day(
        poll_seconds=30,
        target_date=target,
        start_time=time(16, 0),
        end_time=time(16, 1),
        now_fn=clock.now,
        sleep_fn=clock.sleep,
        collect_fn=collect,
        log_fn=lambda _: None,
    )

    assert [item[0] for item in calls] == list(REGIONS) * 3
    assert all(item[1] == target for item in calls)
    assert [item.attempts for item in summary.regions] == [3, 3, 3]
    assert [item.published_draws for item in summary.regions] == [1, 1, 1]
    assert clock.value == datetime(2026, 12, 4, 16, 1, tzinfo=VN)


def test_run_day_keeps_monitoring_other_regions_after_one_fetch_fails():
    clock = FakeClock(datetime(2026, 12, 4, 16, 0, tzinfo=VN))
    calls = []

    def collect(region, draw_date):
        calls.append(region)
        if region == "mien-nam":
            raise RuntimeError("temporary source error")
        return [f"{region}-draw"]

    summary = run_day(
        poll_seconds=60,
        target_date=date(2026, 12, 4),
        start_time=time(16, 0),
        end_time=time(16, 0, 1),
        now_fn=clock.now,
        sleep_fn=clock.sleep,
        collect_fn=collect,
        log_fn=lambda _: None,
    )

    assert calls == list(REGIONS) * 2
    by_region = {item.region: item for item in summary.regions}
    assert by_region["mien-nam"].errors == 2
    assert by_region["mien-trung"].published_draws == 1
    assert by_region["mien-bac"].published_draws == 1


def test_run_day_waits_until_1600_before_first_fetch():
    clock = FakeClock(datetime(2026, 12, 4, 15, 59, tzinfo=VN))
    calls = []

    def collect(region, draw_date):
        calls.append((region, clock.now()))
        return []

    run_day(
        poll_seconds=60,
        target_date=date(2026, 12, 4),
        start_time=time(16, 0),
        end_time=time(16, 0, 1),
        now_fn=clock.now,
        sleep_fn=clock.sleep,
        collect_fn=collect,
        log_fn=lambda _: None,
    )

    assert clock.sleeps[0] == 60
    assert calls[0][1] == datetime(2026, 12, 4, 16, 0, tzinfo=VN)


def test_run_day_skips_expired_session_without_fetching():
    clock = FakeClock(datetime(2026, 12, 4, 21, 1, tzinfo=VN))
    calls = []

    summary = run_day(
        now_fn=clock.now,
        sleep_fn=clock.sleep,
        collect_fn=lambda region, day: calls.append(region) or [],
        log_fn=lambda _: None,
    )

    assert calls == []
    assert [item.attempts for item in summary.regions] == [0, 0, 0]


def test_run_day_rejects_invalid_poll_interval():
    try:
        run_day(poll_seconds=0, collect_fn=lambda region, day: [])
    except ValueError as exc:
        assert "at least 1" in str(exc)
    else:
        raise AssertionError("poll_seconds=0 must be rejected")


def test_run_once_checks_each_region_exactly_once_in_order_without_sleeping():
    clock = FakeClock(datetime(2026, 12, 7, 16, 22, tzinfo=VN))
    calls = []
    target = date(2026, 12, 7)

    def collect(region, draw_date):
        calls.append((region, draw_date))
        return [f"{region}-draw"]

    summary = run_once(
        target_date=target,
        now_fn=clock.now,
        collect_fn=collect,
        log_fn=lambda _: None,
    )

    assert calls == [(region, target) for region in REGIONS]
    assert clock.sleeps == []
    assert [item.attempts for item in summary.regions] == [1, 1, 1]
    assert [item.published_draws for item in summary.regions] == [1, 1, 1]


def test_run_once_does_not_sleep_or_poll_outside_live_window():
    for instant in (
        datetime(2026, 12, 7, 15, 59, tzinfo=VN),
        datetime(2026, 12, 7, 21, 1, tzinfo=VN),
    ):
        clock = FakeClock(instant)
        calls = []
        summary = run_once(
            now_fn=clock.now,
            collect_fn=lambda region, day: calls.append(region) or [],
            log_fn=lambda _: None,
        )
        assert calls == []
        assert clock.sleeps == []
        assert [item.attempts for item in summary.regions] == [0, 0, 0]


def test_run_once_continues_after_one_region_fails():
    clock = FakeClock(datetime(2026, 12, 7, 16, 22, tzinfo=VN))
    calls = []

    def collect(region, draw_date):
        calls.append(region)
        if region == "mien-nam":
            raise RuntimeError("temporary source error")
        return [region]

    summary = run_once(
        now_fn=clock.now,
        collect_fn=collect,
        log_fn=lambda _: None,
    )

    assert calls == list(REGIONS)
    by_region = {item.region: item for item in summary.regions}
    assert by_region["mien-nam"].errors == 1
    assert by_region["mien-trung"].published_draws == 1
    assert by_region["mien-bac"].published_draws == 1
