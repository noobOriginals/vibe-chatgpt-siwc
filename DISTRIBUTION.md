# Global installation and distribution

## Requirements

- Mistral Vibe 3.2.9 or a compatible later release.
- `uv` on `PATH`; the plugin lockfile supplies Python dependencies.
- Python 3.11 or newer, and `curl` for a no-clone install.
- Port `8765` available for the loopback gateway.
- An eligible ChatGPT Plus or Pro account for plan-based inference.

## Install globally

From a checkout or an extracted archive, run:

```bash
bash install.sh
```

Or install without cloning the repository on Linux or macOS:

```bash
curl -fsSL https://raw.githubusercontent.com/noobOriginals/vibe-chatgpt-siwc/master/install.sh | bash
```

The installer downloads the latest CI-built `release.zip` asset from GitHub Releases when run through `curl`. A tagged CI release must exist before this no-clone command can run. It installs under `${VIBE_HOME:-$HOME/.vibe}/plugins/chatgpt-siwc` and, by default, adds only the loopback provider to `${VIBE_HOME:-$HOME/.vibe}/config.toml`, backing up an existing config first. It does not sign in, copy an account catalog or model slugs, or write credentials. Use `--plugin-only` to skip the provider configuration or `--force` to back up and replace an existing plugin.

Global plugins are discovered from `${VIBE_HOME:-$HOME/.vibe}/plugins/` and do not require a project trust decision. If a plugin with the same name already exists, back it up before replacing it.

With `--plugin-only`, manually merge the provider-only `global-config.example.toml` into your config. After browser login, use `list_models` and add `[[models]]` entries for that account. Do not copy another user's config or credentials, and do not add an API key to the config.

A minimal provider entry is:

```toml
[[providers]]
name = "siwc-gateway"
api_base = "http://127.0.0.1:8765/v1"
api_key_env_var = ""
api_style = "openai-responses"
backend = "generic"
```

Add each desired `[[models]]` entry with the exact upstream `slug` returned by your account's `list_models` as `name`, the provider as `provider`, and a unique alias. Start Vibe and use `/model` to select an alias. Project-local `.vibe/config.toml` requires a trusted project folder; user-global config does not.

## First login for a new user

1. Start Vibe. The plugin hooks start the gateway automatically.
2. Ask Vibe to use the `chatgpt-siwc:gateway` skill, or call the plugin's `login` tool. In the current session its MCP name is `mcp_gateway.login`.
3. Complete the browser sign-in and consent to ChatGPT plan usage. On a first login with no saved client registration, the gateway automatically uses the official dynamic-registration flow; `new_registration=true` is only needed for an explicit new-account registration.
4. If the browser does not open, visit `http://127.0.0.1:8765/login` while the gateway is running. Do not copy an OAuth URL containing token hints.
5. Check `mcp_gateway.status` and `mcp_gateway.list_models`, add `[[models]]` entries for your account, then select a configured model.

The new user's credentials are stored per OS user at `~/.config/vibe-siwc-gateway/credentials.json` with owner-only permissions. Do not share that file or set `SIWC_CREDENTIALS` to another user's path. No OpenAI API key is required.

## Repackaging

From the project root:

```bash
python3 scripts/package_plugin.py
```

The script writes `dist/release.zip` and excludes virtualenvs, caches, credentials, logs, and supervisor state. The generated `dist/` directory is ignored by git; CI uploads the ZIP as an artifact and attaches it to tagged releases. See [CONTRIBUTING.md](CONTRIBUTING.md) for the full release process.
