from __future__ import annotations

import datetime as dt
import logging
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

import requests


logger = logging.getLogger(__name__)

SINA_AU9999_URL = "https://hq.sinajs.cn/list=gds_AU9999"
SGE_AU9999_DAILY_URL = "https://www.sge.com.cn/graph/Dailyhq?instid=Au99.99"
SINA_HEADERS = {
    "Referer": "https://finance.sina.com.cn/",
    "User-Agent": "Mozilla/5.0",
}
SGE_HEADERS = {"User-Agent": "Mozilla/5.0"}


@dataclass(frozen=True, slots=True)
class DomesticGoldQuote:
    price: float
    change_percent: float
    as_of: str
    source: str


def _change_percent(current: float, previous: float) -> float:
    return ((current - previous) / previous) * 100


def parse_sina_au9999(payload: str) -> DomesticGoldQuote | None:
    marker = 'var hq_str_gds_AU9999="'
    start = payload.find(marker)
    if start < 0:
        return None
    start += len(marker)
    end = payload.find('";', start)
    if end < 0:
        return None

    parts = payload[start:end].split(",")
    if len(parts) < 13:
        return None

    try:
        current = float(parts[0])
        previous_close = float(parts[7])
        quoted_at = dt.datetime.strptime(
            f"{parts[12].strip()} {parts[6].strip()}",
            "%Y-%m-%d %H:%M:%S",
        )
    except (TypeError, ValueError):
        return None

    if current <= 0 or previous_close <= 0:
        return None
    return DomesticGoldQuote(
        price=current,
        change_percent=_change_percent(current, previous_close),
        as_of=quoted_at.strftime("%m-%d %H:%M"),
        source="新浪财经 Au99.99 实时行情",
    )


def parse_sge_au9999_daily(payload: object) -> DomesticGoldQuote | None:
    if not isinstance(payload, dict):
        return None
    rows = payload.get("time")
    if not isinstance(rows, list):
        return None

    closes: list[tuple[dt.date, float]] = []
    for row in rows:
        if not isinstance(row, (list, tuple)) or len(row) < 3:
            continue
        try:
            trading_date = dt.datetime.strptime(str(row[0]), "%Y-%m-%d").date()
            close = float(row[2])
        except (TypeError, ValueError):
            continue
        if close > 0:
            closes.append((trading_date, close))

    if len(closes) < 2:
        return None
    closes.sort(key=lambda item: item[0])
    latest_date, latest_close = closes[-1]
    _, previous_close = closes[-2]
    return DomesticGoldQuote(
        price=latest_close,
        change_percent=_change_percent(latest_close, previous_close),
        as_of=f"{latest_date:%m-%d} 收盘",
        source="上海黄金交易所 Au99.99 日线",
    )


HttpGet = Callable[..., Any]


def get_domestic_gold_data(http_get: HttpGet | None = None) -> DomesticGoldQuote | None:
    get = http_get or requests.get
    try:
        response = get(
            SINA_AU9999_URL,
            headers=SINA_HEADERS,
            timeout=5,
        )
        response.raise_for_status()
        quote = parse_sina_au9999(response.text)
        if quote is not None:
            return quote
        logger.warning("新浪 Au99.99 行情无有效数据，尝试上金所官方日线")
    except requests.RequestException as error:
        logger.warning("新浪 Au99.99 行情请求失败，尝试上金所官方日线: %s", error)

    try:
        response = get(
            SGE_AU9999_DAILY_URL,
            headers=SGE_HEADERS,
            timeout=8,
        )
        response.raise_for_status()
        quote = parse_sge_au9999_daily(response.json())
        if quote is not None:
            return quote
        logger.error("上金所 Au99.99 日线无有效数据")
    except (requests.RequestException, ValueError) as error:
        logger.error("上金所 Au99.99 日线请求失败: %s", error)
    return None
