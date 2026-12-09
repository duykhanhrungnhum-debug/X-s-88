import pytest

from scraper.supabase_store import SupabaseStore, normalize_supabase_url


def test_normalize_project_url():
    assert normalize_supabase_url("https://example.supabase.co") == "https://example.supabase.co"
    assert normalize_supabase_url("https://example.supabase.co/") == "https://example.supabase.co"


def test_normalize_rest_endpoint_url():
    assert normalize_supabase_url("https://example.supabase.co/rest/v1/") == "https://example.supabase.co"
    assert normalize_supabase_url("https://example.supabase.co/rest/v1") == "https://example.supabase.co"


@pytest.mark.parametrize(
    "url",
    [
        "http://example.supabase.co",
        "https://example.supabase.co/rest/v2",
        "https://example.supabase.co/functions/v1",
        "https://example.supabase.co/rest/v1?x=1",
    ],
)
def test_reject_invalid_supabase_url(url):
    with pytest.raises(RuntimeError):
        normalize_supabase_url(url)


def test_find_or_create_province_refuses_region_mismatch(monkeypatch):
    store = SupabaseStore("https://example.supabase.co", "test-secret")

    def fake_request(method, table, **kwargs):
        assert method == "GET"
        assert table == "lottery_provinces"
        return [{"id": "province-1", "name": "Đồng Nai", "region": "central"}]

    monkeypatch.setattr(store, "_request", fake_request)

    with pytest.raises(RuntimeError, match="refusing to mix regions"):
        store.find_or_create_province(code="dong-nai", name="Đồng Nai", region="south")


def test_find_or_create_province_accepts_matching_region(monkeypatch):
    store = SupabaseStore("https://example.supabase.co", "test-secret")

    monkeypatch.setattr(
        store,
        "_request",
        lambda method, table, **kwargs: [{"id": "province-1", "name": "Đồng Nai", "region": "south"}],
    )

    assert store.find_or_create_province(code="dong-nai", name="Đồng Nai", region="south") == "province-1"


def _validated_result():
    from datetime import datetime, timezone

    from scraper.models import LotteryResult, ResultStatus

    return LotteryResult(
        province="Đồng Nai",
        draw_date="2026-12-09",
        prizes={
            "Giải tám": ["63"],
            "Giải Đặc Biệt": ["231793"],
        },
        source_url="https://www.minhngoc.net/xo-so-truc-tiep/mien-nam.html",
        fetched_at=datetime(2026, 12, 9, 9, 42, tzinfo=timezone.utc),
        status=ResultStatus.VALIDATED,
    )


def test_publish_validated_result_reads_back_and_verifies_upsert(monkeypatch):
    store = SupabaseStore("https://example.supabase.co", "test-secret")
    calls = []

    def fake_request(method, table, **kwargs):
        calls.append((method, table, kwargs))
        if method == "GET" and table == "lottery_provinces":
            return [{"id": "province-1", "name": "Đồng Nai", "region": "south"}]
        if method == "POST" and table == "lottery_draws":
            return [{"id": "draw-1"}]
        if method == "GET" and table == "lottery_results":
            return [
                {"prize_code": "G1", "numbers": ["63"]},
                {"prize_code": "G9", "numbers": ["231793"]},
            ]
        return []

    monkeypatch.setattr(store, "_request", fake_request)

    draw_id = store.publish_validated_result(
        _validated_result(),
        province_code="dong-nai",
        region="south",
        source_fetch_id="fetch-1",
    )

    assert draw_id == "draw-1"
    assert ("GET", "lottery_results") in [
        (method, table) for method, table, _ in calls
    ]


def test_publish_validated_result_fails_when_readback_differs(monkeypatch):
    store = SupabaseStore("https://example.supabase.co", "test-secret")

    def fake_request(method, table, **kwargs):
        if method == "GET" and table == "lottery_provinces":
            return [{"id": "province-1", "name": "Đồng Nai", "region": "south"}]
        if method == "POST" and table == "lottery_draws":
            return [{"id": "draw-1"}]
        if method == "GET" and table == "lottery_results":
            return [
                {"prize_code": "G1", "numbers": ["63"]},
                {"prize_code": "G9", "numbers": ["814258"]},
            ]
        return []

    monkeypatch.setattr(store, "_request", fake_request)

    with pytest.raises(RuntimeError, match="read-back verification failed"):
        store.publish_validated_result(
            _validated_result(),
            province_code="dong-nai",
            region="south",
            source_fetch_id="fetch-1",
        )
