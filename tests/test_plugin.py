from __future__ import annotations

import json
import tomllib
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PLUGIN = ROOT / ".vibe" / "plugins" / "chatgpt-siwc"


class PluginTests(unittest.TestCase):
    def test_manifest_and_mcp_declaration(self) -> None:
        manifest = json.loads((PLUGIN / "plugin.json").read_text(encoding="utf-8"))
        self.assertEqual(manifest["name"], "chatgpt-siwc")
        self.assertEqual(
            manifest["$schema"],
            "https://agent-plugins.org/schemas/1.0.0/plugin.schema.json",
        )
        mcp = json.loads((PLUGIN / "mcp.json").read_text(encoding="utf-8"))
        server = mcp["mcpServers"]["gateway"]
        self.assertEqual(server["type"], "stdio")
        self.assertEqual(server["command"], "uv")
        self.assertIn("${PLUGIN_ROOT}/mcp_server.py", server["args"])

    def test_lifecycle_hooks_are_declared(self) -> None:
        with (PLUGIN / "ai.mistral.vibe" / "hooks.toml").open("rb") as handle:
            hooks = {hook["name"]: hook for hook in tomllib.load(handle)["hooks"]}
        self.assertEqual(hooks["start-gateway"]["type"], "session_start")
        self.assertEqual(hooks["ensure-gateway-before-model"]["type"], "pre_llm")
        self.assertTrue(hooks["ensure-gateway-before-model"]["strict"])
        self.assertEqual(hooks["stop-gateway"]["type"], "session_end")
        for hook in hooks.values():
            self.assertIn("gateway_process.py", hook["command"])

    def test_provider_examples_are_valid_without_account_models(self) -> None:
        for name in ("vibe-provider.example.toml", "vibe-global.example.toml"):
            with (ROOT / name).open("rb") as handle:
                config = tomllib.load(handle)
            self.assertEqual(
                config["providers"][0]["api_base"],
                "http://127.0.0.1:8765/v1",
            )
            self.assertEqual(config.get("models", []), [])
            self.assertNotIn("active_model", config)

    def test_plugin_bundle_matches_canonical_gateway(self) -> None:
        source = ROOT / "siwc_gateway"
        destination = PLUGIN / "python" / "siwc_gateway"
        source_files = {path.name for path in source.glob("*.py")}
        destination_files = {path.name for path in destination.glob("*.py")}
        self.assertEqual(source_files, destination_files)
        for name in source_files:
            self.assertEqual(
                (source / name).read_bytes(),
                (destination / name).read_bytes(),
                name,
            )


if __name__ == "__main__":
    unittest.main()
