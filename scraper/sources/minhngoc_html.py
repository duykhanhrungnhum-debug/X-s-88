from __future__ import annotations

import hashlib
import re
import time
from dataclasses import dataclass, field
from datetime import date, datetime
from threading import Lock
from typing import Callable
from urllib.parse import urlparse

import requests
from bs4 import BeautifulSoup, Tag

from scraper.sources.minhngoc import PrizeRow, normalize_number

DEFAULT_TIMEOUT_SECONDS = 15
DEFAULT_USER_AGENT = "Xoso88/0.1 (+respectful public-results collector)"
MIN_REQUEST_INTERVAL_SECONDS = 5.0
SOURCE_REGION_NAMES = {
    "mien-bac": "Bắc",
    "mien-trung": "Trung",
    "mien-nam": "Nam",
}

EXPECTED_PROVINCES_BY_WEEKDAY = {
    "mien-bac": {
        0: {"Hà Nội"},
        1: {"Quảng Ninh"},
        2: {"Bắc Ninh"},
        3: {"Hà Nội"},
        4: {"Hải Phòng"},
        5: {"Nam Định"},
        6: {"Thái Bình"},
    },
    "mien-nam": {
        0: {"TP. HCM", "Đồng Tháp", "Cà Mau"},
        1: {"Bến Tre", "Vũng Tàu", "Bạc Liêu"},
        2: {"Đồng Nai", "Cần Thơ", "Sóc Trăng"},
        3: {"Tây Ninh", "An Giang", "Bình Thuận"},
        4: {"Vĩnh Long", "Bình Dương", "Trà Vinh"},
        5: {"TP. HCM", "Long An", "Bình Phước", "Hậu Giang"},
        6: {"Tiền Giang", "Kiên Giang", "Đà Lạt"},
    },
    "mien-trung": {
        0: {"Phú Yên", "Huế"},
        1: {"Đắk Lắk", "Quảng Nam"},
        2: {"Đà Nẵng", "Khánh Hòa"},
        3: {"Bình Định", "Quảng Trị", "Quảng Bình"},
        4: {"Gia Lai", "Ninh Thuận"},
        5: {"Đà Nẵng", "Quảng Ngãi", "Đắk Nông"},
        6: {"Kon Tum", "Huế", "Khánh Hòa"},
    },
}


@dataclass(frozen=True)
class FetchResponse:
    url: str
    status_code: int
    content: bytes
    content_hash: str


@dataclass
class HostRateLimiter:
    """Serialize requests per host and enforce a minimum interval."""

    interval_seconds: float = MIN_REQUEST_INTERVAL_SECONDS
    monotonic: Callable[[], float] = time.monotonic
    sleeper: Callable[[float], None] = time.sleep
    _last_request_at: dict[str, float] = field(default_factory=dict, init=False)
    _lock: Lock = field(default_factory=Lock, init=False)

    def wait(self, url: str) -> None:
        host = urlparse(url).netloc.lower()
        with self._lock:
            now = self.monotonic()
            last = self._last_request_at.get(host)
            if last is not None:
                remaining = self.interval_seconds - (now - last)
                if remaining > 0:
                    self.sleeper(remaining)
                    now = self.monotonic()
            self._last_request_at[host] = now


def build_region_url(region: str, target_date: date) -> str:
    """Build the verified region-specific Minh Ngoc daily result URL."""
    if region not in SOURCE_REGION_NAMES:
        raise ValueError(f"Unsupported region: {region}")
    # Use Minh Ngoc's live, region-specific feed. The dated archive pages can
    # lag behind the live broadcast and still show yesterday's draw.
    return f"https://www.minhngoc.net/xo-so-truc-tiep/{region}.html"


def fetch_html(
    url: str,
    *,
    session: requests.Session | None = None,
    timeout: float = DEFAULT_TIMEOUT_SECONDS,
    rate_limiter: HostRateLimiter | None = None,
) -> FetchResponse:
    limiter = rate_limiter or HostRateLimiter()
    limiter.wait(url)
    client = session or requests.Session()
    response = client.get(
        url,
        timeout=timeout,
        headers={"User-Agent": DEFAULT_USER_AGENT, "Accept": "text/html"},
    )
    response.raise_for_status()
    content = response.content
    return FetchResponse(url, response.status_code, content, hashlib.sha256(content).hexdigest())


