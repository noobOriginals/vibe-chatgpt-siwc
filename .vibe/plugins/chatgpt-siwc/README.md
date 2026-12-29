# ChatGPT SIWC Vibe plugin

This plugin manages a loopback-only Sign in with ChatGPT gateway. It provides account status, browser login, account-visible model discovery, and official usage guidance. It does not require an OpenAI API key.

## Installation

From a checkout or extracted bundle on Linux or macOS:

```bash
bash install.sh
```

Without cloning:

```bash
curl -fsSL https://raw.githubusercontent.com/noobOriginals/vibe-chatgpt-siwc/master/install.sh | bash
```

Without cloning, the installer downloads the latest CI-built `release.zip` asset from GitHub Releases; a tagged release must exist first. The installer uses `${VIBE_HOME:-$HOME/.vibe}` and installs the plugin under `plugins/chatgpt-siwc`. By default it adds only the `siwc-gateway` provider to `${VIBE_HOME:-$HOME/.vibe}/config.toml`, backing up an existing config first. It does not sign in, copy an account catalog, or write credentials.

Use `--plugin-only` to skip the provider configuration. Use `--force` to back up and replace an existing plugin installation.

## Account isolation and login

Each OS user must sign in separately through the plugin's `login` tool or the `chatgpt-siwc:gateway` skill. The default credential file is `~/.config/vibe-siwc-gateway/credentials.json`, written with owner-only permissions. Never share that file or set `SIWC_CREDENTIALS` to another user's path.

After login, call `list_models` and add `[[models]]` entries to your own Vibe configuration using the exact `slug` values returned for that account. No model catalog or account registration is bundled with the plugin.

## Tools

- `status`: sign-in state, account email, plan scope, expiry, and the official usage link; tokens are never returned.
- `list_models`: models visible to the currently signed-in account.
- `login`: start browser authorization; do not expose OAuth tokens.
- `usage`: explain that SIWC has no quota-usage endpoint and link to ChatGPT Settings > Usage.

The gateway binds to `127.0.0.1`. Vibe hooks start it when needed and stop it after the last registered session exits.
