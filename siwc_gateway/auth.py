from __future__ import annotations

import asyncio
import base64
import hashlib
import secrets
import time
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any
from urllib.parse import urlencode

import aiohttp
import jwt

from .store import CredentialStore

DISCOVERY_URL = "https://auth.openai.com/.well-known/openid-configuration"
API_RESOURCE = "https://api.openai.com/v1"
PLAN_SCOPE = "chatgpt.tokens.use.direct"
REQUEST_SCOPES = "openid profile email offline_access resource.invoke chatgpt.tokens.use.direct"
DYNAMIC_CLIENT_ID = "dynamic_agent_client"


class AuthError(Exception):
    def __init__(self, message: str, status: int = 400, code: str | None = None) -> None:
        super().__init__(message)
        self.status = status
        self.code = code


class SignInRequired(AuthError):
    def __init__(self, message: str = "Sign in with ChatGPT first") -> None:
        super().__init__(message, status=401, code="sign_in_required")


class PlanUsageNotEnabled(AuthError):
    def __init__(self) -> None:
        super().__init__(
            "ChatGPT plan usage was not granted; authorize the plan scope and try again",
            status=403,
            code="plan_usage_not_enabled",
        )


@dataclass(frozen=True)
class PendingAuth:
    state: str
    nonce: str
    verifier: str
    redirect_uri: str
    client_id: str
    host_id: str
    new_registration: bool


