"""Poll one lottery region only during that region's official draw window."""
from __future__ import annotations

import argparse
import time
from dataclasses import dataclass
from datetime import date, datetime, time as clock_time, timedelta
from typing import Callable
from zoneinfo import ZoneInfo

from .collect_live import SourceDateMismatchError, collect

VIETNAM_TZ = ZoneInfo("Asia/Ho_Chi_Minh")


@dataclass(frozen=True)
class WindowSummary:
    region: str
    draw_date: date
    attempts: int
    published_draws: int
    not_ready: int
    errors: int


def _parse_clock(value: str) -> clock_time:
    try:
        hour, minute = (int(part) for part in value.split(":", 1))
        return clock_time(hour, minute)
    except (TypeError, ValueError) as exc:
        raise argparse.ArgumentTypeError("time must use HH:MM") from exc


def run_window(
    *,
    region: str,
    start: clock_time,
    end: clock_time,
    target_date: date | None = None,
    poll_seconds: int = 60,
    now_fn: Callable[[], datetime] | None = None,
    sleep_fn: Callable[[float], None] | None = None,
    collect_fn: Callable[[str, date], list[str]] | None = None,
    log_fn: Callable[[str], None] = print,
) -> WindowSummary:
    """Collect one region repeatedly inside [start, end], and nowhere else.

    The job may start early or late. Early starts sleep without fetching. Late
    starts collect only the remainder of the active window; expired windows are
    skipped. A new call is made at the end boundary so the final published
    numbers are not missed.
    """
    if start >= end:
        raise ValueError("window start must be earlier than window end")
    if poll_seconds < 1:
        raise ValueError("poll_seconds must be at least 1")

    now_fn = now_fn or (lambda: datetime.now(VIETNAM_TZ))
    sleep_fn = sleep_fn or time.sleep
    collect_fn = collect_fn or collect

    def local_now() -> datetime:
        current = now_fn()
        if current.tzinfo is None:
            raise ValueError("now_fn must return a timezone-aware datetime")
        return current.astimezone(VIETNAM_TZ)

    current = local_now()
    draw_date = target_date or current.date()
    start_at = datetime.combine(current.date(), start, tzinfo=VIETNAM_TZ)
    end_at = datetime.combine(current.date(), end, tzinfo=VIETNAM_TZ)

    if current > end_at:
        log_fn(
            f"WINDOW_SKIPPED region={region} date={draw_date.isoformat()} "
            f"reason=window_already_finished local_now={current.isoformat()}"
        )
        return WindowSummary(region, draw_date, 0, 0, 0, 0)

    if current < start_at:
        wait_seconds = (start_at - current).total_seconds()
        log_fn(
            f"WINDOW_WAIT region={region} until={start_at.isoformat()} "
            f"seconds={int(wait_seconds)}; no source requests during wait"
        )
        sleep_fn(wait_seconds)

    attempts = 0
    published_ids: set[str] = set()
    not_ready = 0
    errors = 0

    while True:
        poll_started = local_now()
        if poll_started > end_at:
            break

        attempts += 1
        try:
            ids = collect_fn(region, draw_date)
            if ids:
                published_ids.update(str(item) for item in ids)
                log_fn(
                    f"RESULT_PUBLISHED region={region} date={draw_date.isoformat()} "
                    f"draws_in_poll={len(ids)} total_unique_draws={len(published_ids)}"
                )
            else:
                not_ready += 1
                log_fn(
                    f"RESULT_NOT_READY region={region} date={draw_date.isoformat()} "
                    "source_has_no_published_result_yet"
                )
        except SourceDateMismatchError as exc:
            not_ready += 1
            log_fn(
                f"RESULT_NOT_READY region={region} date={draw_date.isoformat()} "
                f"source_date_mismatch={exc}"
            )
        except Exception as exc:  # Keep polling after a transient fetch/API failure.
            errors += 1
            log_fn(
                f"POLL_ERROR region={region} date={draw_date.isoformat()} "
                f"attempt={attempts} error={type(exc).__name__}: {exc}"
            )

        after_poll = local_now()
        remaining = (end_at - after_poll).total_seconds()
        if remaining <= 0:
            break

        elapsed = max(0.0, (after_poll - poll_started).total_seconds())
        delay = max(0.0, poll_seconds - elapsed)
        if delay > 0:
            sleep_fn(min(delay, remaining))

    summary = WindowSummary(
        region=region,
        draw_date=draw_date,
        attempts=attempts,
        published_draws=len(published_ids),
        not_ready=not_ready,
        errors=errors,
    )
    log_fn(
        f"WINDOW_SUMMARY region={region} date={draw_date.isoformat()} "
        f"attempts={attempts} published_draws={len(published_ids)} "
        f"not_ready={not_ready} errors={errors} ended={local_now().isoformat()}"
    )

    if errors and not published_ids:
        raise RuntimeError(
            f"{region} window ended without published data and had {errors} technical errors"
        )
    return summary


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Poll one Xoso88 region only during its draw window."
    )
    parser.add_argument(
        "--region",
        choices=["mien-nam", "mien-trung", "mien-bac"],
        required=True,
    )
    parser.add_argument("--start", type=_parse_clock, required=True, help="HH:MM Vietnam time")
    parser.add_argument("--end", type=_parse_clock, required=True, help="HH:MM Vietnam time")
    parser.add_argument("--poll-seconds", type=int, default=60)
    parser.add_argument("--date", help="Draw date YYYY-MM-DD; defaults to today's Vietnam date")
    args = parser.parse_args()

    target_date = date.fromisoformat(args.date) if args.date else None
    summary = run_window(
        region=args.region,
        start=args.start,
        end=args.end,
        target_date=target_date,
        poll_seconds=args.poll_seconds,
    )
    if summary.attempts == 0:
        log_status = "SKIPPED"
    elif summary.published_draws:
        log_status = "PUBLISHED"
    else:
        log_status = "NO_RESULTS_PUBLISHED"
    print(
        f"FINAL_STATUS={log_status} region={summary.region} "
        f"date={summary.draw_date.isoformat()} attempts={summary.attempts} "
        f"published_draws={summary.published_draws}"
    )


if __name__ == "__main__":
    main()
