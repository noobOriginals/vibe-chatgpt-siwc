from __future__ import annotations

import asyncio
import os
import sys
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

import aiohttp
from mcp.server.fastmcp import FastMCP

PLUGIN_ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(PLUGIN_ROOT / "python"))

from gateway_process import start as ensure_gateway
from siwc_gateway.auth import SiwcAuth
from siwc_gateway.runtime import GatewayRuntime
from siwc_gateway.store import CredentialStore

DEFAULT_CREDENTIALS = Path("~/.config/vibe-siwc-gateway/credentials.json")
PORT = int(os.environ.get("SIWC_PORT", "8765"))
if not 1 <= PORT <= 65535:
    raise ValueError("SIWC_PORT must be between 1 and 65535")
CREDENTIALS = Path(
    os.environ.get("SIWC_CREDENTIALS", str(DEFAULT_CREDENTIALS))
).expanduser()
_runtime: GatewayRuntime | None = None


@asynccontextmanager
async def lifespan(_server: FastMCP):
    global _runtime
    await asyncio.to_thread(ensure_gateway)
    timeout = aiohttp.ClientTimeout(total=120)
    async with aiohttp.ClientSession(timeout=timeout) as session:
        auth = SiwcAuth(CredentialStore(CREDENTIALS), session, port=PORT)
        _runtime = GatewayRuntime(session, auth, f"http://127.0.0.1:{PORT}")
        try:
            yield
        finally:
            _runtime = None


mcp = FastMCP(
    "chatgpt-siwc",
    instructions=(
        "Manage the local Sign in with ChatGPT gateway. "
        "Use list_models for account-visible model slugs, status for sign-in "
        "state, login for browser authorization, and usage for official usage guidance."
    ),
    lifespan=lifespan,
    log_level="WARNING",
)


def require_runtime() -> GatewayRuntime:
    if _runtime is None:
        raise RuntimeError("The ChatGPT gateway is not running")
    return _runtime


@mcp.tool()
def status() -> dict[str, Any]:
    """Return sign-in, plan-scope, expiry, and usage-link status."""
    return require_runtime().status()


@mcp.tool()
async def list_models() -> dict[str, Any]:
    """Return the signed-in account's visible model slugs and display names."""
    return await require_runtime().list_models()


@mcp.tool()
def login(new_registration: bool = False) -> dict[str, Any]:
    """Open the local browser sign-in flow without exposing OAuth tokens."""
    return require_runtime().login(new_registration=new_registration)


@mcp.tool()
def usage() -> dict[str, Any]:
    """Return official ChatGPT usage guidance and quota availability."""
    return require_runtime().usage()


if __name__ == "__main__":
    mcp.run(transport="stdio")
