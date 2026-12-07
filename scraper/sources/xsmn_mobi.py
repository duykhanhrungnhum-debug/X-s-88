"""Live-result adapter for the XSMN.mobi three-region pages."""
from __future__ import annotations

import re
import unicodedata
from datetime import date

from bs4 import BeautifulSoup, Tag

from .minhngoc_html import FetchResponse, fetch_html

LIVE_URLS = {
    "mien-nam": "https://xsmn.mobi/truc-tiep-xsmn.html",
    "mien-trung": "https://xsmn.mobi/truc-tiep-xsmt.html",
    "mien-bac": "https://xsmn.mobi/truc-tiep-xsmb.html",
}

REGION_CODES = {
    "mien-nam": "XSMN",
    "mien-trung": "XSMT",
    "mien-bac": "XSMB",
}

PROVINCE_ALIASES = {
    "mien-nam": {
        "tp hcm": "TP. HCM",
        "tp ho chi minh": "TP. HCM",
        "thanh pho ho chi minh": "TP. HCM",
        "dong thap": "Đồng Tháp",
        "ca mau": "Cà Mau",
        "ben tre": "Bến Tre",
        "vung tau": "Vũng Tàu",
        "bac lieu": "Bạc Liêu",
        "dong nai": "Đồng Nai",
        "can tho": "Cần Thơ",
        "soc trang": "Sóc Trăng",
        "tay ninh": "Tây Ninh",
        "an giang": "An Giang",
        "binh thuan": "Bình Thuận",
        "vinh long": "Vĩnh Long",
        "binh duong": "Bình Dương",
        "tra vinh": "Trà Vinh",
        "long an": "Long An",
        "binh phuoc": "Bình Phước",
        "hau giang": "Hậu Giang",
        "tien giang": "Tiền Giang",
        "kien giang": "Kiên Giang",
        "da lat": "Đà Lạt",
    },
    "mien-trung": {
        "thua thien hue": "Huế",
        "hue": "Huế",
        "phu yen": "Phú Yên",
        "dak lak": "Đắk Lắk",
        "dac lac": "Đắk Lắk",
        "quang nam": "Quảng Nam",
        "da nang": "Đà Nẵng",
        "khanh hoa": "Khánh Hòa",
        "binh dinh": "Bình Định",
        "quang tri": "Quảng Trị",
        "quang binh": "Quảng Bình",
        "gia lai": "Gia Lai",
        "ninh thuan": "Ninh Thuận",
        "quang ngai": "Quảng Ngãi",
        "dak nong": "Đắk Nông",
        "kon tum": "Kon Tum",
    },
    "mien-bac": {
        "ha noi": "Hà Nội",
        "thai binh": "Thái Bình",
        "quang ninh": "Quảng Ninh",
        "bac ninh": "Bắc Ninh",
        "hai phong": "Hải Phòng",
        "nam dinh": "Nam Định",
    },
}

# Prize number lengths differ by region. Southern/central results have 9
# prize rows; northern results have 8 rows and different digit lengths.
SOUTH_CENTRAL_PRIZE_ROWS = {
    "g8": ("Giải tám", 2),
    "giai tam": ("Giải tám", 2),
    "g7": ("Giải bảy", 3),
    "giai bay": ("Giải bảy", 3),
    "g6": ("Giải sáu", 4),
    "giai sau": ("Giải sáu", 4),
    "g5": ("Giải năm", 4),
    "giai nam": ("Giải năm", 4),
    "g4": ("Giải tư", 5),
    "giai tu": ("Giải tư", 5),
    "g3": ("Giải ba", 5),
    "giai ba": ("Giải ba", 5),
    "g2": ("Giải nhì", 5),
    "giai nhi": ("Giải nhì", 5),
    "g1": ("Giải nhất", 5),
    "giai nhat": ("Giải nhất", 5),
    "db": ("Giải Đặc Biệt", 6),
    "gdb": ("Giải Đặc Biệt", 6),
    "dac biet": ("Giải Đặc Biệt", 6),
    "giai dac biet": ("Giải Đặc Biệt", 6),
}

