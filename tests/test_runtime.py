from __future__ import annotations

import unittest
from unittest.mock import patch

import aiohttp
from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer

from siwc_gateway.runtime import GatewayRuntime
from siwc_gateway.server import USAGE_SETTINGS_URL, create_app


class FakeAuth:
    def __init__(self, session: aiohttp.ClientSession) -> None:
        self.session = session

    def status(self) -> dict[str, object]:
        return {
            "signed_in": True,
            "email": "user@example.com",
            "plan_usage_enabled": True,
            "expires_at": 123456789.0,
        }

    async def get_access_token(self) -> str:
        return "test-token"


class RuntimeTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self) -> None:
        self.session = aiohttp.ClientSession()
        self.auth = FakeAuth(self.session)
        upstream = web.Application()

        async def models(request: web.Request) -> web.Response:
            return web.json_response(
                {
                    "models": [
                        {
                            "slug": "visible-one",
                            "display_name": "Visible One",
                            "visibility": "list",
                        },
                        {"slug": "hidden", "visibility": "hidden"},
                        {
                            "slug": "visible-two",
                            "display_name": "Visible Two",
                            "visibility": "list",
                        },
                    ]
                }
            )

        upstream.router.add_get("/v1/models", models)
        self.upstream_client = TestClient(TestServer(upstream))
        await self.upstream_client.start_server()
        upstream_base = (
            f"http://127.0.0.1:{self.upstream_client.server.port}/v1"
        )
        self.gateway_client = TestClient(
            TestServer(create_app(self.auth, upstream_base=upstream_base))
        )
        await self.gateway_client.start_server()
        self.runtime = GatewayRuntime(
            self.session,
            self.auth,
            f"http://127.0.0.1:{self.gateway_client.server.port}",
        )

    async def asyncTearDown(self) -> None:
        await self.gateway_client.close()
        await self.upstream_client.close()
        await self.session.close()

    async def test_status_and_usage_do_not_invent_quota(self) -> None:
        status = self.runtime.status()
        self.assertTrue(status["signed_in"])
        self.assertTrue(status["plan_usage_enabled"])
        self.assertFalse(status["quota_usage_available"])
        self.assertEqual(status["usage_url"], USAGE_SETTINGS_URL)
        usage = self.runtime.usage()
        self.assertFalse(usage["quota_usage_available"])
        self.assertIn("ChatGPT Settings > Usage", usage["message"])

    async def test_list_models_filters_hidden_entries(self) -> None:
        result = await self.runtime.list_models()
        self.assertEqual(result["count"], 2)
        self.assertEqual(
            result["models"],
            [
                {"slug": "visible-one", "display_name": "Visible One"},
                {"slug": "visible-two", "display_name": "Visible Two"},
            ],
        )

    async def test_login_returns_only_the_local_url(self) -> None:
        with patch("siwc_gateway.runtime.webbrowser.open", return_value=True) as opened:
            result = self.runtime.login(new_registration=True)
        self.assertTrue(result["browser_opened"])
        self.assertTrue(result["login_url"].endswith("/login?new=1"))
        self.assertNotIn("auth.openai.com", result["login_url"])
        opened.assert_called_once_with(result["login_url"])

    async def test_usage_http_route(self) -> None:
        response = await self.gateway_client.get("/usage")
        self.assertEqual(response.status, 200)
        payload = await response.json()
        self.assertEqual(payload["usage_url"], USAGE_SETTINGS_URL)
        self.assertFalse(payload["quota_usage_available"])


if __name__ == "__main__":
    unittest.main()
