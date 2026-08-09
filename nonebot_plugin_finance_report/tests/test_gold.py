from __future__ import annotations

import sys
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import requests


sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from gold import (  # noqa: E402
    SGE_AU9999_DAILY_URL,
    SINA_AU9999_URL,
    get_domestic_gold_data,
    parse_sge_au9999_daily,
    parse_sina_au9999,
)


SINA_RESPONSE = (
    'var hq_str_gds_AU9999="931.50,0,930.50,931.90,935.00,906.01,'
    '10:30:07,904.92,906.01,226426,105.00,1.00,2026-08-06,沪金99";'
)
SGE_RESPONSE = {
    "time": [
        ["2026-08-04", 885.0, 884.22, 876.0, 885.0],
        ["2026-08-05", 885.99, 904.92, 883.1, 907.49],
    ]
}


class GoldParserTests(unittest.TestCase):
    def test_parses_sina_realtime_au9999(self) -> None:
        quote = parse_sina_au9999(SINA_RESPONSE)

        self.assertIsNotNone(quote)
        assert quote is not None
        self.assertEqual(quote.price, 931.50)
        self.assertAlmostEqual(
            quote.change_percent,
            ((931.50 - 904.92) / 904.92) * 100,
        )
        self.assertEqual(quote.as_of, "08-06 10:30")
        self.assertIn("实时", quote.source)

    def test_rejects_zero_or_malformed_realtime_prices(self) -> None:
        self.assertIsNone(parse_sina_au9999("not a quote"))
        self.assertIsNone(parse_sina_au9999(SINA_RESPONSE.replace("931.50", "0", 1)))

    def test_parses_official_sge_daily_fallback(self) -> None:
        quote = parse_sge_au9999_daily(SGE_RESPONSE)

        self.assertIsNotNone(quote)
        assert quote is not None
        self.assertEqual(quote.price, 904.92)
        self.assertAlmostEqual(
            quote.change_percent,
            ((904.92 - 884.22) / 884.22) * 100,
        )
        self.assertEqual(quote.as_of, "08-05 收盘")
        self.assertIn("上海黄金交易所", quote.source)


class GoldSourceTests(unittest.TestCase):
    @staticmethod
    def _response(*, text: str = "", payload: object = None) -> Mock:
        response = Mock()
        response.text = text
        response.json.return_value = payload
        response.raise_for_status.return_value = None
        return response

    def test_realtime_source_does_not_call_fallback(self) -> None:
        get = Mock(return_value=self._response(text=SINA_RESPONSE))

        quote = get_domestic_gold_data(get)

        self.assertIsNotNone(quote)
        self.assertEqual(get.call_count, 1)
        self.assertEqual(get.call_args.args[0], SINA_AU9999_URL)

    def test_invalid_realtime_data_falls_back_to_official_daily(self) -> None:
        get = Mock(
            side_effect=[
                self._response(text="invalid"),
                self._response(payload=SGE_RESPONSE),
            ]
        )

        with patch("gold.logger.warning"):
            quote = get_domestic_gold_data(get)

        self.assertIsNotNone(quote)
        assert quote is not None
        self.assertEqual(quote.price, 904.92)
        self.assertEqual(get.call_count, 2)
        self.assertEqual(get.call_args.args[0], SGE_AU9999_DAILY_URL)

    def test_returns_none_when_both_sources_are_unavailable(self) -> None:
        get = Mock(side_effect=requests.ConnectionError("offline"))

        with patch("gold.logger.warning"), patch("gold.logger.error"):
            quote = get_domestic_gold_data(get)

        self.assertIsNone(quote)
        self.assertEqual(get.call_count, 2)


if __name__ == "__main__":
    unittest.main()
