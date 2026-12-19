"""
Unit tests for proxy master switch (PROXIES_ENABLED) and per-proxy disable list (DISABLED_PROXIES)
"""

import json
import unittest
from unittest.mock import AsyncMock, MagicMock, patch

from app.config.config import Settings, _parse_db_value
from app.service.client.api_client import GeminiApiClient, OpenaiApiClient, select_proxy


class TestProxySwitchLogic(unittest.IsolatedAsyncioTestCase):
    def test_master_switch_disabled_returns_none(self):
        with patch("app.service.client.api_client.settings") as mock_settings:
            mock_settings.PROXIES_ENABLED = False
            mock_settings.PROXIES = ["http://127.0.0.1:7890", "socks5://127.0.0.1:1080"]
            mock_settings.DISABLED_PROXIES = []
            mock_settings.PROXIES_USE_CONSISTENCY_HASH_BY_API_KEY = True

            self.assertIsNone(select_proxy("AIzaTestKey"))

    def test_disabled_proxies_filtered_out_with_consistent_hash(self):
        p1 = "http://127.0.0.1:7890"
        p2 = "http://127.0.0.1:7891"
        p3 = "socks5://127.0.0.1:1080"

        with patch("app.service.client.api_client.settings") as mock_settings:
            mock_settings.PROXIES_ENABLED = True
            mock_settings.PROXIES = [p1, p2, p3]
            mock_settings.DISABLED_PROXIES = [p1, p3]
            mock_settings.PROXIES_USE_CONSISTENCY_HASH_BY_API_KEY = True

            for key in ["key_a", "key_b", "key_c", "key_d"]:
                self.assertEqual(select_proxy(key), p2)

    def test_disabled_proxies_filtered_out_with_random_choice(self):
        p1 = "http://127.0.0.1:7890"
        p2 = "http://127.0.0.1:7891"

        with patch("app.service.client.api_client.settings") as mock_settings:
            mock_settings.PROXIES_ENABLED = True
            mock_settings.PROXIES = [p1, p2]
            mock_settings.DISABLED_PROXIES = [p1]
            mock_settings.PROXIES_USE_CONSISTENCY_HASH_BY_API_KEY = False

            for _ in range(10):
                self.assertEqual(select_proxy("AIzaTestKey"), p2)

    def test_all_proxies_disabled_falls_back_to_direct(self):
        p1 = "http://127.0.0.1:7890"
        p2 = "socks5://127.0.0.1:1080"

        with patch("app.service.client.api_client.settings") as mock_settings:
            mock_settings.PROXIES_ENABLED = True
            mock_settings.PROXIES = [p1, p2]
            mock_settings.DISABLED_PROXIES = [p1, p2]
            mock_settings.PROXIES_USE_CONSISTENCY_HASH_BY_API_KEY = True

            self.assertIsNone(select_proxy("AIzaTestKey"))

    def test_parse_db_value_for_proxy_switches(self):
        enabled_type = Settings.__annotations__["PROXIES_ENABLED"]
        disabled_type = Settings.__annotations__["DISABLED_PROXIES"]

        self.assertIs(_parse_db_value("PROXIES_ENABLED", "false", enabled_type), False)
        self.assertIs(_parse_db_value("PROXIES_ENABLED", "true", enabled_type), True)

        proxies = ["http://127.0.0.1:7890", "socks5://127.0.0.1:1080"]
        parsed_disabled = _parse_db_value(
            "DISABLED_PROXIES", json.dumps(proxies), disabled_type
        )
        self.assertEqual(parsed_disabled, proxies)

    async def test_clients_pass_selected_proxy_to_httpx(self):
        p1 = "http://127.0.0.1:7890"
        p2 = "http://127.0.0.1:7891"

        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.json.return_value = {"candidates": [{"content": {"parts": [{"text": "ok"}]}}]}

        mock_http_client = MagicMock()
        mock_http_client.post = AsyncMock(return_value=mock_response)
        mock_http_client.__aenter__ = AsyncMock(return_value=mock_http_client)
        mock_http_client.__aexit__ = AsyncMock(return_value=False)

        gemini_client = GeminiApiClient(base_url="https://example.com/v1beta")
        openai_client = OpenaiApiClient(base_url="https://example.com/v1beta")

        with patch("app.service.client.api_client.settings") as mock_settings:
            mock_settings.PROXIES_ENABLED = True
            mock_settings.PROXIES = [p1, p2]
            mock_settings.DISABLED_PROXIES = [p1]
            mock_settings.PROXIES_USE_CONSISTENCY_HASH_BY_API_KEY = True
            mock_settings.CUSTOM_HEADERS = {}

            with patch("httpx.AsyncClient", return_value=mock_http_client) as mock_async_client:
                await gemini_client.generate_content({"contents": []}, "gemini-2.5-flash", "AIzaKey")
                self.assertEqual(mock_async_client.call_args.kwargs["proxy"], p2)

                await openai_client.generate_content({"messages": []}, "AIzaKey")
                self.assertEqual(mock_async_client.call_args.kwargs["proxy"], p2)

            # 关闭总开关后，传入 httpx.AsyncClient 的 proxy 必须为 None
            mock_settings.PROXIES_ENABLED = False
            with patch("httpx.AsyncClient", return_value=mock_http_client) as mock_async_client:
                await gemini_client.generate_content({"contents": []}, "gemini-2.5-flash", "AIzaKey")
                self.assertIsNone(mock_async_client.call_args.kwargs["proxy"])

                await openai_client.generate_content({"messages": []}, "AIzaKey")
                self.assertIsNone(mock_async_client.call_args.kwargs["proxy"])


if __name__ == "__main__":
    unittest.main()
