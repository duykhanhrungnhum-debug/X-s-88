"""Poll all three Xoso88 regions in the required order.

Scheduled invocations use one-pass mode so each cron tick can catch newly
published prizes without holding a runner open between checks.
"""
from __future__ import annotations

import argparse
import time
from dataclasses import dataclass
from datetime import date, datetime, time as clock_time
from typing import Callable
from zoneinfo import ZoneInfo

from .collect_live import SourceDateMismatchError, SourceNoResultsYetError, collect

VIETNAM_TZ = ZoneInfo("Asia/Ho_Chi_Minh")
LIVE_START = clock_time(16, 0)
LIVE_END = clock_time(21, 0)
REGIONS = ("mien-nam", "mien-trung", "mien-bac")


@dataclass(frozen=True)
class RegionSummary:
    region: str
    attempts: int
    published_draws: int
    not_ready: int
    errors: int


@dataclass(frozen=True)
class DailySummary:
    draw_date: date
    started_at: datetime
    ended_at: datetime
    regions: tuple[RegionSummary, ...]


def _local_now(now_fn: Callable[[], datetime]) -> datetime:
    current = now_fn()
    if current.tzinfo is None:
        raise ValueError("now_fn must return a timezone-aware datetime")
    return current.astimezone(VIETNAM_TZ)


def _poll_regions(
    *,
    draw_date: date,
    now: Callable[[], datetime],
    collect_fn: Callable[[str, date], list[str]],
    log_fn: Callable[[str], None],
) -> tuple[RegionSummary, ...]:
    counters = {
        region: {"attempts": 0, "published": set(), "not_ready": 0, "errors": 0}
        for region in REGIONS
    }

    for region in REGIONS:
        state = counters[region]
        state["attempts"] += 1
        try:
            ids = collect_fn(region, draw_date)
            if ids:
                state["published"].update(str(item) for item in ids)
                log_fn(
                    f"RESULT_PUBLISHED region={region} date={draw_date.isoformat()} "
                    f"draws_in_poll={len(ids)} total_unique_draws={len(state['published'])}"
                )
            else:
                state["not_ready"] += 1
                log_fn(
                    f"RESULT_NOT_READY region={region} date={draw_date.isoformat()} "
                    "source_has_no_new_published_result"
                )
        except (SourceDateMismatchError, SourceNoResultsYetError) as exc:
            state["not_ready"] += 1
            log_fn(
                f"RESULT_NOT_READY region={region} date={draw_date.isoformat()} "
                f"source_date_mismatch={exc}"
            )
        except Exception as exc:
            state["errors"] += 1
            log_fn(
                f"POLL_ERROR region={region} date={draw_date.isoformat()} "
                f"attempt={state['attempts']} error={type(exc).__name__}: {exc}"
            )

    summaries = tuple(
        RegionSummary(
            region=region,
            attempts=counters[region]["attempts"],
            published_draws=len(counters[region]["published"]),
            not_ready=counters[region]["not_ready"],
            errors=counters[region]["errors"],
        )
        for region in REGIONS
    )
    for item in summaries:
        log_fn(
            f"REGION_SUMMARY region={item.region} attempts={item.attempts} "
            f"published_draws={item.published_draws} "
            f"not_ready={item.not_ready} errors={item.errors}"
        )
    return summaries


def run_once(
    *,
    target_date: date | None = None,
    start_time: clock_time = LIVE_START,
    end_time: clock_time = LIVE_END,
    now_fn: Callable[[], datetime] | None = None,
    collect_fn: Callable[[str, date], list[str]] | None = None,
    log_fn: Callable[[str], None] = print,
) -> DailySummary:
    """Run exactly one South → Central → North pass; never sleep or loop.

    This is the scheduled-workflow entry point. The scheduler invokes a fresh
    short job every five minutes, avoiding a long-lived runner that can time out
    or block later scheduled checks.
    """
    if start_time >= end_time:
        raise ValueError("session start must be earlier than session end")

    now_fn = now_fn or (lambda: datetime.now(VIETNAM_TZ))
    collect_fn = collect_fn or collect

    current = _local_now(now_fn)
    draw_date = target_date or current.date()
    start_at = datetime.combine(current.date(), start_time, tzinfo=VIETNAM_TZ)
    end_at = datetime.combine(current.date(), end_time, tzinfo=VIETNAM_TZ)

    if current < start_at or current > end_at:
        log_fn(
            f"DAILY_POLL_SKIPPED date={draw_date.isoformat()} "
            f"reason=outside_live_window local_now={current.isoformat()} "
            f"start={start_at.isoformat()} end={end_at.isoformat()}"
        )
        empty = tuple(RegionSummary(region, 0, 0, 0, 0) for region in REGIONS)
        return DailySummary(draw_date, current, current, empty)

    log_fn(
        f"DAILY_POLL_START date={draw_date.isoformat()} "
        f"local_now={current.isoformat()} order={','.join(REGIONS)}"
    )
    summaries = _poll_regions(
        draw_date=draw_date,
        now=lambda: _local_now(now_fn),
        collect_fn=collect_fn,
        log_fn=log_fn,
    )
    ended = _local_now(now_fn)
    log_fn(
        f"DAILY_POLL_SUMMARY date={draw_date.isoformat()} "
        f"started={current.isoformat()} ended={ended.isoformat()} "
        f"attempts={sum(x.attempts for x in summaries)} "
        f"published_draws={sum(x.published_draws for x in summaries)} "
        f"errors={sum(x.errors for x in summaries)}"
    )
    return DailySummary(draw_date, current, ended, summaries)


