import json
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch

from app import core, server


def YAHOO_PAYLOAD(stamps=None, opens=None, highs=None, lows=None, closes=None, volumes=None, meta=None):
    """构造一份 Yahoo chart 响应，便于各用例复用。"""
    stamps = [1700000000, 1700000300, 1700000600, 1700000900] if stamps is None else stamps
    opens = [100.0, 101.0, 102.0, 103.0] if opens is None else opens
    highs = [101.5, 102.5, 103.5, 104.5] if highs is None else highs
    lows = [99.5, 100.5, 101.5, 102.5] if lows is None else lows
    closes = [101.0, 102.0, 103.0, 104.0] if closes is None else closes
    volumes = [1000, 2000, 3000, 4000] if volumes is None else volumes
    return {
        "chart": {
            "result": [{
                "meta": {
                    "currency": "USD",
                    "fullExchangeName": "NasdaqGS",
                    "exchangeTimezoneName": "America/New_York",
                    "regularMarketPrice": 104.0,
                    "chartPreviousClose": 99.0,
                    **(meta or {}),
                },
                "timestamp": stamps,
                "indicators": {"quote": [{
                    "open": opens, "high": highs, "low": lows,
                    "close": closes, "volume": volumes,
                }]},
            }],
            "error": None,
        }
    }


class KlineParseTests(unittest.TestCase):
    def setUp(self):
        core.clear_kline_cache()

    def test_parse_ohlcv_normal(self):
        data = core.parse_kline(YAHOO_PAYLOAD(), "AAPL", "5m", "1d")
        self.assertEqual(data["symbol"], "AAPL")
        self.assertEqual(data["interval"], "5m")
        self.assertEqual(data["range"], "1d")
        self.assertEqual(data["currency"], "USD")
        self.assertEqual(data["exchange"], "NasdaqGS")
        self.assertEqual(data["timezone"], "America/New_York")
        self.assertEqual(data["count"], 4)
        self.assertEqual(data["skipped"], 0)
        self.assertEqual(len(data["candles"]), 4)
        self.assertEqual(data["market_price"], 104.0)
        self.assertEqual(data["previous_close"], 99.0)
        self.assertIn("非逐笔实时行情", data["note"])
        for candle in data["candles"]:
            self.assertEqual(set(candle), {"t", "time", "open", "high", "low", "close", "volume"})
            self.assertIsInstance(candle["t"], int)
            self.assertIsInstance(candle["volume"], int)
            self.assertIsInstance(candle["time"], str)
            self.assertIn("T", candle["time"])
        self.assertEqual([c["t"] for c in data["candles"]], sorted(c["t"] for c in data["candles"]))
        self.assertEqual(data["candles"][0]["open"], 100.0)
        self.assertEqual(data["candles"][-1]["close"], 104.0)
        self.assertEqual(data["candles"][0]["volume"], 1000)

    def test_parse_rounds_prices_to_four_decimals(self):
        payload = YAHOO_PAYLOAD(
            stamps=[1700000000],
            opens=[100.123456789],
            highs=[101.987654321],
            lows=[99.000012345],
            closes=[100.555555555],
            volumes=[1234.9],
        )
        candle = core.parse_kline(payload, "AAPL", "5m", "1d")["candles"][0]
        self.assertEqual(candle["open"], 100.1235)
        self.assertEqual(candle["high"], 101.9877)
        self.assertEqual(candle["low"], 99.0)
        self.assertEqual(candle["close"], 100.5556)
        self.assertEqual(candle["volume"], 1234)

    def test_parse_sorts_candles_by_time(self):
        payload = YAHOO_PAYLOAD(
            stamps=[1700000900, 1700000000, 1700000600],
            opens=[103.0, 100.0, 102.0],
            highs=[104.5, 101.5, 103.5],
            lows=[102.5, 99.5, 101.5],
            closes=[104.0, 101.0, 103.0],
            volumes=[4000, 1000, 3000],
        )
        data = core.parse_kline(payload, "AAPL", "5m", "1d")
        self.assertEqual([c["t"] for c in data["candles"]], [1700000000, 1700000600, 1700000900])
        self.assertEqual([c["close"] for c in data["candles"]], [101.0, 103.0, 104.0])

    def test_parse_skips_dirty_rows(self):
        payload = YAHOO_PAYLOAD(
            stamps=[1700000000, 1700000300, 1700000600, 1700000900, 1700001200, "bad-stamp"],
            opens=[100.0, None, 102.0, 103.0, 104.0, 105.0],
            highs=[101.5, 102.5, 100.0, 104.5, 105.5, 106.5],
            lows=[99.5, 100.5, 101.5, 102.5, 103.5, 104.5],
            closes=[101.0, 102.0, 103.0, 110.0, 104.5, 105.5],
            volumes=[1000, 2000, 3000, 4000, None, 6000],
        )
        data = core.parse_kline(payload, "AAPL", "5m", "1d")
        # 第 2 根 open 为 None、第 3 根 high<low、第 4 根 close 超出区间、第 6 根 stamp 非数字 -> 跳过
        self.assertEqual(data["skipped"], 4)
        self.assertEqual(data["count"], 2)
        self.assertEqual(len(data["candles"]), 2)
        self.assertEqual([c["t"] for c in data["candles"]], [1700000000, 1700001200])
        # volume 为 None 的那根保留，成交量记 0
        self.assertEqual(data["candles"][1]["volume"], 0)
        self.assertEqual(data["candles"][0]["volume"], 1000)

    def test_parse_skips_non_positive_and_non_finite_prices(self):
        payload = YAHOO_PAYLOAD(
            stamps=[1700000000, 1700000300, 1700000600],
            opens=[100.0, 0.0, 102.0],
            highs=[101.5, 102.5, float("nan")],
            lows=[99.5, 100.5, 101.5],
            closes=[101.0, 102.0, 103.0],
            volumes=[1000, 2000, 3000],
        )
        data = core.parse_kline(payload, "AAPL", "5m", "1d")
        self.assertEqual(data["skipped"], 2)
        self.assertEqual(data["count"], 1)
        self.assertEqual(data["candles"][0]["t"], 1700000000)

    def test_parse_empty_result_raises(self):
        with self.assertRaisesRegex(ValueError, "没有返回数据"):
            core.parse_kline({"chart": {"result": [], "error": None}}, "AAPL", "5m", "1d")

    def test_parse_chart_error_raises(self):
        payload = {"chart": {"result": None, "error": {"code": "Not Found", "description": "No data found, symbol may be delisted"}}}
        with self.assertRaisesRegex(ValueError, "返回错误"):
            core.parse_kline(payload, "AAPL", "5m", "1d")

    def test_parse_all_candles_empty_raises(self):
        payload = YAHOO_PAYLOAD(
            stamps=[1700000000, 1700000300],
            opens=[None, None],
            highs=[None, None],
            lows=[None, None],
            closes=[None, None],
            volumes=[None, None],
        )
        with self.assertRaisesRegex(ValueError, "没有可用"):
            core.parse_kline(payload, "AAPL", "5m", "1d")

    def test_parse_missing_indicators_raises(self):
        payload = {"chart": {"result": [{"meta": {}, "timestamp": []}], "error": None}}
        with self.assertRaisesRegex(ValueError, "没有可用"):
            core.parse_kline(payload, "AAPL", "5m", "1d")


