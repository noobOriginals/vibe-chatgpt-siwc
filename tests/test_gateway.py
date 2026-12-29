from __future__ import annotations

import json
import stat
import tempfile
import time
import unittest
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import aiohttp
import jwt
from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer
from cryptography.hazmat.primitives.asymmetric import rsa

from siwc_gateway.auth import (
    API_RESOURCE,
    PLAN_SCOPE,
    REQUEST_SCOPES,
    SignInRequired,
    SiwcAuth,
)
from siwc_gateway.server import create_app, sanitize_responses_payload
from siwc_gateway.store import CredentialStore


class SanitizationTests(unittest.TestCase):
    def test_vibe_fields_are_removed_and_system_messages_become_instructions(self) -> None:
        payload = {
            "model": "test-model",
            "input": [
                {"role": "system", "content": "Be concise"},
                {"role": "user", "content": "Hello"},
            ],
            "temperature": 0.2,
            "top_p": 0.9,
            "max_output_tokens": 100,
            "metadata": {"private": True},
        }
        result = sanitize_responses_payload(payload)
        self.assertEqual(result["instructions"], "Be concise")
        self.assertEqual(result["input"], [{"role": "user", "content": "Hello"}])
        self.assertFalse(result["store"])
        self.assertTrue(result["stream"])
        for field in ("temperature", "top_p", "max_output_tokens", "metadata"):
            self.assertNotIn(field, result)


class StoreTests(unittest.TestCase):
    def test_host_id_is_stable_and_credentials_are_owner_only(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            store = CredentialStore(Path(directory) / "credentials.json")
            first = store.host_id()
            second = store.host_id()
            self.assertEqual(first, second)
            store.save({"access_token": "test", "host_id": first})
            self.assertEqual(stat.S_IMODE(store.path.stat().st_mode), 0o600)


class FakeAuth:
    def __init__(self, session: aiohttp.ClientSession, token: str = "test-token") -> None:
        self.session = session
        self.token = token

    def status(self) -> dict[str, object]:
        return {"signed_in": True, "plan_usage_enabled": True}

    async def get_access_token(self) -> str:
        return self.token


class FailingAuth(FakeAuth):
    async def get_access_token(self) -> str:
        raise SignInRequired()


class ProxyTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self) -> None:
        self.session = aiohttp.ClientSession()
        self.upstream_payloads = []
        self.upstream_authorization = []

        upstream = web.Application()

        async def models(request: web.Request) -> web.Response:
            self.upstream_authorization.append(request.headers.get("Authorization"))
            return web.json_response({"models": [{"slug": "test-model", "visibility": "list"}]})

        async def responses(request: web.Request) -> web.Response:
            self.upstream_authorization.append(request.headers.get("Authorization"))
            self.upstream_payloads.append(await request.json())
            body = (
                b'data: {"type":"response.output_text.delta","delta":"hello"}\n\n'
                b'data: {"type":"response.completed"}\n\n'
            )
            return web.Response(body=body, content_type="text/event-stream")

        upstream.router.add_get("/v1/models", models)
        upstream.router.add_post("/v1/responses", responses)
        self.upstream_client = TestClient(TestServer(upstream))
        await self.upstream_client.start_server()
        upstream_base = f"http://127.0.0.1:{self.upstream_client.server.port}/v1"
        self.gateway_client = TestClient(
            TestServer(create_app(FakeAuth(self.session), upstream_base=upstream_base))
        )
        await self.gateway_client.start_server()

    async def asyncTearDown(self) -> None:
        await self.gateway_client.close()
        await self.upstream_client.close()
        await self.session.close()

    async def test_models_uses_gateway_token_not_client_header(self) -> None:
        response = await self.gateway_client.get(
            "/v1/models", headers={"Authorization": "Bearer client-token"}
        )
        self.assertEqual(response.status, 200)
        self.assertEqual(self.upstream_authorization[-1], "Bearer test-token")

    async def test_responses_streams_and_sanitizes_payload(self) -> None:
        response = await self.gateway_client.post(
            "/v1/responses",
            json={
                "model": "test-model",
                "input": [{"role": "system", "content": "Be concise"}],
                "temperature": 0.2,
                "store": True,
                "stream": False,
            },
        )
        self.assertEqual(response.status, 200)
        self.assertEqual(response.content_type, "text/event-stream")
        text = await response.text()
        self.assertIn("response.output_text.delta", text)
        payload = self.upstream_payloads[-1]
        self.assertEqual(payload["instructions"], "Be concise")
        self.assertFalse(payload["store"])
        self.assertTrue(payload["stream"])
        self.assertNotIn("temperature", payload)
        self.assertEqual(self.upstream_authorization[-1], "Bearer test-token")

    async def test_missing_sign_in_returns_401(self) -> None:
        app = create_app(FailingAuth(self.session), upstream_base="http://127.0.0.1:1/v1")
        client = TestClient(TestServer(app))
        await client.start_server()
        try:
            response = await client.get("/v1/models")
            self.assertEqual(response.status, 401)
            self.assertEqual((await response.json())["error"], "sign_in_required")
        finally:
            await client.close()


