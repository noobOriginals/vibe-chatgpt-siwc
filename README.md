# ChatGPT Sign-in gateway for Vibe

This project provides a loopback-only gateway for using an eligible ChatGPT Plus or Pro subscription through OpenAI's official **Sign in with ChatGPT** (SIWC) flow. It does not require an OpenAI API key.

## What is included

- OAuth/PKCE registration, browser callback, ID-token validation, secure credential storage, and token refresh.
- A loopback HTTP proxy for `GET /v1/models` and streaming `POST /v1/responses`.
- Request sanitization for the documented SIWC preview restrictions.
- A project-scoped Vibe plugin at `.vibe/plugins/chatgpt-siwc` with MCP tools for account status, model discovery, browser login, and usage guidance.
- User-specific Vibe configuration is intentionally not tracked; use the installer and your own account's model catalog.
- Tests using fake local OAuth and upstream services.

## Install globally on Linux or macOS

Requirements: Mistral Vibe 3.2.9 or newer, `uv`, Python 3.11 or newer, and `curl` for a no-clone install. Port `8765` must be available for the loopback gateway.

### Install without cloning

```bash
curl -fsSL https://raw.githubusercontent.com/noobOriginals/vibe-chatgpt-siwc/master/install.sh | bash
```

The script downloads the latest CI-built `release.zip` asset from GitHub Releases, so no `git clone` is needed. A tagged CI release must exist before this no-clone command can run. It installs the plugin under `${VIBE_HOME:-$HOME/.vibe}/plugins/chatgpt-siwc` and, by default, adds only the loopback `siwc-gateway` provider to `${VIBE_HOME:-$HOME/.vibe}/config.toml`. An existing config is backed up as `config.toml.bak`, then `.bak.2`, and so on. The installer does not sign in, copy an account catalog or model slugs, or read or write SIWC credentials.

To install only the plugin and leave the config unchanged:

```bash
curl -fsSL https://raw.githubusercontent.com/noobOriginals/vibe-chatgpt-siwc/master/install.sh | bash -s -- --plugin-only
```

To back up and replace an existing plugin installation:

```bash
curl -fsSL https://raw.githubusercontent.com/noobOriginals/vibe-chatgpt-siwc/master/install.sh | bash -s -- --force
```

You can also run `bash install.sh` from a checkout or an extracted distribution archive. Set `VIBE_HOME` to override the default `~/.vibe` location.

After installation, stop any manually running gateway on port `8765` and start Vibe. Each OS user must complete the `chatgpt-siwc:gateway` browser login separately. If the browser does not open, visit `http://127.0.0.1:8765/login`. Then use `list_models` to retrieve that account's slugs, add the corresponding `[[models]]` entries to your own config, and select an alias with `/model`.

## Standalone gateway

From the project root:

```bash
uv sync
uv run siwc-gateway --open-browser
```

Complete the browser sign-in and plan consent. Then check the local endpoints:

```bash
curl http://127.0.0.1:8765/health
curl http://127.0.0.1:8765/status
curl http://127.0.0.1:8765/usage
curl http://127.0.0.1:8765/v1/models
```

The default credential file is `~/.config/vibe-siwc-gateway/credentials.json`. It is written atomically with owner-only permissions on Unix. Do not commit it, print its contents, or put tokens in logs or URLs.

## Vibe plugin

The checkout copy is project-scoped and requires Vibe to trust this project folder; the global installer above makes the plugin available in every project. Start Vibe from the project root after stopping any manually running gateway on port 8765:

```bash
vibe
```

Vibe discovers `.vibe/plugins/chatgpt-siwc`. If the plugin is already loaded in a session, use `/reload-plugins` to re-pin it and `/reload` for configuration changes. A new session is also a clean way to apply both.

The plugin declares a stdio MCP server for tools. Vibe closes that server after stdio tool discovery, so the plugin uses `gateway_process.py` and Vibe hooks to keep the HTTP gateway available for model calls:

- `session_start` and `pre_llm` hooks register the session and start the gateway if needed.
- `session_end` stops the gateway when the last registered session exits.
- Supervisor state and logs live under `PLUGIN_DATA`; the gateway is a detached child process, not literal code embedded in Vibe's own process.

