"""Run the complete Xoso88 live collection session in draw order."""
from __future__ import annotations

import argparse
from datetime import date, time
from typing import Callable
from zoneinfo import ZoneInfo

from .live_window import WindowSummary, run_window

VIETNAM_TZ = ZoneInfo("Asia/Ho_Chi_Minh")

# Keep each region active long enough to capture results as they appear,
# including the final prizes. The regions are processed in draw order.
REGION_WINDOWS = (
    ("mien-nam", time(16, 15), time(17, 0)),
    ("mien-trung", time(17, 15), time(18, 0)),
    ("mien-bac", time(18, 15), time(19, 0)),
)


def run_day(
    *,
    poll_seconds: int = 10,
    target_date: date | None = None,
    window_runner: Callable[..., WindowSummary] | None = None,
    log_fn: Callable[[str], None] = print,
) -> list[WindowSummary]:
    """Poll South, Central, then North during each live publication window.

    A failure in one region is logged and does not prevent later regions from
    being checked. Each call still performs a finite poll in one region; it
    does not claim second-by-second monitoring outside the active windows.
    """
    if poll_seconds < 1:
        raise ValueError("poll_seconds must be at least 1")

    runner = window_runner or run_window
    summaries: list[WindowSummary] = []
    for region, start, end in REGION_WINDOWS:
        log_fn(
            f"REGION_START region={region} start={start.isoformat()} "
            f"end={end.isoformat()} poll_seconds={poll_seconds}"
        )
        try:
            summary = runner(
                region=region,
                start=start,
                end=end,
                target_date=target_date,
                poll_seconds=poll_seconds,
                log_fn=log_fn,
            )
        except Exception as exc:
            log_fn(
                f"REGION_FAILED region={region} "
                f"error={type(exc).__name__}: {exc}"
            )
            continue
        summaries.append(summary)
        log_fn(
            f"REGION_FINISHED region={region} attempts={summary.attempts} "
            f"published_draws={summary.published_draws} "
            f"not_ready={summary.not_ready} errors={summary.errors}"
        )
    return summaries


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Poll Xoso88 source results in live draw order."
    )
    parser.add_argument(
        "--poll-seconds",
        type=int,
        default=10,
        help="Seconds between source fetches while a region is active.",
    )
    parser.add_argument(
        "--date",
        help="Draw date YYYY-MM-DD; defaults to today's Vietnam date.",
    )
    args = parser.parse_args()
    if args.poll_seconds < 1:
        parser.error("--poll-seconds must be at least 1")

    target_date = (
        date.fromisoformat(args.date)
        if args.date
        else None
    )
    summaries = run_day(
        poll_seconds=args.poll_seconds,
        target_date=target_date,
    )
    attempted = sum(item.attempts for item in summaries)
    published = sum(item.published_draws for item in summaries)
    errors = sum(item.errors for item in summaries)
    print(
        f"DAILY_FINAL attempts={attempted} "
        f"published_draws={published} errors={errors}"
    )


if __name__ == "__main__":
    main()