def run_day(
    *,
    poll_seconds: int = 30,
    target_date: date | None = None,
    start_time: clock_time = LIVE_START,
    end_time: clock_time = LIVE_END,
    now_fn: Callable[[], datetime] | None = None,
    sleep_fn: Callable[[float], None] | None = None,
    collect_fn: Callable[[str, date], list[str]] | None = None,
    log_fn: Callable[[str], None] = print,
) -> DailySummary:
    """Legacy continuous runner, retained for explicit/manual use only."""
    if poll_seconds < 1:
        raise ValueError("poll_seconds must be at least 1")
    if start_time >= end_time:
        raise ValueError("session start must be earlier than session end")

    now_fn = now_fn or (lambda: datetime.now(VIETNAM_TZ))
    sleep_fn = sleep_fn or time.sleep
    collect_fn = collect_fn or collect

    current = _local_now(now_fn)
    draw_date = target_date or current.date()
    start_at = datetime.combine(current.date(), start_time, tzinfo=VIETNAM_TZ)
    end_at = datetime.combine(current.date(), end_time, tzinfo=VIETNAM_TZ)

    if current > end_at:
        log_fn(
            f"DAILY_SESSION_SKIPPED date={draw_date.isoformat()} "
            f"reason=session_already_finished local_now={current.isoformat()}"
        )
        return DailySummary(
            draw_date, current, current,
            tuple(RegionSummary(region, 0, 0, 0, 0) for region in REGIONS),
        )

    if current < start_at:
        wait_seconds = (start_at - current).total_seconds()
        log_fn(
            f"DAILY_SESSION_WAIT until={start_at.isoformat()} "
            f"seconds={int(wait_seconds)}; no source requests during wait"
        )
        sleep_fn(wait_seconds)

    started_at = _local_now(now_fn)
    log_fn(
        f"DAILY_SESSION_START date={draw_date.isoformat()} "
        f"start={start_at.isoformat()} end={end_at.isoformat()} "
        f"poll_seconds={poll_seconds}"
    )

    counters = {
        region: {"attempts": 0, "published": set(), "not_ready": 0, "errors": 0}
        for region in REGIONS
    }

    while True:
        cycle_started = _local_now(now_fn)
        if cycle_started > end_at:
            break

        for region in REGIONS:
            if _local_now(now_fn) > end_at:
                break
            state = counters[region]
            state["attempts"] += 1
            try:
                ids = collect_fn(region, draw_date)
                if ids:
                    state["published"].update(str(item) for item in ids)
                    log_fn(
                        f"RESULT_PUBLISHED region={region} "
                        f"date={draw_date.isoformat()} draws_in_poll={len(ids)} "
                        f"total_unique_draws={len(state['published'])}"
                    )
                else:
                    state["not_ready"] += 1
                    log_fn(
                        f"RESULT_NOT_READY region={region} date={draw_date.isoformat()} "
                        "source_has_no_new_published_result"
                    )
            except (SourceDateMismatchError, SourceNoResultsYetError) as exc:
                state["not_ready"] += 1
                log_fn(
                    f"RESULT_NOT_READY region={region} date={draw_date.isoformat()} "
                    f"source_date_mismatch={exc}"
                )
            except Exception as exc:
                state["errors"] += 1
                log_fn(
                    f"POLL_ERROR region={region} date={draw_date.isoformat()} "
                    f"attempt={state['attempts']} error={type(exc).__name__}: {exc}"
                )

        after_cycle = _local_now(now_fn)
        remaining = (end_at - after_cycle).total_seconds()
        if remaining <= 0:
            break
        elapsed = max(0.0, (after_cycle - cycle_started).total_seconds())
        delay = max(0.0, poll_seconds - elapsed)
        if delay > 0:
            sleep_fn(min(delay, remaining))

    ended_at = _local_now(now_fn)
    summaries = tuple(
        RegionSummary(
            region=region,
            attempts=counters[region]["attempts"],
            published_draws=len(counters[region]["published"]),
            not_ready=counters[region]["not_ready"],
            errors=counters[region]["errors"],
        )
        for region in REGIONS
    )
    for item in summaries:
        log_fn(
            f"REGION_SUMMARY region={item.region} attempts={item.attempts} "
            f"published_draws={item.published_draws} "
            f"not_ready={item.not_ready} errors={item.errors}"
        )
    log_fn(
        f"DAILY_SESSION_SUMMARY date={draw_date.isoformat()} "
        f"started={started_at.isoformat()} ended={ended_at.isoformat()} "
        f"attempts={sum(x.attempts for x in summaries)} "
        f"published_draws={sum(x.published_draws for x in summaries)} "
        f"errors={sum(x.errors for x in summaries)}"
    )
    return DailySummary(draw_date, started_at, ended_at, summaries)


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Poll Xoso88 results in South, Central, North order."
    )
    parser.add_argument(
        "--once",
        action="store_true",
        help="Run one short ordered pass; intended for five-minute scheduled jobs.",
    )
    parser.add_argument(
        "--poll-seconds",
        type=int,
        default=30,
        help="Seconds between complete polling passes in continuous mode.",
    )
    parser.add_argument(
        "--date",
        help="Draw date YYYY-MM-DD; defaults to today's Vietnam date.",
    )
    args = parser.parse_args()
    if args.poll_seconds < 1:
        parser.error("--poll-seconds must be at least 1")

    target_date = date.fromisoformat(args.date) if args.date else None
    if args.once:
        summary = run_once(target_date=target_date)
        mode = "ONE_PASS"
    else:
        summary = run_day(poll_seconds=args.poll_seconds, target_date=target_date)
        mode = "CONTINUOUS"
    print(
        f"FINAL_STATUS={mode}_FINISHED date={summary.draw_date.isoformat()} "
        f"regions={len(summary.regions)}"
    )


if __name__ == "__main__":
    main()
