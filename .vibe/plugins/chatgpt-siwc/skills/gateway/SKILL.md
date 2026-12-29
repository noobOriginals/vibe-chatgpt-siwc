---
name: gateway
description: Use when managing the project's Sign in with ChatGPT gateway, listing account models, checking sign-in status, or opening ChatGPT usage guidance.
---

# ChatGPT SIWC gateway

Use the MCP tools supplied by the `chatgpt-siwc` plugin:

- `status`: show whether sign-in and ChatGPT plan usage are enabled, plus token expiry and the official usage link.
- `list_models`: retrieve the current account's visible model slugs and display names. Use the exact `slug` when configuring a Vibe model.
- `login`: open the local browser authorization flow. Pass `new_registration=true` only when registering a new account.
- `usage`: explain that SIWC does not provide a quota-usage endpoint and link to ChatGPT Settings > Usage.

Do not print or log access tokens, refresh tokens, ID tokens, or the credential file. The gateway listens only on `127.0.0.1` and uses the existing owner-only credential store.

Vibe hooks start the gateway through `gateway_process.py` and stop it after the last registered session ends. The gateway is a detached child process, not literal in-process embedding. Stop a manually running `siwc-gateway` before testing if port 8765 is already occupied.

Each OS user must complete browser sign-in separately. The default credential store is `~/.config/vibe-siwc-gateway/credentials.json` for that user; do not set `SIWC_CREDENTIALS` to a shared file or another user's file. The installer adds only the loopback provider, not an account catalog. After login, use `list_models` and add `[[models]]` entries to your own Vibe configuration using the exact slugs returned for that account.
