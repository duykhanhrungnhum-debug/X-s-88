from datetime import date

import pytest

from scraper import collect_live
from scraper.sources.minhngoc import PrizeRow
from scraper.sources.minhngoc_html import FetchResponse


class FakeStore:
    def __init__(self):
        self.fetch_calls = []
        self.publish_calls = []
        self.status_updates = []

    def record_fetch(self, **kwargs):
        self.fetch_calls.append(kwargs)
        return f"fetch-{len(self.fetch_calls)}"

    def update_fetch_status(self, fetch_id, *, status, error_message):
        self.status_updates.append((fetch_id, status, error_message))


def test_collect_maps_source_region_to_database_enum(monkeypatch):
    store = FakeStore()
    response = FetchResponse(
        url="https://www.minhngoc.net.vn/ket-qua-xo-so/mien-nam/15-09-2026.html",
        status_code=200,
        content=b"fixture",
        content_hash="hash",
    )
    rows = [
        PrizeRow("Tây Ninh", "mien-nam", "Giải tám", ("09",)),
        PrizeRow("Tây Ninh", "mien-nam", "Giải Đặc Biệt", ("012345",)),
    ]

    monkeypatch.setattr(collect_live.SupabaseStore, "from_env", lambda: store)
    monkeypatch.setattr(collect_live, "fetch_html", lambda url: response)
    monkeypatch.setattr(collect_live, "extract_region_result_date", lambda content, region: date(2026, 9, 15))
    monkeypatch.setattr(collect_live, "parse_html", lambda content, region, target_date=None: rows)
    monkeypatch.setattr(collect_live, "validate_result", lambda result: result)
    monkeypatch.setattr(
        collect_live,
        "publish_validated_result",
        lambda store, result, **kwargs: store.publish_calls.append((result, kwargs)) or "draw-1",
    )

    published = collect_live.collect("mien-nam", date(2026, 9, 15))

    assert published == ["draw-1"]
    assert len(store.fetch_calls) == 1
    result, kwargs = store.publish_calls[0]
    assert result.province == "Tây Ninh"
    assert result.prizes == {"Giải tám": ["09"], "Giải Đặc Biệt": ["012345"]}
    assert kwargs["region"] == "south"
    assert kwargs["source_fetch_id"] == "fetch-1"


def test_collect_refuses_mismatched_primary_and_fallback_dates(monkeypatch):
    store = FakeStore()
    primary = FetchResponse(
        url="https://www.minhngoc.net.vn/ket-qua-xo-so/mien-nam/17-09-2026.html",
        status_code=200,
        content=b"primary-stale",
        content_hash="primary-hash",
    )
    fallback = FetchResponse(
        url="https://xsmn.mobi/truc-tiep-xsmn.html",
        status_code=200,
        content=b"fallback-stale",
        content_hash="fallback-hash",
    )

    monkeypatch.setattr(collect_live.SupabaseStore, "from_env", lambda: store)
    monkeypatch.setattr(collect_live, "fetch_html", lambda url: primary)
    monkeypatch.setattr(collect_live, "extract_region_result_date", lambda content, region: date(2026, 9, 16))
    monkeypatch.setattr(collect_live, "fetch_live", lambda region: fallback)
    monkeypatch.setattr(collect_live, "extract_live_date", lambda content, region: date(2026, 9, 16))
    monkeypatch.setattr(collect_live, "parse_live_page", lambda content, region: pytest.fail("stale fallback must not be parsed"))
    monkeypatch.setattr(collect_live, "parse_html", lambda content, region, target_date=None: pytest.fail("stale primary must not be parsed"))

    with pytest.raises(collect_live.SourceDateMismatchError, match="XSMN.mobi returned"):
        collect_live.collect("mien-nam", date(2026, 9, 17))

    assert len(store.publish_calls) == 0
    assert len(store.status_updates) == 2


def test_all_source_regions_have_database_enum_mapping():
    assert collect_live.SOURCE_TO_DB_REGION == {
        "mien-bac": "north",
        "mien-trung": "central",
        "mien-nam": "south",
    }


def test_province_code_preserves_vietnamese_d_as_ascii_d():
    assert collect_live.province_code("Đà Nẵng") == "da-nang"
    assert collect_live.province_code("Đồng Nai") == "dong-nai"
    assert collect_live.province_code("Đắk Nông") == "dak-nong"


