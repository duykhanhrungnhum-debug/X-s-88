"""Collect a region from Minh Ngoc, falling back to its live XSMN.mobi page."""
from __future__ import annotations

import json
import re
import unicodedata
from datetime import date, datetime, timezone
from zoneinfo import ZoneInfo

from .models import LotteryResult
from .pipeline import publish_validated_result, validate_result
from .sources.minhngoc_html import (
    build_region_url,
    extract_region_result_date,
    fetch_html,
    parse_html,
)
from .sources.xsmn_mobi import (
    XsmnDateMismatchError,
    build_live_url,
    extract_live_date,
    fetch_live,
    parse_live_page,
)
from .supabase_store import SupabaseStore


SOURCE_TO_DB_REGION = {
    "mien-bac": "north",
    "mien-trung": "central",
    "mien-nam": "south",
}


class SourceDateMismatchError(RuntimeError):
    """The requested day's source page exists but is not published yet."""


class SourceNoResultsYetError(RuntimeError):
    """The requested date is present, but no prize values have been published yet."""


def province_code(name: str) -> str:
    """Create a stable lowercase ASCII slug from the source display name."""
    source = name.strip().replace("Đ", "D").replace("đ", "d")
    normalized = unicodedata.normalize("NFKD", source)
    ascii_name = normalized.encode("ascii", "ignore").decode("ascii").lower()
    return re.sub(r"[^a-z0-9]+", "-", ascii_name).strip("-")


def _publish_provinces(
    store: SupabaseStore,
    provinces: dict[str, dict[str, list[str]]],
    *,
    target_date: date,
    source_url: str,
    fetched_at: datetime,
    db_region: str,
    source_fetch_id: str,
) -> list[str]:
    published: list[str] = []
    for province, prizes in provinces.items():
        result = LotteryResult(
            province=province,
            draw_date=target_date.isoformat(),
            prizes=prizes,
            source_url=source_url,
            fetched_at=fetched_at,
        )
        validated = validate_result(result)
        print(
            "SOURCE_RESULT_SNAPSHOT "
            f"date={target_date.isoformat()} region={db_region} province={province} "
            f"source={source_url} prizes={json.dumps(prizes, ensure_ascii=False, sort_keys=True)}"
        )
        draw_id = publish_validated_result(
            store,
            validated,
            province_code=province_code(province),
            region=db_region,
            source_fetch_id=source_fetch_id,
        )
        print(
            "SUPABASE_WRITE_VERIFIED "
            f"date={target_date.isoformat()} region={db_region} province={province} "
            f"draw_id={draw_id} prizes={len(prizes)}"
        )
        published.append(draw_id)
    return published


def _mark_fetch_failed(store: SupabaseStore, fetch_id: str, reason: str) -> None:
    """Persist parser/date failures instead of leaving a misleading FETCHED row."""
    store.update_fetch_status(
        fetch_id,
        status="failed",
        error_message=reason[:1000],
    )


def _collect_xsmn_fallback(
    store: SupabaseStore,
    *,
    region: str,
    target_date: date,
    db_region: str,
) -> list[str]:
    url = build_live_url(region)
    fetched_at = datetime.now(timezone.utc)
    try:
        response = fetch_live(region)
    except Exception as exc:
        store.record_fetch(
            source_name="xsmn_mobi",
            source_url=url,
            fetched_at=fetched_at,
            http_status=None,
            status="failed",
            error_message=f"{type(exc).__name__}: {exc}",
        )
        raise RuntimeError(
            f"Minh Ngoc did not provide {target_date.isoformat()} results and "
            f"XSMN.mobi fallback failed: {type(exc).__name__}: {exc}"
        ) from exc

    fetch_id = store.record_fetch(
        source_name="xsmn_mobi",
        source_url=url,
        fetched_at=fetched_at,
        http_status=response.status_code,
        status="fetched",
        content_hash=response.content_hash,
    )

    actual_date = extract_live_date(response.content, region)
    if actual_date != target_date:
        reason = (
            f"XSMN.mobi returned {region} results for "
            f"{actual_date.isoformat() if actual_date else 'an unknown date'}, "
            f"but collector requested {target_date.isoformat()}"
        )
        _mark_fetch_failed(store, fetch_id, reason)
        raise SourceDateMismatchError(reason)

    provinces = parse_live_page(response.content, region)
    if not provinces:
        reason = (
            f"XSMN.mobi page for {region} on {target_date.isoformat()} "
            "has the correct draw date but no published prize values yet"
        )
        # An empty live table is a normal state before the first draw is
        # announced. Keep the HTTP fetch as successful and do not flag it as
        # a parser/collector failure.
        raise SourceNoResultsYetError(reason)

    return _publish_provinces(
        store,
        provinces,
        target_date=target_date,
        source_url=url,
        fetched_at=fetched_at,
        db_region=db_region,
        source_fetch_id=fetch_id,
    )


