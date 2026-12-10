from datetime import date

import pytest

from scraper.sources.minhngoc_html import (
    HostRateLimiter,
    build_region_url,
    extract_region_result_date,
    parse_html,
)


MB_FIXTURE = """
<div>TRỰC TIẾP XỔ SỐ Miền Bắc - 10/12/2026</div>
<table class="bkqmienbac"><tr><td><table class="current-north-results">
<tr><td class="giaidbl">Giải ĐB</td><td class="giaidb"><div><span>0</span><span>6</span><span>3</span><span>9</span><span>7</span></div></td></tr>
<tr><td class="giai1l">Giải nhất</td><td class="giai1"><div>47105</div></td></tr>
<tr><td class="giai2l">Giải nhì</td><td class="giai2"><div>67342</div><div>02504</div></td></tr>
<tr><td class="giai3l">Giải ba</td><td class="giai3"><div>10418</div><div>72338</div><div>69055</div><div>83861</div><div>00663</div><div>11600</div></td></tr>
<tr><td class="giai4l">Giải tư</td><td class="giai4"><div>1152</div><div>2481</div><div>6830</div><div>0170</div></td></tr>
<tr><td class="giai5l">Giải năm</td><td class="giai5"><div>8421</div><div>1571</div><div>0433</div><div>4055</div><div>2680</div><div>4916</div></td></tr>
<tr><td class="giai6l">Giải sáu</td><td class="giai6"><div>856</div><div>232</div><div>124</div></td></tr>
<tr><td class="giai7l">Giải bảy</td><td class="giai7"><div>78</div><div>58</div><div>24</div><div>75</div></td></tr>
</table></td></tr></table>
<aside><table class="rightcl"><tr><td class="giaidbl">Giải ĐB</td><td class="giaidb"><div>99999</div></td></tr></table></aside>
"""

MN_FIXTURE = """
<div>KẾT QUẢ XỔ SỐ Miền Nam - 16/09/2026</div>
<table class="bkqmiennam"><tr><td><table class="rightcl">
<td class="tinh">Tây Ninh</td>
<td class="giai8"><div>09</div></td>
<td class="giai7"><div>123</div></td>
<td class="giaidb"><div>012345</div></td>
</table></td></tr></table>
"""

MT_FIXTURE = """
<div>KẾT QUẢ XỔ SỐ Miền Trung - 16/09/2026</div>
<section><table class="some-regional-wrapper"><tr><td><table class="rightcl">
<td class="tinh">Đà Nẵng</td>
<td class="giai8"><div>23</div></td>
<td class="giai1"><div>90069</div></td>
<td class="giaidb"><div>173506</div></td>
</table></td></tr></table></section>
"""


def test_build_region_url_uses_region_specific_daily_pages():
    assert build_region_url("mien-bac", date(2026, 9, 15)) == (
        "https://www.minhngoc.net/xo-so-truc-tiep/mien-bac.html"
    )
    assert build_region_url("mien-trung", date(2026, 9, 15)) == (
        "https://www.minhngoc.net/xo-so-truc-tiep/mien-trung.html"
    )
    assert build_region_url("mien-nam", date(2026, 9, 15)) == (
        "https://www.minhngoc.net/xo-so-truc-tiep/mien-nam.html"
    )


def test_extract_region_result_date():
    assert extract_region_result_date(MB_FIXTURE, "mien-bac") == date(2026, 12, 10)
    assert extract_region_result_date(MT_FIXTURE, "mien-trung") == date(2026, 9, 16)
    assert extract_region_result_date(MN_FIXTURE, "mien-nam") == date(2026, 9, 16)
    assert extract_region_result_date("<html>no results</html>", "mien-nam") is None


def test_parse_mien_bac_preserves_leading_zeroes_and_joins_animated_digits():
    rows = parse_html(MB_FIXTURE, "mien-bac", date(2026, 12, 10))
    assert any(row.prize == "Giải nhì" and row.numbers == ("67342", "02504") for row in rows)
    assert any(row.prize == "Giải bảy" and row.numbers == ("78", "58", "24", "75") for row in rows)
    assert any(row.prize == "Giải Đặc Biệt" and row.numbers == ("06397",) for row in rows)