class SiwcAuth:
    def __init__(
        self,
        store: CredentialStore,
        session: aiohttp.ClientSession,
        *,
        port: int = 8765,
        agent_name: str = "vibe-siwc-gateway",
        discovery_url: str = DISCOVERY_URL,
        discovery: dict[str, Any] | None = None,
        jwks: list[dict[str, Any]] | None = None,
    ) -> None:
        self.store = store
        self.session = session
        self.port = port
        self.agent_name = agent_name
        self.discovery_url = discovery_url
        self._discovery = discovery
        self._jwks = jwks
        self._pending: dict[str, PendingAuth] = {}
        self._refresh_lock = asyncio.Lock()

    async def _get_json(self, url: str) -> dict[str, Any]:
        try:
            async with self.session.get(url) as response:
                if response.status != 200:
                    raise AuthError(
                        f"OpenAI identity service returned HTTP {response.status}",
                        status=502,
                        code="identity_service_error",
                    )
                payload = await response.json(content_type=None)
        except aiohttp.ClientError as exc:
            raise AuthError(
                "Could not reach the OpenAI identity service",
                status=502,
                code="identity_service_unavailable",
            ) from exc
        if not isinstance(payload, dict):
            raise AuthError(
                "OpenAI identity service returned an invalid response",
                status=502,
                code="identity_service_error",
            )
        return payload

    async def _post_form(self, url: str, data: dict[str, str]) -> dict[str, Any]:
        try:
            async with self.session.post(url, data=data) as response:
                try:
                    payload = await response.json(content_type=None)
                except (ValueError, aiohttp.ContentTypeError):
                    payload = {}
                if response.status != 200:
                    code = payload.get("error") if isinstance(payload, dict) else None
                    raise AuthError(
                        f"OAuth token request failed ({code or response.status})",
                        status=response.status,
                        code=code if isinstance(code, str) else None,
                    )
        except aiohttp.ClientError as exc:
            raise AuthError(
                "Could not reach the OpenAI token endpoint",
                status=502,
                code="token_endpoint_unavailable",
            ) from exc
        if not isinstance(payload, dict):
            raise AuthError(
                "OpenAI token endpoint returned an invalid response",
                status=502,
                code="token_endpoint_error",
            )
        return payload

    async def _discover(self) -> dict[str, Any]:
        if self._discovery is None:
            self._discovery = await self._get_json(self.discovery_url)
        return self._discovery

    async def _jwks_keys(self) -> list[dict[str, Any]]:
        if self._jwks is None:
            discovery = await self._discover()
            payload = await self._get_json(discovery["jwks_uri"])
            keys = payload.get("keys")
            if not isinstance(keys, list):
                raise AuthError(
                    "OpenAI JWKS response did not contain keys",
                    status=502,
                    code="identity_service_error",
                )
            self._jwks = keys
        return self._jwks

    @staticmethod
    def _pkce_challenge(verifier: str) -> str:
        digest = hashlib.sha256(verifier.encode("ascii")).digest()
        return base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")

    async def authorization_url(
        self, *, new_registration: bool = False, port: int | None = None
    ) -> str:
        discovery = await self._discover()
        record = self.store.load()
        host_id = self.store.host_id()
        use_dynamic = new_registration or not record.get("client_id")
        client_id = DYNAMIC_CLIENT_ID if use_dynamic else str(record["client_id"])
        selected_port = self.port if port is None else port
        redirect_uri = f"http://127.0.0.1:{selected_port}/auth/callback"

        state = secrets.token_urlsafe(32)
        nonce = secrets.token_urlsafe(32)
        verifier = secrets.token_urlsafe(64)
        self._pending[state] = PendingAuth(
            state=state,
            nonce=nonce,
            verifier=verifier,
            redirect_uri=redirect_uri,
            client_id=client_id,
            host_id=host_id,
            new_registration=use_dynamic,
        )

        parameters = {
            "client_id": client_id,
            "response_type": "code",
            "redirect_uri": redirect_uri,
            "scope": REQUEST_SCOPES,
            "resource": API_RESOURCE,
            "state": state,
            "nonce": nonce,
            "code_challenge_method": "S256",
            "code_challenge": self._pkce_challenge(verifier),
            "ext_agent_host_id": host_id,
        }
        if use_dynamic:
            parameters["agent_name_hint"] = self.agent_name
        else:
            if record.get("id_token"):
                parameters["id_token_hint"] = str(record["id_token"])
            if record.get("email"):
                parameters["login_hint"] = str(record["email"])

        return f"{discovery['authorization_endpoint']}?{urlencode(parameters)}"

    async def _validate_id_token(
        self, id_token: str, client_id: str, nonce: str | None
    ) -> dict[str, Any]:
        discovery = await self._discover()
        keys = await self._jwks_keys()
        try:
            header = jwt.get_unverified_header(id_token)
        except jwt.PyJWTError as exc:
            raise AuthError("Invalid sign-in identity token", status=401) from exc
        key_id = header.get("kid")
        key_data = next((key for key in keys if key.get("kid") == key_id), None)
        if key_data is None and len(keys) == 1:
            key_data = keys[0]
        if key_data is None:
            raise AuthError("Could not validate the sign-in identity", status=401)

        required_claims = ["exp", "iat", "sub"]
        if nonce is not None:
            required_claims.append("nonce")
        try:
            claims = jwt.decode(
                id_token,
                jwt.PyJWK(key_data).key,
                algorithms=["RS256"],
                audience=client_id,
                issuer=discovery["issuer"],
                options={"require": required_claims},
            )
        except jwt.PyJWTError as exc:
            raise AuthError("Invalid sign-in identity token", status=401) from exc
        if nonce is not None and claims.get("nonce") != nonce:
            raise AuthError("Sign-in identity nonce mismatch", status=401)
        return claims

    @staticmethod
    def _summary(record: dict[str, Any]) -> dict[str, Any]:
        return {
            "signed_in": True,
            "email": record.get("email"),
            "plan_usage_enabled": bool(record.get("plan_usage_enabled")),
            "expires_at": record.get("expires_at"),
        }

    async def handle_callback(self, query: Any) -> dict[str, Any]:
        state = query.get("state", "")
        pending = self._pending.get(state)
        if pending is None:
            raise AuthError("Invalid or expired sign-in state", status=400)
        self._pending.pop(state, None)

        if query.get("error"):
            raise AuthError("ChatGPT sign-in was denied or failed", status=400)
        code = query.get("code")
        if not code:
            raise AuthError("The sign-in callback did not contain a code", status=400)

        issued_client_id = query.get("client_id") or pending.client_id
        if pending.new_registration:
            if not issued_client_id or issued_client_id == DYNAMIC_CLIENT_ID:
                raise AuthError(
                    "The registration callback did not return an issued client ID",
                    status=400,
                )
        elif query.get("client_id") and query["client_id"] != pending.client_id:
            raise AuthError("The sign-in callback changed the client registration", status=400)

        discovery = await self._discover()
        tokens = await self._post_form(
            discovery["token_endpoint"],
            {
                "grant_type": "authorization_code",
                "client_id": issued_client_id,
                "code": str(code),
                "code_verifier": pending.verifier,
                "redirect_uri": pending.redirect_uri,
                "resource": API_RESOURCE,
            },
        )
        id_token = tokens.get("id_token")
        access_token = tokens.get("access_token")
        if not isinstance(id_token, str) or not isinstance(access_token, str):
            raise AuthError(
                "The token response did not contain the required credentials",
                status=502,
                code="token_endpoint_error",
            )
        claims = await self._validate_id_token(id_token, issued_client_id, pending.nonce)
        scopes = str(tokens.get("scope", "")).split()
        expires_in = int(tokens.get("expires_in", 3600))
        record = {
            "email": claims.get("email"),
            "issuer": claims.get("iss"),
            "subject": claims.get("sub"),
            "client_id": issued_client_id,
            "ext_agent_host_id": pending.host_id,
            "host_id": pending.host_id,
            "id_token": id_token,
            "access_token": access_token,
            "refresh_token": tokens.get("refresh_token"),
            "token_type": tokens.get("token_type", "Bearer"),
            "expires_in": expires_in,
            "expires_at": time.time() + expires_in,
            "scopes": scopes,
            "plan_usage_enabled": PLAN_SCOPE in scopes,
            "saved_at": datetime.now(UTC).isoformat(),
        }
        self.store.save(record)
        return self._summary(record)

    def status(self) -> dict[str, Any]:
        record = self.store.load()
        return {
            "signed_in": bool(record.get("access_token")),
            "email": record.get("email"),
            "plan_usage_enabled": bool(record.get("plan_usage_enabled")),
            "expires_at": record.get("expires_at"),
        }

    async def get_access_token(self) -> str:
        record = self.store.load()
        access_token = record.get("access_token")
        if not isinstance(access_token, str) or not access_token:
            raise SignInRequired()
        scopes = record.get("scopes", [])
        if not record.get("plan_usage_enabled") or PLAN_SCOPE not in scopes:
            raise PlanUsageNotEnabled()

        expires_at = record.get("expires_at")
        if expires_at is not None and time.time() >= float(expires_at) - 60:
            return await self._refresh_access_token()
        return access_token

    async def _refresh_access_token(self) -> str:
        async with self._refresh_lock:
            record = self.store.load()
            refresh_token = record.get("refresh_token")
            client_id = record.get("client_id")
            if not isinstance(refresh_token, str) or not isinstance(client_id, str):
                raise SignInRequired("Sign in again to renew the ChatGPT session")
            discovery = await self._discover()
            try:
                tokens = await self._post_form(
                    discovery["token_endpoint"],
                    {
                        "grant_type": "refresh_token",
                        "client_id": client_id,
                        "refresh_token": refresh_token,
                        "resource": API_RESOURCE,
                    },
                )
            except AuthError as exc:
                if exc.code in {
                    "invalid_grant",
                    "invalid_refresh_token",
                    "token_expired",
                    "refresh_token_expired",
                    "refresh_token_invalidated",
                    "refresh_token_reused",
                }:
                    raise SignInRequired("The ChatGPT session expired; sign in again") from exc
                raise

            access_token = tokens.get("access_token")
            if not isinstance(access_token, str):
                raise AuthError(
                    "The refresh response did not contain an access token",
                    status=502,
                    code="token_endpoint_error",
                )
            updated = dict(record)
            updated["access_token"] = access_token
            if tokens.get("refresh_token"):
                updated["refresh_token"] = tokens["refresh_token"]
            expires_in = int(tokens.get("expires_in", 3600))
            updated["expires_in"] = expires_in
            updated["expires_at"] = time.time() + expires_in
            updated["scopes"] = str(tokens.get("scope", "")).split() or record.get("scopes", [])
            updated["plan_usage_enabled"] = PLAN_SCOPE in updated["scopes"]
            updated["saved_at"] = datetime.now(UTC).isoformat()
            if tokens.get("id_token"):
                claims = await self._validate_id_token(tokens["id_token"], client_id, None)
                updated["id_token"] = tokens["id_token"]
                updated["subject"] = claims.get("sub")
                updated["email"] = claims.get("email")
            self.store.save(updated)
            return access_token