def extract_region_result_date(html: bytes | str, region: str) -> date | None:
    """Extract the date attached to the requested region result section."""
    if region not in SOURCE_REGION_NAMES:
        raise ValueError(f"Unsupported region: {region}")
    soup = BeautifulSoup(html, "html.parser")
    text = " ".join(soup.get_text(" ", strip=True).split())
    region_name = SOURCE_REGION_NAMES[region]
    # Live pages include a page-date heading without a separator, followed by
    # the actual result-table heading with " - DD/MM/YYYY". Match the latter
    # so yesterday's retained table is never mistaken for today's draw.
    pattern = re.compile(
        rf"(?:TRỰC TIẾP|KẾT QUẢ)\s+XỔ\s+SỐ\s+Miền\s+{re.escape(region_name)}"
        rf"\s*-\s*(\d{{2}}/\d{{2}}/\d{{4}})",
        re.IGNORECASE,
    )
    matches = pattern.findall(text)
    if not matches:
        return None
    return datetime.strptime(matches[-1], "%d/%m/%Y").date()


def _cell_numbers(cell: Tag) -> list[str]:
    """Read one complete number per result node, including animated digit spans.

    Minh Ngoc sometimes renders a number as separate nested digit spans. Read
    each direct result container as a whole before considering leaf-node
    fallbacks; otherwise a value such as 036 can be split into 0, 3, 6.
    """
    containers = cell.find_all("div", recursive=False)
    if not containers:
        containers = cell.find_all(["span", "strong"], recursive=False)

    values: list[str] = []
    for node in containers:
        text = node.get_text("", strip=True)
        if text and text.isdigit():
            values.append(normalize_number(text))

    if not values:
        leaves = [
            node for node in cell.find_all(["div", "span", "strong"], recursive=True)
            if not node.find(["div", "span", "strong"])
        ]
        for node in leaves:
            text = node.get_text("", strip=True)
            if text and text.isdigit():
                values.append(normalize_number(text))

    if not values:
        text = cell.get_text(" ", strip=True)
        values = [normalize_number(part) for part in text.replace("-", " ").split() if part.isdigit()]
    return values


def _fixed_length_numbers(cell: Tag, number_length: int) -> list[str]:
    """Extract complete fixed-width Northern results, including animated digit spans."""
    containers = cell.find_all("div", recursive=False)
    values: list[str] = []
    for node in containers:
        digits = re.sub(r"\D", "", node.get_text("", strip=True))
        if len(digits) >= number_length and len(digits) % number_length == 0:
            values.extend(
                normalize_number(digits[i:i + number_length])
                for i in range(0, len(digits), number_length)
            )
    if values:
        return values

    # Some live versions split one number into several nested spans without
    # whitespace. Join the cell text and split only at the official digit width.
    digits = re.sub(r"\D", "", cell.get_text("", strip=True))
    if len(digits) < number_length or len(digits) % number_length:
        return []
    return [
        normalize_number(digits[i:i + number_length])
        for i in range(0, len(digits), number_length)
    ]


def parse_mien_bac(
    html: bytes | str,
    target_date: date | None = None,
) -> list[PrizeRow]:
    soup = BeautifulSoup(html, "html.parser")
    outer = soup.find("table", class_="bkqmienbac")
    legacy_inner = soup.find("table", class_="bkqtinhmienbac")
    scope = outer if isinstance(outer, Tag) else legacy_inner
    if not isinstance(scope, Tag):
        return []

    # Northern lottery has eight prize groups: G7 through G1 and the special
    # prize. Do not create a fictitious G8 row.
    mapping = (
        ("giai7l", "giai7", "Giải bảy", 2, {"giải bảy", "giai bay", "g7"}),
        ("giai6l", "giai6", "Giải sáu", 3, {"giải sáu", "giai sau", "g6"}),
        ("giai5l", "giai5", "Giải năm", 4, {"giải năm", "giai nam", "g5"}),
        ("giai4l", "giai4", "Giải tư", 4, {"giải tư", "giai tu", "g4"}),
        ("giai3l", "giai3", "Giải ba", 5, {"giải ba", "giai ba", "g3"}),
        ("giai2l", "giai2", "Giải nhì", 5, {"giải nhì", "giai nhi", "g2"}),
        ("giai1l", "giai1", "Giải nhất", 5, {"giải nhất", "giai nhat", "g1"}),
        ("giaidbl", "giaidb", "Giải Đặc Biệt", 5, {
            "giải đb", "giai db", "đb", "db", "đặc biệt", "dac biet", "giai dac biet"
        }),
    )
    province = (
        next(iter(EXPECTED_PROVINCES_BY_WEEKDAY["mien-bac"][target_date.weekday()]))
        if target_date is not None
        else "Hà Nội"
    )
    parsed: dict[str, list[str]] = {}

    for row in scope.find_all("tr"):
        cells = row.find_all(["td", "th"], recursive=False)
        if len(cells) < 2:
            continue

        definition = None
        label_index = -1
        for index, cell in enumerate(cells):
            classes = set(cell.get("class", []))
            label_text = re.sub(r"\s+", " ", cell.get_text(" ", strip=True)).casefold()
            found = next(
                (
                    item for item in mapping
                    if item[0] in classes or label_text in item[4]
                ),
                None,
            )
            if found:
                definition = found
                label_index = index
                break
        if not definition:
            continue

        label_class, value_class, prize_name, number_length, _aliases = definition
        value_cell = row.find("td", class_=value_class)
        numbers = _fixed_length_numbers(value_cell, number_length) if isinstance(value_cell, Tag) else []
        if not numbers:
            for candidate in cells[label_index + 1:]:
                numbers = _fixed_length_numbers(candidate, number_length)
                if numbers:
                    break
        if numbers:
            parsed[prize_name] = numbers

    # Fallback for legacy pages where label and value cells are not siblings.
    for label_class, value_class, prize_name, number_length, _aliases in mapping:
        if parsed.get(prize_name):
            continue
        label = scope.find("td", class_=label_class)
        value = scope.find("td", class_=value_class)
        if isinstance(label, Tag) and isinstance(value, Tag):
            numbers = _fixed_length_numbers(value, number_length)
            if numbers:
                parsed[prize_name] = numbers

    order = [item[2] for item in mapping]
    return [
        PrizeRow(province, "mien-bac", prize, tuple(parsed[prize]))
        for prize in order
        if parsed.get(prize)
    ]