def test_parse_mien_bac_maps_the_eight_official_prize_groups_without_legacy_inner_table():
    rows = parse_html(MB_FIXTURE, "mien-bac", date(2026, 12, 10))
    assert [row.prize for row in rows] == [
        "Giải bảy", "Giải sáu", "Giải năm", "Giải tư",
        "Giải ba", "Giải nhì", "Giải nhất", "Giải Đặc Biệt",
    ]
    assert {row.province for row in rows} == {"Hà Nội"}


def test_parse_mien_nam_extracts_province_and_numbers():
    rows = parse_html(MN_FIXTURE, "mien-nam")
    assert any(row.province == "Tây Ninh" and row.prize == "Giải tám" and row.numbers == ("09",) for row in rows)
    assert any(row.prize == "Giải Đặc Biệt" and row.numbers == ("012345",) for row in rows)


def test_parse_mien_trung_uses_province_tables():
    rows = parse_html(MT_FIXTURE, "mien-trung")
    assert any(row.province == "Đà Nẵng" and row.prize == "Giải tám" and row.numbers == ("23",) for row in rows)
    assert any(row.province == "Đà Nẵng" and row.prize == "Giải nhất" and row.numbers == ("90069",) for row in rows)



def test_mien_nam_ignores_sidebar_province_tables_outside_primary_result_block():
    html = """
    <div>KẾT QUẢ XỔ SỐ Miền Nam - 20/09/2026</div>
    <table class="bkqmiennam"><tr><td>
      <table class="rightcl">
        <td class="tinh">Tiền Giang</td>
        <td class="giai8"><div>08</div></td>
        <td class="giaidb"><div>248087</div></td>
      </table>
      <table class="rightcl">
        <td class="tinh">Kiên Giang</td>
        <td class="giai8"><div>35</div></td>
        <td class="giaidb"><div>237748</div></td>
      </table>
      <table class="rightcl">
        <td class="tinh">Đà Lạt</td>
        <td class="giai8"><div>44</div></td>
        <td class="giaidb"><div>722323</div></td>
      </table>
    </td></tr></table>
    <aside>
      <table class="rightcl">
        <td class="tinh">Tây Ninh</td>
        <td class="giai8"><div>77</div></td>
        <td class="giaidb"><div>024183</div></td>
      </table>
    </aside>
    """
    rows = parse_html(html, "mien-nam")
    provinces = {row.province for row in rows}
    assert provinces == {"Tiền Giang", "Kiên Giang", "Đà Lạt"}
    assert "Tây Ninh" not in provinces


def test_mien_trung_ignores_sidebar_province_tables_when_primary_wrapper_exists():
    html = """
    <div>KẾT QUẢ XỔ SỐ Miền Trung - 20/09/2026</div>
    <table class="bkqmientrung"><tr><td>
      <table class="rightcl">
        <td class="tinh">Kon Tum</td>
        <td class="giai8"><div>38</div></td>
        <td class="giaidb"><div>595460</div></td>
      </table>
      <table class="rightcl">
        <td class="tinh">Huế</td>
        <td class="giai8"><div>05</div></td>
        <td class="giaidb"><div>172613</div></td>
      </table>
      <table class="rightcl">
        <td class="tinh">Khánh Hòa</td>
        <td class="giai8"><div>02</div></td>
        <td class="giaidb"><div>921848</div></td>
      </table>
    </td></tr></table>
    <aside>
      <table class="rightcl">
        <td class="tinh">Đà Nẵng</td>
        <td class="giai8"><div>99</div></td>
        <td class="giaidb"><div>999999</div></td>
      </table>
    </aside>
    """
    rows = parse_html(html, "mien-trung")
    provinces = {row.province for row in rows}
    assert provinces == {"Kon Tum", "Huế", "Khánh Hòa"}
    assert "Đà Nẵng" not in provinces


