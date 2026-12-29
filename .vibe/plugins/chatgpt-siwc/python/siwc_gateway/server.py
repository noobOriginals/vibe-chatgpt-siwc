from __future__ import annotations

from typing import Any

import aiohttp
from aiohttp import web

from .auth import AuthError, SiwcAuth

# These fields are rejected by the SIWC preview Responses route.
UNSUPPORTED_RESPONSE_FIELDS = {
    "background",
    "conversation",
    "max_output_tokens",
    "max_tool_calls",
    "metadata",
    "moderation",
    "prompt",
    "prompt_cache_retention",
    "safety_identifier",
    "temperature",
    "top_logprobs",
    "top_p",
    "truncation",
    "user",
    "previous_response_id",
}

USAGE_SETTINGS_URL = "https://chatgpt.com/settings/usage"


def account_status(auth: SiwcAuth) -> dict[str, Any]:
    status = dict(auth.status())
    status.update(
        {
            "quota_usage_available": False,
            "usage_url": USAGE_SETTINGS_URL,
        }
    )
    return status


def usage_payload() -> dict[str, Any]:
    return {
        "quota_usage_available": False,
        "usage_url": USAGE_SETTINGS_URL,
        "message": (
            "SIWC does not expose a quota-usage endpoint. "
            "Review app usage in ChatGPT Settings > Usage."
        ),
    }


def _content_text(content: Any) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts = []
        for part in content:
            if isinstance(part, dict) and isinstance(part.get("text"), str):
                parts.append(part["text"])
        return "\n".join(parts)
    return ""


def sanitize_responses_payload(payload: Any) -> dict[str, Any]:
    if not isinstance(payload, dict):
        raise ValueError("The request body must be a JSON object")
    result = dict(payload)
    for field in UNSUPPORTED_RESPONSE_FIELDS:
        result.pop(field, None)
    result["store"] = False
    result["stream"] = True

    input_items = result.get("input")
    if isinstance(input_items, list):
        converted = []
        system_parts = []
        for item in input_items:
            if isinstance(item, dict) and item.get("role") == "system":
                text = _content_text(item.get("content"))
                if text:
                    system_parts.append(text)
            else:
                converted.append(item)
        if system_parts:
            existing = result.get("instructions")
            if isinstance(existing, str) and existing:
                system_parts.insert(0, existing)
            result["instructions"] = "\n".join(system_parts)
        result["input"] = converted
    return result


def create_app(
    auth: SiwcAuth,
    *,
    port: int = 8765,
    upstream_base: str = "https://api.openai.com/v1",
) -> web.Application:
    app = web.Application()
    app["auth"] = auth
    app["port"] = port
    app["upstream_base"] = upstream_base.rstrip("/")

    @web.middleware
    async def error_middleware(request: web.Request, handler: Any) -> web.StreamResponse:
        try:
            return await handler(request)
        except AuthError as exc:
            return web.json_response(
                {"error": exc.code or "authentication_error", "message": str(exc)},
                status=exc.status,
            )
        except aiohttp.ClientError:
            return web.json_response(
                {"error": "upstream_unavailable", "message": "Could not reach OpenAI"},
                status=502,
            )

    app.middlewares.append(error_middleware)

    async def health(request: web.Request) -> web.Response:
        return web.json_response({"ok": True})

    async def status(request: web.Request) -> web.Response:
        return web.json_response(account_status(request.app["auth"]))

    async def usage(request: web.Request) -> web.Response:
        return web.json_response(usage_payload())

    async def login(request: web.Request) -> web.Response:
        new_registration = request.query.get("new") == "1"
        url = await request.app["auth"].authorization_url(
            new_registration=new_registration,
            port=request.app["port"],
        )
        return web.Response(status=302, headers={"Location": url})

    async def callback(request: web.Request) -> web.Response:
        try:
            summary = await request.app["auth"].handle_callback(request.query)
        except AuthError as exc:
            return web.Response(
                text=f"Sign-in failed: {exc}",
                status=exc.status,
                content_type="text/plain",
            )
        plan_status = "enabled" if summary["plan_usage_enabled"] else "not granted"
        return web.Response(
            text=(
                "Sign in with ChatGPT completed. "
                f"ChatGPT plan usage: {plan_status}. "
                "You can close this window and return to Vibe."
            ),
            content_type="text/plain",
        )

    async def proxy_request(
        request: web.Request,
        method: str,
        path: str,
        token: str,
        payload: dict[str, Any] | None = None,
    ) -> web.StreamResponse:
        app = request.app
        url = f"{app['upstream_base']}{path}"
        headers = {"Authorization": f"Bearer {token}", "Accept": "application/json"}
        kwargs: dict[str, Any] = {"headers": headers}
        if payload is not None:
            kwargs["json"] = payload

        async with app["auth"].session.request(method, url, **kwargs) as upstream:
            request_id = upstream.headers.get("x-request-id")
            response_headers = {"x-request-id": request_id} if request_id else {}
            is_stream = (
                method == "POST"
                and upstream.status == 200
                and upstream.content_type == "text/event-stream"
            )
            if not is_stream:
                body = await upstream.read()
                content_type = upstream.content_type or "application/octet-stream"
                return web.Response(
                    status=upstream.status,
                    body=body,
                    headers=response_headers,
                    content_type=content_type,
                )

            stream = web.StreamResponse(
                status=upstream.status,
                headers={
                    "Content-Type": "text/event-stream",
                    "Cache-Control": "no-cache",
                    **response_headers,
                },
            )
            await stream.prepare(request)
            try:
                async for chunk in upstream.content.iter_chunked(16384):
                    await stream.write(chunk)
            finally:
                await stream.write_eof()
            return stream

    async def models(request: web.Request) -> web.StreamResponse:
        token = await request.app["auth"].get_access_token()
        return await proxy_request(request, "GET", "/models", token)

    async def responses(request: web.Request) -> web.StreamResponse:
        try:
            payload = await request.json()
        except (ValueError, aiohttp.ContentTypeError) as exc:
            raise web.HTTPBadRequest(text="Request body must be valid JSON") from exc
        try:
            payload = sanitize_responses_payload(payload)
        except ValueError as exc:
            raise web.HTTPBadRequest(text=str(exc)) from exc
        token = await request.app["auth"].get_access_token()
        return await proxy_request(request, "POST", "/responses", token, payload)

    app.router.add_get("/health", health)
    app.router.add_get("/status", status)
    app.router.add_get("/usage", usage)
    app.router.add_get("/login", login)
    app.router.add_get("/auth/callback", callback)
    app.router.add_get("/v1/models", models)
    app.router.add_post("/v1/responses", responses)
    return app