class OAuthFlowTests(unittest.IsolatedAsyncioTestCase):
    async def test_registration_code_exchange_and_refresh(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            store = CredentialStore(Path(directory) / "credentials.json")
            private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
            public_jwk = json.loads(jwt.algorithms.RSAAlgorithm.to_jwk(private_key.public_key()))
            public_jwk.update({"kid": "test-key", "alg": "RS256", "use": "sig"})
            nonce_holder = {"nonce": ""}
            token_requests = []

            oauth = web.Application()

            async def token(request: web.Request) -> web.Response:
                data = await request.post()
                token_requests.append(dict(data))
                if data.get("grant_type") == "authorization_code":
                    now = int(time.time())
                    id_token = jwt.encode(
                        {
                            "iss": "https://auth.example",
                            "aud": "oaiapp_test",
                            "sub": "user-subject",
                            "email": "user@example.com",
                            "iat": now,
                            "exp": now + 3600,
                            "nonce": nonce_holder["nonce"],
                        },
                        private_key,
                        algorithm="RS256",
                        headers={"kid": "test-key"},
                    )
                    return web.json_response(
                        {
                            "access_token": "access-one",
                            "refresh_token": "refresh-one",
                            "id_token": id_token,
                            "token_type": "Bearer",
                            "expires_in": 3600,
                            "scope": REQUEST_SCOPES,
                        }
                    )
                return web.json_response(
                    {
                        "access_token": "access-two",
                        "refresh_token": "refresh-two",
                        "token_type": "Bearer",
                        "expires_in": 3600,
                        "scope": REQUEST_SCOPES,
                    }
                )

            oauth.router.add_post("/token", token)
            oauth_client = TestClient(TestServer(oauth))
            await oauth_client.start_server()
            discovery = {
                "issuer": "https://auth.example",
                "authorization_endpoint": "https://auth.example/authorize",
                "token_endpoint": str(oauth_client.make_url("/token")),
                "jwks_uri": "https://auth.example/jwks",
            }
            try:
                async with aiohttp.ClientSession() as session:
                    auth = SiwcAuth(
                        store,
                        session,
                        discovery=discovery,
                        jwks=[public_jwk],
                    )
                    url = await auth.authorization_url(new_registration=True)
                    parameters = parse_qs(urlsplit(url).query)
                    nonce_holder["nonce"] = parameters["nonce"][0]
                    summary = await auth.handle_callback(
                        {
                            "state": parameters["state"][0],
                            "code": "test-code",
                            "client_id": "oaiapp_test",
                        }
                    )
                    self.assertTrue(summary["plan_usage_enabled"])
                    record = store.load()
                    self.assertEqual(record["client_id"], "oaiapp_test")
                    self.assertEqual(record["access_token"], "access-one")
                    self.assertEqual(record["ext_agent_host_id"], record["host_id"])
                    self.assertEqual(token_requests[0]["resource"], API_RESOURCE)
                    self.assertNotIn("client_secret", token_requests[0])

                    record["expires_at"] = 0
                    store.save(record)
                    self.assertEqual(await auth.get_access_token(), "access-two")
                    self.assertEqual(store.load()["refresh_token"], "refresh-two")
                    self.assertEqual(token_requests[1]["grant_type"], "refresh_token")
                    self.assertNotIn("scope", token_requests[1])
            finally:
                await oauth_client.close()


if __name__ == "__main__":
    unittest.main()