def test_schedule_filter_keeps_only_sunday_mien_nam_provinces():
    html = """
    <div>KẾT QUẢ XỔ SỐ Miền Nam - 20/09/2026</div>
    <table class="bkqmiennam"><tr><td>
      <table class="rightcl"><td class="tinh">Tiền Giang</td><td class="giai8"><div>08</div></td></table>
      <table class="rightcl"><td class="tinh">Kiên Giang</td><td class="giai8"><div>35</div></td></table>
      <table class="rightcl"><td class="tinh">Đà Lạt</td><td class="giai8"><div>44</div></td></table>
      <table class="rightcl"><td class="tinh">Tây Ninh</td><td class="giai8"><div>77</div></td></table>
    </td></tr></table>
    """
    rows = parse_html(html, "mien-nam", date(2026, 9, 20))
    assert {row.province for row in rows} == {"Tiền Giang", "Kiên Giang", "Đà Lạt"}


def test_schedule_filter_keeps_current_sunday_mien_trung_provinces():
    html = """
    <div>KẾT QUẢ XỔ SỐ Miền Trung - 20/09/2026</div>
    <table class="bkqmiennam"><tr><td>
      <table class="rightcl"><td class="tinh">Kon Tum</td><td class="giai8"><div>38</div></td></table>
      <table class="rightcl"><td class="tinh">Huế</td><td class="giai8"><div>05</div></td></table>
      <table class="rightcl"><td class="tinh">Khánh Hòa</td><td class="giai8"><div>02</div></td></table>
      <table class="rightcl"><td class="tinh">Đà Nẵng</td><td class="giai8"><div>59</div></td></table>
    </td></tr></table>
    """
    rows = parse_html(html, "mien-trung", date(2026, 9, 20))
    assert {row.province for row in rows} == {"Kon Tum", "Huế", "Khánh Hòa"}


def test_schedule_filter_keeps_only_first_current_table_for_repeated_province():
    html = """
    <div>KẾT QUẢ XỔ SỐ Miền Trung - 20/09/2026</div>
    <table class="bkqmiennam"><tr><td>
      <table class="rightcl">
        <td class="tinh">Huế</td>
        <td class="giai8"><div>05</div></td>
        <td class="giaidb"><div>172613</div></td>
      </table>
      <table class="rightcl">
        <td class="tinh">Khánh Hòa</td>
        <td class="giai8"><div>02</div></td>
        <td class="giaidb"><div>921848</div></td>
      </table>
      <table class="rightcl">
        <td class="tinh">Huế</td>
        <td class="giai8"><div>31</div></td>
        <td class="giaidb"><div>542650</div></td>
      </table>
      <table class="rightcl">
        <td class="tinh">Khánh Hòa</td>
        <td class="giai8"><div>65</div></td>
        <td class="giaidb"><div>672316</div></td>
      </table>
    </td></tr></table>
    """
    rows = parse_html(html, "mien-trung", date(2026, 9, 20))
    hue_g8 = [r for r in rows if r.province == "Huế" and r.prize == "Giải tám"]
    kh_db = [r for r in rows if r.province == "Khánh Hòa" and r.prize == "Giải Đặc Biệt"]
    assert len(hue_g8) == 1
    assert hue_g8[0].numbers == ("05",)
    assert len(kh_db) == 1
    assert kh_db[0].numbers == ("921848",)

def test_rate_limiter_enforces_five_seconds_per_host():
    clock = [100.0]
    sleeps: list[float] = []

    def monotonic() -> float:
        return clock[0]

    def sleeper(seconds: float) -> None:
        sleeps.append(seconds)
        clock[0] += seconds

    limiter = HostRateLimiter(interval_seconds=5.0, monotonic=monotonic, sleeper=sleeper)
    url = "https://www.minhngoc.net.vn/ket-qua-xo-so/mien-nam/15-09-2026.html"
    limiter.wait(url)
    clock[0] += 1.0
    limiter.wait(url)
    assert sleeps == [4.0]


def test_rate_limiter_is_independent_per_host():
    clock = [100.0]
    sleeps: list[float] = []

    def monotonic() -> float:
        return clock[0]

    def sleeper(seconds: float) -> None:
        sleeps.append(seconds)
        clock[0] += seconds

    limiter = HostRateLimiter(interval_seconds=5.0, monotonic=monotonic, sleeper=sleeper)
    limiter.wait("https://www.minhngoc.net.vn/a")
    limiter.wait("https://example.com/b")
    assert sleeps == []


def test_unknown_region_rejected():
    with pytest.raises(ValueError):
        parse_html("<html></html>", "unknown")


