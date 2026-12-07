from datetime import date

from scraper.sources.xsmn_mobi import (
    build_live_url,
    extract_live_date,
    parse_live_page,
)


SOUTH_HTML = """
<html><body>
  <div>XSMN » XSMN thứ 2 » XSMN ngày 7-12-2026</div>
  <table>
    <tr><th>Giải</th><th>TP HCM</th><th>Đồng Tháp</th><th>Cà Mau</th></tr>
    <tr><td>G8</td><td></td><td>82</td><td>74</td></tr>
    <tr><td>G7</td><td></td><td>760</td><td>714</td></tr>
    <tr><td>G6</td><td></td><td>5252 6334 3664</td><td>8810 9337 3980</td></tr>
    <tr><td>G5</td><td></td><td></td><td>2667</td></tr>
    <tr><td>ĐB</td><td></td><td></td><td></td></tr>
  </table>
</body></html>
"""


def test_extracts_live_xsmn_draw_date():
    assert extract_live_date(SOUTH_HTML, "mien-nam") == date(2026, 12, 7)


def test_parses_partially_published_south_results_without_filling_blanks():
    parsed = parse_live_page(SOUTH_HTML, "mien-nam")

    assert parsed["Đồng Tháp"]["Giải tám"] == ["82"]
    assert parsed["Đồng Tháp"]["Giải bảy"] == ["760"]
    assert parsed["Đồng Tháp"]["Giải sáu"] == ["5252", "6334", "3664"]
    assert parsed["Cà Mau"]["Giải năm"] == ["2667"]
    assert "TP. HCM" not in parsed


def test_build_live_urls_are_region_specific():
    assert build_live_url("mien-nam") == "https://xsmn.mobi/truc-tiep-xsmn.html"
    assert build_live_url("mien-trung") == "https://xsmn.mobi/truc-tiep-xsmt.html"
    assert build_live_url("mien-bac") == "https://xsmn.mobi/truc-tiep-xsmb.html"