class KlineArgumentTests(unittest.TestCase):
    def test_constants_shape(self):
        self.assertIsInstance(core.KLINE_INTERVALS, tuple)
        self.assertIsInstance(core.KLINE_RANGES, tuple)
        self.assertIn("5m", core.KLINE_INTERVALS)
        self.assertIn("1d", core.KLINE_RANGES)
        for interval in core.KLINE_INTERVALS:
            self.assertIsInstance(core.KLINE_TTL[interval], int)
        self.assertGreater(core.KLINE_STALE_MAX, 0)

    def test_invalid_symbol_rejected(self):
        with self.assertRaisesRegex(ValueError, "股票代码"):
            core.kline("bad symbol!")

    def test_invalid_interval_rejected(self):
        with self.assertRaisesRegex(ValueError, "时间粒度"):
            core.kline("AAPL", interval="7x")

    def test_invalid_range_rejected(self):
        with self.assertRaisesRegex(ValueError, "时间范围"):
            core.kline("AAPL", interval="5m", rng="2y")

    def test_disallowed_interval_range_combo_rejected(self):
        with self.assertRaisesRegex(ValueError, "1m 粒度下只能选择"):
            core.kline("AAPL", interval="1m", rng="1y")

    def test_arguments_normalized(self):
        with patch.object(core, "get_json", return_value=YAHOO_PAYLOAD()) as fake:
            data = core.kline(" aapl ", interval="5M", rng="1D")
        self.assertEqual(data["symbol"], "AAPL")
        self.assertEqual(data["interval"], "5m")
        self.assertEqual(data["range"], "1d")
        self.assertEqual(fake.call_count, 1)
        self.assertIn("interval=5m", fake.call_args[0][0])
        self.assertIn("range=1d", fake.call_args[0][0])
        self.assertEqual(fake.call_args[1]["timeout"], 15)


class KlineCacheTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.patcher = patch.object(core, "HOME", Path(self.tmp.name))
        self.patcher.start()
        core.initialize()
        self.gap = patch.object(core, "KLINE_MIN_GAP", 0.0)
        self.gap.start()
        core.clear_kline_cache()

    def tearDown(self):
        core.clear_kline_cache()
        self.gap.stop()
        self.patcher.stop()
        self.tmp.cleanup()

    def test_cache_hit_avoids_second_request(self):
        with patch.object(core, "get_json", return_value=YAHOO_PAYLOAD()) as fake:
            first = core.kline("AAPL")
            second = core.kline("AAPL")
        self.assertEqual(fake.call_count, 1)
        self.assertFalse(first["cache"]["hit"])
        self.assertTrue(second["cache"]["hit"])
        self.assertGreaterEqual(second["cache"]["age"], 0)
        self.assertEqual(second["cache"]["ttl"], core.KLINE_TTL["5m"])
        self.assertEqual(second["cache"]["fetched_at"], first["cache"]["fetched_at"])
        self.assertEqual(second["count"], first["count"])

    def test_cache_expires_after_ttl(self):
        clock = [1000.0]
        with patch.object(core, "_kline_clock", side_effect=lambda: clock[0]):
            with patch.object(core, "get_json", return_value=YAHOO_PAYLOAD()) as fake:
                first = core.kline("AAPL")
                clock[0] = 1000.0 + core.KLINE_TTL["5m"] + 1
                second = core.kline("AAPL")
        self.assertEqual(fake.call_count, 2)
        self.assertFalse(first["cache"]["hit"])
        self.assertFalse(second["cache"]["hit"])

    def test_cache_still_fresh_just_before_ttl(self):
        clock = [1000.0]
        with patch.object(core, "_kline_clock", side_effect=lambda: clock[0]):
            with patch.object(core, "get_json", return_value=YAHOO_PAYLOAD()) as fake:
                core.kline("AAPL")
                clock[0] = 1000.0 + core.KLINE_TTL["5m"] - 1
                second = core.kline("AAPL")
        self.assertEqual(fake.call_count, 1)
        self.assertTrue(second["cache"]["hit"])

    def test_refresh_forces_new_request(self):
        with patch.object(core, "get_json", return_value=YAHOO_PAYLOAD()) as fake:
            core.kline("AAPL")
            refreshed = core.kline("AAPL", refresh=True)
        self.assertEqual(fake.call_count, 2)
        self.assertFalse(refreshed["cache"]["hit"])

    def test_different_keys_are_cached_separately(self):
        with patch.object(core, "get_json", return_value=YAHOO_PAYLOAD()) as fake:
            core.kline("AAPL", "5m", "1d")
            core.kline("MSFT", "5m", "1d")
            core.kline("AAPL", "15m", "1d")
        self.assertEqual(fake.call_count, 3)

    def test_stale_fallback_when_upstream_fails(self):
        clock = [1000.0]
        with patch.object(core, "_kline_clock", side_effect=lambda: clock[0]):
            with patch.object(core, "get_json", return_value=YAHOO_PAYLOAD()):
                core.kline("AAPL")
            clock[0] = 1000.0 + core.KLINE_TTL["5m"] + 5
            with patch.object(core, "get_json", side_effect=urllib.error.URLError("boom")):
                stale = core.kline("AAPL")
        self.assertTrue(stale["stale"])
        self.assertIn("warning", stale)
        self.assertIn("缓存", stale["warning"])
        self.assertTrue(stale["cache"]["hit"])
        self.assertEqual(len(stale["candles"]), 4)
        self.assertEqual(stale["count"], 4)

    def test_stale_fallback_expires_after_stale_max(self):
        clock = [1000.0]
        with patch.object(core, "_kline_clock", side_effect=lambda: clock[0]):
            with patch.object(core, "get_json", return_value=YAHOO_PAYLOAD()):
                core.kline("AAPL")
            clock[0] = 1000.0 + core.KLINE_STALE_MAX + 1
            with patch.object(core, "get_json", side_effect=OSError("down")):
                # 上游失败统一包装成 KlineUpstreamError，路由据此返回 502 而不是 400。
                with self.assertRaises(core.KlineUpstreamError):
                    core.kline("AAPL")

    def test_upstream_failure_without_cache_raises(self):
        core.clear_kline_cache()
        with patch.object(core, "get_json", side_effect=urllib.error.URLError("offline")):
            with self.assertRaises(core.KlineUpstreamError) as caught:
                core.kline("AAPL")
        self.assertIsInstance(caught.exception.original, urllib.error.URLError)

    def test_cache_is_bounded(self):
        core.clear_kline_cache()
        with patch.object(core, "get_json", return_value=YAHOO_PAYLOAD()):
            for index in range(140):
                core.kline("S%d" % index, "5m", "1d")
        self.assertLessEqual(len(core.KLINE_CACHE), 128)


class KlineHttpTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.patcher = patch.object(core, "HOME", Path(self.tmp.name))
        self.patcher.start()
        core.initialize()
        self.gap = patch.object(core, "KLINE_MIN_GAP", 0.0)
        self.gap.start()
        core.clear_kline_cache()
        self.http = ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
        self.thread = threading.Thread(target=self.http.serve_forever, daemon=True)
        self.thread.start()
        self.url = "http://127.0.0.1:" + str(self.http.server_port)

    def tearDown(self):
        self.http.shutdown()
        self.http.server_close()
        self.thread.join()
        core.clear_kline_cache()
        self.gap.stop()
        self.patcher.stop()
        self.tmp.cleanup()

    def get(self, path):
        return urllib.request.urlopen(self.url + path)

    def test_kline_route_returns_json(self):
        expected = {"symbol": "AAPL", "interval": "5m", "range": "1d", "candles": [], "count": 0}
        with patch.object(core, "kline", return_value=expected) as fake:
            with self.get("/api/kline?symbol=AAPL&interval=5m&range=1d") as response:
                self.assertEqual(response.status, 200)
                body = json.load(response)
        self.assertEqual(body, expected)
        self.assertEqual(fake.call_args[0][:3], ("AAPL", "5m", "1d"))
        self.assertFalse(fake.call_args[1]["refresh"])

    def test_kline_route_passes_refresh_flag(self):
        with patch.object(core, "kline", return_value={"symbol": "AAPL"}) as fake:
            with self.get("/api/kline?symbol=AAPL&refresh=1") as response:
                self.assertEqual(response.status, 200)
                json.load(response)
        self.assertTrue(fake.call_args[1]["refresh"])

    def test_kline_route_maps_value_error_to_400(self):
        with patch.object(core, "kline", side_effect=ValueError("股票代码格式不正确")):
            with self.assertRaises(urllib.error.HTTPError) as result:
                self.get("/api/kline?symbol=AAPL")
        self.assertEqual(result.exception.code, 400)
        body = json.loads(result.exception.read().decode())
        self.assertIn("error", body)
        self.assertIn("股票代码", body["error"])

    def test_kline_route_rejects_bad_interval(self):
        # 不 patch core.kline：真实参数校验必须把 7x 挡在 400。
        with self.assertRaises(urllib.error.HTTPError) as result:
            self.get("/api/kline?symbol=AAPL&interval=7x")
        self.assertEqual(result.exception.code, 400)
        body = json.loads(result.exception.read().decode())
        self.assertIn("时间粒度", body["error"])

    def test_kline_route_rejects_bad_symbol(self):
        with self.assertRaises(urllib.error.HTTPError) as result:
            self.get("/api/kline?symbol=bad%20symbol!")
        self.assertEqual(result.exception.code, 400)
        self.assertIn("error", json.loads(result.exception.read().decode()))

    def test_kline_route_maps_upstream_failure_to_502(self):
        # 上游失败在 core.kline 里已包装成 KlineUpstreamError，路由据此返回 502。
        with patch.object(core, "kline", side_effect=core.KlineUpstreamError("连接失败，请检查网络、代理和证书")):
            with self.assertRaises(urllib.error.HTTPError) as result:
                self.get("/api/kline?symbol=AAPL")
        self.assertEqual(result.exception.code, 502)
        self.assertIn("error", json.loads(result.exception.read().decode()))

    def test_kline_route_maps_http_500_to_502(self):
        # 上游 Yahoo 返回 HTTP 500：本地服务不崩，转成 502 + 可读错误。
        upstream = urllib.error.HTTPError(
            "https://query1.finance.yahoo.com/v8/finance/chart/AAPL", 500,
            "Internal Server Error", {}, None)
        with patch.object(core, "get_json", side_effect=upstream):
            with self.assertRaises(urllib.error.HTTPError) as result:
                self.get("/api/kline?symbol=AAPL&interval=5m&range=1d")
        self.assertEqual(result.exception.code, 502)
        body = json.loads(result.exception.read().decode())
        self.assertIn("HTTP 500", body["error"])

    def test_kline_route_serves_mocked_yahoo_payload(self):
        # 端到端：mock 掉上游，走真实 core.kline + 缓存 + 路由。
        with patch.object(core, "get_json", return_value=YAHOO_PAYLOAD()) as fake:
            with self.get("/api/kline?symbol=AAPL&interval=5m&range=1d") as response:
                self.assertEqual(response.status, 200)
                body = json.load(response)
            with self.get("/api/kline?symbol=AAPL&interval=5m&range=1d") as response:
                cached = json.load(response)
        self.assertEqual(fake.call_count, 1)  # 第二次命中缓存
        self.assertEqual(body["symbol"], "AAPL")
        self.assertEqual(body["count"], 4)
        self.assertFalse(body["cache"]["hit"])
        self.assertTrue(cached["cache"]["hit"])
        self.assertEqual(set(body["candles"][0]),
                         {"t", "time", "open", "high", "low", "close", "volume"})


if __name__ == "__main__":
    unittest.main()