NORTH_PRIZE_ROWS = {
    "db": ("Giải Đặc Biệt", 5),
    "gdb": ("Giải Đặc Biệt", 5),
    "dac biet": ("Giải Đặc Biệt", 5),
    "giai dac biet": ("Giải Đặc Biệt", 5),
    "g1": ("Giải nhất", 5),
    "giai nhat": ("Giải nhất", 5),
    "g2": ("Giải nhì", 5),
    "giai nhi": ("Giải nhì", 5),
    "g3": ("Giải ba", 5),
    "giai ba": ("Giải ba", 5),
    "g4": ("Giải tư", 4),
    "giai tu": ("Giải tư", 4),
    "g5": ("Giải năm", 4),
    "giai nam": ("Giải năm", 4),
    "g6": ("Giải sáu", 3),
    "giai sau": ("Giải sáu", 3),
    "g7": ("Giải bảy", 2),
    "giai bay": ("Giải bảy", 2),
}


class XsmnDateMismatchError(RuntimeError):
    """The live page does not show the requested draw date."""


def _norm(value: str) -> str:
    value = value.strip().replace("Đ", "D").replace("đ", "d")
    value = unicodedata.normalize("NFKD", value)
    value = "".join(ch for ch in value if not unicodedata.combining(ch))
    return re.sub(r"[^a-z0-9]+", " ", value.lower()).strip()


def build_live_url(region: str) -> str:
    try:
        return LIVE_URLS[region]
    except KeyError as exc:
        raise ValueError(f"Unsupported XSMN.mobi region: {region}") from exc


def extract_live_date(html: bytes | str, region: str) -> date | None:
    if region not in REGION_CODES:
        raise ValueError(f"Unsupported XSMN.mobi region: {region}")
    soup = BeautifulSoup(html, "html.parser")
    text = " ".join(soup.get_text(" ", strip=True).split())
    code = REGION_CODES[region]
    match = re.search(
        rf"\b{code}\s+ngày\s+(\d{{1,2}})-(\d{{1,2}})-(\d{{4}})\b",
        text,
        re.IGNORECASE,
    )
    if not match:
        return None
    day, month, year = (int(part) for part in match.groups())
    return date(year, month, day)


def _direct_cells(row: Tag) -> list[Tag]:
    return [
        child for child in row.find_all(["th", "td"], recursive=False)
        if isinstance(child, Tag)
    ]


def _numbers(text: str, expected_length: int) -> list[str]:
    return [
        value
        for value in re.findall(r"(?<!\d)\d{2,6}(?!\d)", text)
        if len(value) == expected_length
    ]


def parse_live_page(html: bytes | str, region: str) -> dict[str, dict[str, list[str]]]:
    """Parse a province-by-prize live table; incomplete prize rows are allowed."""
    aliases = PROVINCE_ALIASES.get(region)
    if aliases is None:
        raise ValueError(f"Unsupported XSMN.mobi region: {region}")

    soup = BeautifulSoup(html, "html.parser")
    for table in soup.find_all("table"):
        rows = table.find_all("tr")
        if len(rows) < 2:
            continue

        province_columns: dict[int, str] = {}
        for row in rows:
            cells = _direct_cells(row)
            if len(cells) < 2:
                continue
            found: dict[int, str] = {}
            for index, cell in enumerate(cells):
                alias = _norm(cell.get_text(" ", strip=True))
                if alias in aliases:
                    found[index] = aliases[alias]
            if found:
                province_columns = found
                break

        if not province_columns:
            continue

        parsed: dict[str, dict[str, list[str]]] = {
            province: {} for province in province_columns.values()
        }
        recognized_rows = 0
        for row in rows:
            cells = _direct_cells(row)
            if not cells:
                continue
            label = _norm(cells[0].get_text(" ", strip=True))
            compact = label.replace(" ", "")
            prize_map = NORTH_PRIZE_ROWS if region == "mien-bac" else SOUTH_CENTRAL_PRIZE_ROWS
            prize = prize_map.get(compact) or prize_map.get(label)
            if not prize:
                continue
            prize_name, number_length = prize
            recognized_rows += 1
            for column_index, province in province_columns.items():
                if column_index >= len(cells):
                    continue
                values = _numbers(cells[column_index].get_text(" ", strip=True), number_length)
                if values:
                    parsed[province][prize_name] = values

        if recognized_rows and any(prizes for prizes in parsed.values()):
            return {
                province: prizes
                for province, prizes in parsed.items()
                if prizes
            }

    return {}


def fetch_live(region: str) -> FetchResponse:
    return fetch_html(build_live_url(region))
