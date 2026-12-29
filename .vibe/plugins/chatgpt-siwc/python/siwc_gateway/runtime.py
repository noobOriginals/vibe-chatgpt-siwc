from __future__ import annotations

import webbrowser
from typing import Any

import aiohttp

from .auth import SiwcAuth
from .server import account_status, usage_payload


class GatewayRuntime:
    """Account and model operations shared by HTTP and MCP interfaces."""

    def __init__(
        self,
        session: aiohttp.ClientSession,
        auth: SiwcAuth,
        base_url: str,
    ) -> None:
        self.session = session
        self.auth = auth
        self.base_url = base_url.rstrip("/")

    def status(self) -> dict[str, Any]:
        return account_status(self.auth)

    def usage(self) -> dict[str, Any]:
        return usage_payload()

    async def list_models(self) -> dict[str, Any]:
        async with self.session.get(f"{self.base_url}/v1/models") as response:
            try:
                payload = await response.json(content_type=None)
            except (ValueError, aiohttp.ContentTypeError):
                payload = {}
            if response.status != 200:
                raise RuntimeError(
                    f"Could not list ChatGPT models (HTTP {response.status})"
                )
            if not isinstance(payload, dict) or not isinstance(
                payload.get("models"), list
            ):
                raise RuntimeError("The model service returned an invalid response")

            models = []
            for item in payload["models"]:
                if not isinstance(item, dict) or item.get("visibility") != "list":
                    continue
                slug = item.get("slug")
                if not isinstance(slug, str) or not slug:
                    continue
                display_name = item.get("display_name")
                models.append(
                    {
                        "slug": slug,
                        "display_name": (
                            display_name if isinstance(display_name, str) else slug
                        ),
                    }
                )
            return {"models": models, "count": len(models)}

    def login(self, new_registration: bool = False) -> dict[str, Any]:
        url = f"{self.base_url}/login"
        if new_registration:
            url += "?new=1"
        try:
            opened = webbrowser.open(url)
        except (OSError, webbrowser.Error):
            opened = False
        return {"login_url": url, "browser_opened": opened}
