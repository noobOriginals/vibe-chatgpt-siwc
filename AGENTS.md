# Project instructions for future sessions

- Read `README.md` before changing the gateway or plugin architecture.
- The canonical gateway implementation is in `siwc_gateway/`; `runtime.py` contains the shared account/model operations used by HTTP and MCP interfaces.
- The Vibe plugin is project-scoped at `.vibe/plugins/chatgpt-siwc/`. Its Python gateway bundle must be kept synchronized with the canonical package by running `python3 scripts/sync_plugin.py` after gateway changes.
- Preserve `.vibe/config.toml` as project-local configuration. Read it before editing, back up an existing file before the first edit, and keep provider/model entries valid TOML.
- Do not read, display, commit, or log SIWC credentials. The default store is `~/.config/vibe-siwc-gateway/credentials.json` with owner-only permissions.
- Do not invent a ChatGPT quota-usage endpoint. SIWC exposes account status and official usage guidance, not a supported quota percentage; use the ChatGPT Settings > Usage link.
- Vibe's stdio MCP discovery closes after listing tools. The plugin therefore uses `.vibe/plugins/chatgpt-siwc/gateway_process.py` plus `ai.mistral.vibe/hooks.toml`: session hooks register sessions, start the gateway, and stop it after the last session ends. It is a detached child process, not literal in-process embedding.
- Stop a manually running gateway on port 8765 before testing the plugin, and ask the user to complete browser authorization for live sign-in.
- Run `uv run python -m unittest discover -s tests -v` after changes. Do not claim live inference verification unless an actual request was executed and its output was inspected.
