from __future__ import annotations

import argparse
import asyncio
import webbrowser
from pathlib import Path

import aiohttp
from aiohttp import web

from .auth import SiwcAuth
from .server import create_app
from .store import CredentialStore

DEFAULT_CREDENTIALS = Path("~/.config/vibe-siwc-gateway/credentials.json")


def main() -> None:
    parser = argparse.ArgumentParser(description="Run the local SIWC gateway")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--credentials", type=Path, default=DEFAULT_CREDENTIALS)
    parser.add_argument("--open-browser", action="store_true")
    args = parser.parse_args()
    if args.host not in {"127.0.0.1", "localhost", "::1"}:
        parser.error("The gateway must bind to a loopback address")

    async def run() -> None:
        timeout = aiohttp.ClientTimeout(total=120)
        async with aiohttp.ClientSession(timeout=timeout) as session:
            store = CredentialStore(args.credentials)
            auth = SiwcAuth(store, session, port=args.port)
            app = create_app(auth, port=args.port)
            runner = web.AppRunner(app, access_log=None)
            await runner.setup()
            site = web.TCPSite(runner, args.host, args.port)
            await site.start()
            login_url = f"http://127.0.0.1:{args.port}/login"
            print(f"SIWC gateway listening on http://{args.host}:{args.port}")
            print(f"Sign in: {login_url}")
            if args.open_browser:
                webbrowser.open(login_url)
            try:
                await asyncio.Event().wait()
            finally:
                await runner.cleanup()

    try:
        asyncio.run(run())
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