def test_live_result_heading_date_overrides_the_page_date():
    stale = """
    <div>TRỰC TIẾP XỔ SỐ Miền Nam 09/12/2026</div>
    <h2>TRỰC TIẾP XỔ SỐ Miền Nam - 08/12/2026</h2>
    """
    current = """
    <div>TRỰC TIẾP XỔ SỐ Miền Nam 09/12/2026</div>
    <h2>TRỰC TIẾP XỔ SỐ Miền Nam - 09/12/2026</h2>
    """
    assert extract_region_result_date(stale, "mien-nam") == date(2026, 12, 8)
    assert extract_region_result_date(current, "mien-nam") == date(2026, 12, 9)


def test_live_mien_nam_page_parses_only_scheduled_stations_for_today():
    html = """
    <div>TRỰC TIẾP XỔ SỐ Miền Nam 09/12/2026</div>
    <h2>TRỰC TIẾP XỔ SỐ Miền Nam - 09/12/2026</h2>
    <table class="bkqmiennam"><tr><td>
      <table class="rightcl">
        <td class="tinh">Đồng Nai</td><td class="giai8"><div>81</div></td>
        <td class="giai7"><div>142</div></td>
      </table>
      <table class="rightcl">
        <td class="tinh">Cần Thơ</td><td class="giai8"><div>47</div></td>
      </table>
      <table class="rightcl">
        <td class="tinh">Sóc Trăng</td><td class="giai8"><div>04</div></td>
        <td class="giai7"><div>036</div></td>
      </table>
      <table class="rightcl">
        <td class="tinh">Tây Ninh</td><td class="giai8"><div>99</div></td>
      </table>
    </td></tr></table>
    """
    rows = parse_html(html, "mien-nam", date(2026, 12, 9))
    assert {row.province for row in rows} == {"Đồng Nai", "Cần Thơ", "Sóc Trăng"}
    assert any(row.province == "Đồng Nai" and row.prize == "Giải tám" and row.numbers == ("81",) for row in rows)
    assert any(row.province == "Cần Thơ" and row.prize == "Giải tám" and row.numbers == ("47",) for row in rows)
    assert any(row.province == "Sóc Trăng" and row.prize == "Giải bảy" and row.numbers == ("036",) for row in rows)


def test_north_station_is_resolved_from_draw_weekday():
    rows = parse_html(MB_FIXTURE, "mien-bac", date(2026, 9, 16))
    assert rows
    assert {row.province for row in rows} == {"Bắc Ninh"}


def test_cell_numbers_join_nested_digit_spans_and_preserve_leading_zeroes():
    html = """
    <table class="bkqmiennam"><tr><td>
      <table class="rightcl">
        <td class="tinh">Sóc Trăng</td>
        <td class="giai8"><div><span>0</span><span>4</span></div></td>
        <td class="giai7"><div><span>0</span><span>3</span><span>6</span></div></td>
        <td class="giai6">
          <div><span>4</span><span>2</span><span>9</span><span>2</span></div>
          <div>5887</div>
          <div>5200</div>
        </td>
      </table>
    </td></tr></table>
    """
    rows = parse_html(html, "mien-nam")
    values = {(row.prize, row.numbers) for row in rows}
    assert ("Giải tám", ("04",)) in values
    assert ("Giải bảy", ("036",)) in values
    assert ("Giải sáu", ("4292", "5887", "5200")) in values



def test_mien_bac_parser_publishes_partial_live_prizes_without_waiting_for_all_groups():
    partial = """
    <div>TRỰC TIẾP XỔ SỐ Miền Bắc - 10/12/2026</div>
    <table class="bkqmienbac"><tr><td><table>
      <tr><td class="giai7l">Giải bảy</td><td class="giai7"><div>78</div><div>58</div></td></tr>
      <tr><td class="giai6l">Giải sáu</td><td class="giai6"><div><span>8</span><span>5</span><span>6</span></div></td></tr>
    </table></td></tr></table>
    """
    rows = parse_html(partial, "mien-bac", date(2026, 12, 10))
    values = {row.prize: row.numbers for row in rows}
    assert values == {
        "Giải bảy": ("78", "58"),
        "Giải sáu": ("856",),
    }