def test_province_code_normalizes_punctuation():
    assert collect_live.province_code("TP. HCM") == "tp-hcm"



def test_collect_uses_xsmn_mobi_when_minhngoc_page_is_stale(monkeypatch):
    from scraper.sources.minhngoc_html import FetchResponse

    store = FakeStore()
    primary = FetchResponse(
        url="https://www.minhngoc.net.vn/ket-qua-xo-so/mien-nam/07-12-2026.html",
        status_code=200,
        content=b"stale",
        content_hash="stale-hash",
    )
    fallback = FetchResponse(
        url="https://xsmn.mobi/truc-tiep-xsmn.html",
        status_code=200,
        content=b"live-partial",
        content_hash="live-hash",
    )
    fallback_rows = {
        "Đồng Tháp": {"Giải tám": ["82"], "Giải bảy": ["760"]},
        "Cà Mau": {"Giải tám": ["74"], "Giải bảy": ["714"]},
    }

    monkeypatch.setattr(collect_live.SupabaseStore, "from_env", lambda: store)
    monkeypatch.setattr(collect_live, "fetch_html", lambda url: primary)
    monkeypatch.setattr(
        collect_live, "extract_region_result_date", lambda content, region: date(2026, 12, 6)
    )
    monkeypatch.setattr(collect_live, "fetch_live", lambda region: fallback)
    monkeypatch.setattr(
        collect_live, "extract_live_date", lambda content, region: date(2026, 12, 7)
    )
    monkeypatch.setattr(collect_live, "parse_live_page", lambda content, region: fallback_rows)
    monkeypatch.setattr(
        collect_live,
        "publish_validated_result",
        lambda store, result, **kwargs: store.publish_calls.append((result, kwargs))
        or f"draw-{len(store.publish_calls)}",
    )

    published = collect_live.collect("mien-nam", date(2026, 12, 7))

    assert len(published) == 2
    assert len(store.fetch_calls) == 2
    assert store.fetch_calls[0]["source_name"] == "minhngoc"
    assert store.fetch_calls[1]["source_name"] == "xsmn_mobi"
    assert store.status_updates[0][1] == "failed"
    assert "returned mien-nam results for 2026-12-06" in store.status_updates[0][2]
    assert all(kwargs["source_fetch_id"] == "fetch-2" for _, kwargs in store.publish_calls)
    assert {result.province for result, _ in store.publish_calls} == {"Đồng Tháp", "Cà Mau"}
    assert all(result.source_url == "https://xsmn.mobi/truc-tiep-xsmn.html" for result, _ in store.publish_calls)



def test_collect_marks_correct_date_without_numbers_as_not_ready_not_failed(monkeypatch):
    store = FakeStore()
    primary = FetchResponse(
        url="https://www.minhngoc.net.vn/ket-qua-xo-so/mien-bac/07-12-2026.html",
        status_code=200,
        content=b"stale-primary",
        content_hash="primary-hash",
    )
    fallback = FetchResponse(
        url="https://xsmn.mobi/truc-tiep-xsmb.html",
        status_code=200,
        content=b"live-page-no-prizes-yet",
        content_hash="fallback-hash",
    )

    monkeypatch.setattr(collect_live.SupabaseStore, "from_env", lambda: store)
    monkeypatch.setattr(collect_live, "fetch_html", lambda url: primary)
    monkeypatch.setattr(
        collect_live, "extract_region_result_date",
        lambda content, region: date(2026, 12, 6),
    )
    monkeypatch.setattr(collect_live, "fetch_live", lambda region: fallback)
    monkeypatch.setattr(
        collect_live, "extract_live_date",
        lambda content, region: date(2026, 12, 7),
    )
    monkeypatch.setattr(collect_live, "parse_live_page", lambda content, region: {})

    with pytest.raises(collect_live.SourceNoResultsYetError, match="no published prize values yet"):
        collect_live.collect("mien-bac", date(2026, 12, 7))

    assert len(store.publish_calls) == 0
    assert len(store.fetch_calls) == 2
    assert store.status_updates == [("fetch-1", "failed", store.status_updates[0][2])]
    assert "trying XSMN.mobi" in store.status_updates[0][2]