No manually launched gateway is needed in the normal flow. If a crashed session leaves the supervisor running, set `PLUGIN_DATA` to the directory containing `gateway-state.json` and run its `stop` command.

The MCP tools are:

| Tool | Purpose |
| --- | --- |
| `status` | Sign-in state, account email, plan-scope state, expiry, and official usage link; tokens are not returned. |
| `list_models` | Current account-visible model slugs and display names. |
| `login` | Open the local browser authorization flow; optionally request new registration. |
| `usage` | Explain quota availability and link to ChatGPT Settings > Usage. |

The plugin skill is `chatgpt-siwc:gateway`.

### Model configuration

The repository does not track a user-specific `.vibe/config.toml`; local development copies are ignored. After signing in, use `list_models` and add entries to your own global or trusted project configuration:

```toml
[[models]]
name = "slug-from-your-account"
provider = "siwc-gateway"
alias = "my-chatgpt-model"
```

The exact upstream `slug` must be used as each model's `name`. Do not copy another user's configuration or credential file. A plugin cannot silently rewrite Vibe's static TOML configuration, so update the entries if your account catalog changes. Use `/model` to choose a configured alias.

## ChatGPT usage limits

SIWC documentation does not provide an endpoint for reading a ChatGPT quota percentage. The `usage` tool therefore returns `quota_usage_available: false` and the official settings URL rather than inventing a number. Users can review app usage and manage plan access in ChatGPT Settings > Usage. The documentation also notes that the Plus five-hour limit is shared across apps using ChatGPT plan usage; Pro does not have that five-hour limit.

## Security and preview behavior

- The gateway binds only to `127.0.0.1` and disables access logging.
- It uses the SIWC token internally and does not forward Vibe's incoming authorization header.
- Credentials remain in the protected per-user local store; the plugin does not expose them through MCP results. Each OS user must sign in separately, and `SIWC_CREDENTIALS` must not point to a shared file or another user's file.
- SIWC preview requests require `store: false` and `stream: true`, omit unsupported fields, and do not accept explicit system-message items. The gateway sanitizes these requests.
- Image generation, file search, Code Interpreter, hosted connectors, and other unsupported capabilities may still fail; client-side tools are separate from hosted Responses tools.

## CI and releases

GitHub Actions tests pull requests and pushes to `master`, builds `dist/release.zip`, validates its installer, and uploads the ZIP as a workflow artifact. A maintainer tag matching the plugin version, such as `v0.1.0`, creates a GitHub Release with the stable `release.zip` asset. The ZIP is not committed. The no-clone installer downloads the latest release asset; until the first release exists, use `bash install.sh` from a checkout or extracted artifact.

See [CONTRIBUTING.md](CONTRIBUTING.md) for the contributor and release workflow.

## Development

Run the tests with:

```bash
uv run python -m unittest discover -s tests -v
```

The canonical gateway package is `siwc_gateway/`. The plugin contains a bundled copy under `.vibe/plugins/chatgpt-siwc/python/siwc_gateway/`. After changing gateway code, synchronize the copy and regenerate the plugin lockfile if dependencies change:

```bash
python3 scripts/sync_plugin.py
uv lock --project .vibe/plugins/chatgpt-siwc
```

The plugin's `mcp.json` uses `UV_PROJECT_ENVIRONMENT` under `PLUGIN_DATA`, so Vibe does not need to write into the read-only plugin checkout.

## SIWC references

- https://developers.openai.com/siwc/quickstart.md
- https://developers.openai.com/siwc/token-sharing-open-source/sign-in.md
- https://developers.openai.com/siwc/token-sharing-open-source/models-and-inference.md
- https://developers.openai.com/siwc/token-sharing-open-source/preview-limitations.md
- https://developers.openai.com/siwc/token-sharing-open-source/errors-and-recovery.md
- https://developers.openai.com/siwc/token-sharing-open-source/profiles-and-sessions.md

## Verification

The automated tests use fake local OAuth and upstream services. A minimal real Vibe request also returned `plugin-ok`; port 8765 was listening during the request and the session-end hook stopped the gateway afterward. This validates the startup, provider, and proxy path, not every SIWC preview capability.

A new browser sign-in still requires the user to complete authorization interactively.