def _result_tables(soup: BeautifulSoup, region: str) -> list[Tag]:
    """Find only province tables inside the requested region's primary result block.

    Minh Ngoc daily pages also contain province widgets/navigation outside the
    current result block. Scanning the whole document can therefore attach
    other provinces' numbers to the requested draw date.
    """
    wrapper_class = {
        "mien-nam": "bkqmiennam",
        "mien-trung": "bkqmientrung",
    }.get(region)
    scope: Tag | BeautifulSoup = soup
    if wrapper_class:
        wrapper = soup.find("table", class_=wrapper_class)
        if isinstance(wrapper, Tag):
            scope = wrapper

    prize_classes = (
        "giai8", "giai7", "giai6", "giai5", "giai4",
        "giai3", "giai2", "giai1", "giaidb",
    )
    tables: list[Tag] = []
    for table in scope.find_all("table"):
        if not isinstance(table, Tag):
            continue
        province_cell = table.find("td", class_="tinh")
        if not isinstance(province_cell, Tag):
            continue
        # Ignore wrapper tables that merely contain a nested province table.
        if province_cell.find_parent("table") is not table:
            continue
        direct_prize = False
        for cls in prize_classes:
            cell = table.find("td", class_=cls)
            if isinstance(cell, Tag) and cell.find_parent("table") is table:
                direct_prize = True
                break
        if direct_prize:
            tables.append(table)
    return tables


def parse_mien_nam_trung(html: bytes | str, region: str) -> list[PrizeRow]:
    if region not in {"mien-nam", "mien-trung"}:
        raise ValueError(f"Unsupported region: {region}")
    soup = BeautifulSoup(html, "html.parser")
    prize_classes = (
        ("giai8", "Giải tám"), ("giai7", "Giải bảy"), ("giai6", "Giải sáu"),
        ("giai5", "Giải năm"), ("giai4", "Giải tư"), ("giai3", "Giải ba"),
        ("giai2", "Giải nhì"), ("giai1", "Giải nhất"), ("giaidb", "Giải Đặc Biệt"),
    )
    rows: list[PrizeRow] = []
    for table in _result_tables(soup, region):
        province_cell = table.find("td", class_="tinh")
        if not isinstance(province_cell, Tag):
            continue
        province = province_cell.get_text(" ", strip=True)
        for prize_class, prize_name in prize_classes:
            cell = table.find("td", class_=prize_class)
            if not isinstance(cell, Tag):
                continue
            numbers = _cell_numbers(cell)
            if numbers:
                rows.append(PrizeRow(province, region, prize_name, tuple(numbers)))
    return rows


def parse_html(
    html: bytes | str,
    region: str,
    target_date: date | None = None,
) -> list[PrizeRow]:
    if region == "mien-bac":
        return parse_mien_bac(html, target_date)
    if region in {"mien-nam", "mien-trung"}:
        rows = parse_mien_nam_trung(html, region)
        if target_date is None:
            return rows
        expected = EXPECTED_PROVINCES_BY_WEEKDAY[region][target_date.weekday()]
        filtered = [row for row in rows if row.province in expected]

        # The daily page can contain additional historical/widgets for a
        # province that also draws on the selected weekday. The current draw
        # appears first in document order, so retain only the first row for
        # each province/prize pair. Without this guard, numbers from an older
        # widget can be appended to the current draw.
        deduped: list[PrizeRow] = []
        seen: set[tuple[str, str]] = set()
        for row in filtered:
            key = (row.province, row.prize)
            if key in seen:
                continue
            seen.add(key)
            deduped.append(row)
        return deduped
    raise ValueError(f"Unsupported region: {region}")