def collect(region: str, target_date: date) -> list[str]:
    if region not in SOURCE_TO_DB_REGION:
        raise ValueError(f"Unsupported collector region: {region}")

    db_region = SOURCE_TO_DB_REGION[region]
    url = build_region_url(region, target_date)
    fetched_at = datetime.now(timezone.utc)
    store = SupabaseStore.from_env()

    try:
        response = fetch_html(url)
    except Exception as exc:
        store.record_fetch(
            source_name="minhngoc",
            source_url=url,
            fetched_at=fetched_at,
            http_status=None,
            status="failed",
            error_message=f"{type(exc).__name__}: {exc}",
        )
        return _collect_xsmn_fallback(
            store,
            region=region,
            target_date=target_date,
            db_region=db_region,
        )

    fetch_id = store.record_fetch(
        source_name="minhngoc",
        source_url=url,
        fetched_at=fetched_at,
        http_status=response.status_code,
        status="fetched",
        content_hash=response.content_hash,
    )

    actual_date = extract_region_result_date(response.content, region)
    if actual_date != target_date:
        reason = (
            f"Minh Ngoc returned {region} results for "
            f"{actual_date.isoformat() if actual_date else 'an unknown date'}, "
            f"but collector requested {target_date.isoformat()}; trying XSMN.mobi"
        )
        _mark_fetch_failed(store, fetch_id, reason)
        return _collect_xsmn_fallback(
            store,
            region=region,
            target_date=target_date,
            db_region=db_region,
        )

    rows = parse_html(response.content, region, target_date)
    if not rows:
        reason = (
            f"Minh Ngoc page for {region} on {target_date.isoformat()} "
            "contained no recognizable prize rows; trying XSMN.mobi"
        )
        _mark_fetch_failed(store, fetch_id, reason)
        return _collect_xsmn_fallback(
            store,
            region=region,
            target_date=target_date,
            db_region=db_region,
        )

    by_province: dict[str, dict[str, list[str]]] = {}
    for row in rows:
        by_province.setdefault(row.province, {}).setdefault(row.prize, []).extend(row.numbers)

    return _publish_provinces(
        store,
        by_province,
        target_date=target_date,
        source_url=url,
        fetched_at=fetched_at,
        db_region=db_region,
        source_fetch_id=fetch_id,
    )


def main() -> None:
    parser = __import__("argparse").ArgumentParser()
    parser.add_argument(
        "--region",
        choices=["mien-bac", "mien-trung", "mien-nam"],
        required=True,
    )
    parser.add_argument(
        "--date",
        help="Exact source date YYYY-MM-DD; omit for today's Vietnam date.",
    )
    args = parser.parse_args()
    target_date = (
        date.fromisoformat(args.date)
        if args.date
        else datetime.now(ZoneInfo("Asia/Ho_Chi_Minh")).date()
    )
    ids = collect(args.region, target_date)
    print(
        f"published {len(ids)} draw(s) for {args.region}: "
        f"{', '.join(ids) if ids else 'none'}"
    )


if __name__ == "__main__":
    main()
