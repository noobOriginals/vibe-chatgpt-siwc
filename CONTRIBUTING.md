# Contributing

## Setup

Use Linux or macOS with Python 3.11 or newer and `uv` on `PATH`.

```bash
git clone https://github.com/noobOriginals/vibe-chatgpt-siwc.git
cd vibe-chatgpt-siwc
uv sync --locked
```

Create a branch for your change, keep the canonical gateway and plugin bundle synchronized with `python3 scripts/sync_plugin.py` after gateway changes, and run the tests before pushing:

```bash
uv run --locked python -m unittest discover -s tests -v
```

## Validate a package locally

The package is generated, not committed. Build and test it with:

```bash
python3 scripts/package_plugin.py
python3 scripts/validate_distribution.py
```

This creates `dist/release.zip`, checks its contents, extracts it, and runs its installer in a temporary `VIBE_HOME`. The generated `dist/` directory is ignored by git.

## CI and pull requests

GitHub Actions runs on pull requests and pushes to `master`:

1. Install locked dependencies and run the unit tests.
2. Build `dist/release.zip`.
3. Validate the archive and run its installer in an isolated home.
4. Upload the ZIP as the `chatgpt-siwc-dist` workflow artifact.

Contributors only need to push their branch and open a pull request. The workflow uses `pull_request`, not `pull_request_target`, so fork pull requests do not receive the repository's write token or secrets.

You can inspect runs with:

```bash
gh run list --repo noobOriginals/vibe-chatgpt-siwc --branch master
```

## Releases

A maintainer publishes a release by creating a tag that matches the plugin version in `.vibe/plugins/chatgpt-siwc/plugin.json`:

```bash
# Example for plugin version 0.1.0
git tag -a v0.1.0 -m "Release 0.1.0"
git push origin v0.1.0
```

The tag push runs the same tests and package validation, then creates a GitHub Release with the stable asset name `release.zip`. The release job refuses a tag that does not match the plugin version. Update project and plugin version metadata consistently before tagging.

The no-clone installer downloads `release.zip` from the latest GitHub Release:

```bash
curl -fsSL https://raw.githubusercontent.com/noobOriginals/vibe-chatgpt-siwc/master/install.sh | bash
```

Until the first tagged release exists, use `bash install.sh` from a checkout or an extracted CI artifact; the no-clone command requires a release.

You can inspect existing releases with:

```bash
gh release list --repo noobOriginals/vibe-chatgpt-siwc
```

## Security and account isolation

- Never commit `.env` files, SIWC credentials, `.vibe/config.toml`, `curlout.txt`, supervisor state, logs, or `dist/`.
- Each OS user must complete browser sign-in separately. Do not share a credential file or set `SIWC_CREDENTIALS` to another user's path.
- Do not put tokens, account-specific model catalogs, or registration data in code, docs, artifacts, or pull requests.
