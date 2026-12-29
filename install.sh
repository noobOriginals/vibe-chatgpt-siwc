#!/usr/bin/env bash
set -euo pipefail

usage() {
  cat <<'EOF'
Usage: install.sh [--plugin-only] [--force]

Install the ChatGPT SIWC plugin for Linux or macOS.
When run from a checkout or extracted bundle, local files are used.
When piped from curl, the plugin bundle is downloaded from the latest GitHub Release as release.zip.
By default, only the loopback provider is added to Vibe configuration.
No account catalog, credentials, or model slugs are bundled.

Options:
  --plugin-only  Install the plugin without changing Vibe configuration.
  --force        Back up an existing plugin before replacing it.
  -h, --help     Show this help.

SIWC_INSTALL_ARCHIVE_URL can override the release asset URL for testing or a mirror.
EOF
}

PLUGIN_ONLY=0
FORCE=0
while (($#)); do
  case "$1" in
    --plugin-only)
      PLUGIN_ONLY=1
      shift
      ;;
    --force)
      FORCE=1
      shift
      ;;
    -h|--help)
      usage
      exit 0
      ;;
    *)
      echo "Unknown option: $1" >&2
      usage >&2
      exit 2
      ;;
  esac
done

if [[ -z "${VIBE_HOME:-}" ]]; then
  if [[ -z "${HOME:-}" ]]; then
    echo "Set HOME or VIBE_HOME before running the installer." >&2
    exit 1
  fi
  VIBE_HOME="$HOME/.vibe"
fi
PLUGIN_DEST="$VIBE_HOME/plugins/chatgpt-siwc"

if ! command -v python3 >/dev/null 2>&1; then
  echo "Python 3.11 or newer is required." >&2
  exit 1
fi
if ! python3 -c 'import sys, tomllib; raise SystemExit(0 if sys.version_info >= (3, 11) else 1)' >/dev/null 2>&1; then
  echo "Python 3.11 or newer with tomllib support is required." >&2
  exit 1
fi
if ! command -v uv >/dev/null 2>&1; then
  echo "uv is required; install it from https://docs.astral.sh/uv/." >&2
  exit 1
fi
if ! command -v vibe >/dev/null 2>&1; then
  echo "Warning: vibe was not found on PATH; install Mistral Vibe before starting it." >&2
fi

SCRIPT_DIR=""
if [[ -n "${BASH_SOURCE[0]:-}" && -f "${BASH_SOURCE[0]}" ]]; then
  SCRIPT_DIR="$(CDPATH= cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
fi

if [[ -n "$SCRIPT_DIR" && -f "$SCRIPT_DIR/.vibe/plugins/chatgpt-siwc/plugin.json" ]]; then
  PLUGIN_SOURCE="$SCRIPT_DIR/.vibe/plugins/chatgpt-siwc"
  CONFIG_EXAMPLE="$SCRIPT_DIR/vibe-global.example.toml"
elif [[ -n "$SCRIPT_DIR" && -f "$SCRIPT_DIR/chatgpt-siwc/plugin.json" ]]; then
  PLUGIN_SOURCE="$SCRIPT_DIR/chatgpt-siwc"
  CONFIG_EXAMPLE="$SCRIPT_DIR/global-config.example.toml"
else
  if ! command -v curl >/dev/null 2>&1; then
    echo "curl is required for installation without a checkout." >&2
    exit 1
  fi
  TMP_DIR="$(mktemp -d "${TMPDIR:-/tmp}/chatgpt-siwc-install.XXXXXX")"
  cleanup() {
    if [[ -n "${TMP_DIR:-}" && -d "$TMP_DIR" ]]; then
      rm -rf "$TMP_DIR"
    fi
  }
  trap cleanup EXIT
  ARCHIVE_URL="${SIWC_INSTALL_ARCHIVE_URL:-https://github.com/noobOriginals/vibe-chatgpt-siwc/releases/latest/download/release.zip}"
  echo "Downloading the ChatGPT SIWC plugin bundle from GitHub Releases..."
  curl -fsSL "$ARCHIVE_URL" -o "$TMP_DIR/plugin.zip"
  python3 - "$TMP_DIR/plugin.zip" "$TMP_DIR/bundle" <<'PY'
import sys
import zipfile
from pathlib import Path, PurePosixPath

archive_path = Path(sys.argv[1])
destination = Path(sys.argv[2])
with zipfile.ZipFile(archive_path) as archive:
    names = set(archive.namelist())
    required = {"chatgpt-siwc/plugin.json", "global-config.example.toml"}
    if not required.issubset(names):
        raise SystemExit("The downloaded bundle is missing required files.")
    destination.mkdir(parents=True, exist_ok=True)
    for name in names:
        if name != "global-config.example.toml" and not name.startswith("chatgpt-siwc/"):
            continue
        path = PurePosixPath(name)
        if path.is_absolute() or ".." in path.parts:
            raise SystemExit("The downloaded bundle contains an unsafe path.")
        archive.extract(name, destination)
PY
  PLUGIN_SOURCE="$TMP_DIR/bundle/chatgpt-siwc"
  CONFIG_EXAMPLE="$TMP_DIR/bundle/global-config.example.toml"
fi

if [[ -e "$PLUGIN_DEST" || -L "$PLUGIN_DEST" ]]; then
  if [[ "$FORCE" != 1 ]]; then
    echo "Plugin already exists at $PLUGIN_DEST; use --force to back it up and replace it." >&2
    exit 1
  fi
  BACKUP="$VIBE_HOME/plugins/chatgpt-siwc.backup-$(date +%Y%m%d%H%M%S)-$$"
  if [[ -e "$BACKUP" || -L "$BACKUP" ]]; then
    echo "Backup path already exists: $BACKUP" >&2
    exit 1
  fi
  mv "$PLUGIN_DEST" "$BACKUP"
  echo "Backed up existing plugin to $BACKUP"
fi
mkdir -p "$VIBE_HOME/plugins"

python3 - "$PLUGIN_SOURCE" "$PLUGIN_DEST" "$CONFIG_EXAMPLE" "$VIBE_HOME/config.toml" "$PLUGIN_ONLY" <<'PY'
from __future__ import annotations

import json
import os
import shutil
import stat
import sys
import tempfile
import tomllib
from pathlib import Path

plugin_source = Path(sys.argv[1])
plugin_dest = Path(sys.argv[2])
config_example = Path(sys.argv[3])
config_path = Path(sys.argv[4])
plugin_only = sys.argv[5] == "1"


def ignored_names(directory, names):
    ignored = []
    for name in names:
        path = Path(directory) / name
        if (
            path.is_symlink()
            or name in {".venv", "__pycache__", ".data"}
            or name in {"gateway-state.json", "gateway.lock", "gateway.log", "credentials.json"}
            or name.startswith(".env")
            or path.suffix in {".pyc", ".pyo"}
        ):
            ignored.append(name)
        elif path.is_dir() and name == "dist":
            ignored.append(name)
    return ignored


def write_atomic(path, text, mode):
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary_name = tempfile.mkstemp(prefix=path.name + ".", dir=path.parent)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
            handle.write(text)
        os.chmod(temporary_name, mode)
        os.replace(temporary_name, path)
    except Exception:
        try:
            os.unlink(temporary_name)
        except FileNotFoundError:
            pass
        raise


def backup_file(path):
    index = 1
    while True:
        suffix = ".bak" if index == 1 else f".bak.{index}"
        candidate = path.with_name(path.name + suffix)
        if not candidate.exists() and not candidate.is_symlink():
            shutil.copy2(path, candidate)
            return candidate
        index += 1


def format_block(kind, entry):
    lines = [f"[[{kind}]]"]
    for key, value in entry.items():
        if not isinstance(value, str):
            raise ValueError(f"Unsupported value in {kind} entry: {key}")
        lines.append(f"{key} = {json.dumps(value, ensure_ascii=False)}")
    return "\n".join(lines)


shutil.copytree(plugin_source, plugin_dest, ignore=ignored_names)
print(f"Installed plugin: {plugin_dest}")

if plugin_only:
    print("Plugin installed without changing Vibe configuration.")
    print("See README.md for manual provider/model setup and browser login.")
    raise SystemExit(0)

try:
    example_text = config_example.read_text(encoding="utf-8")
    example = tomllib.loads(example_text)
    example_providers = example.get("providers", [])
    example_models = example.get("models", [])
    if not isinstance(example_providers, list) or not isinstance(example_models, list):
        raise ValueError("The example must contain provider and model arrays.")
    if len(example_providers) != 1:
        raise ValueError("The example must contain exactly one provider.")
    expected_provider = example_providers[0]
    if not isinstance(expected_provider, dict) or not all(
        isinstance(value, str) for value in expected_provider.values()
    ):
        raise ValueError("The example provider contains an unsupported value.")
    for model in example_models:
        if not isinstance(model, dict) or not all(
            isinstance(value, str) for value in model.values()
        ):
            raise ValueError("The example model contains an unsupported value.")

    if config_path.is_symlink():
        raise ValueError("Refusing to edit a symlinked Vibe config.")

    if not config_path.exists():
        write_atomic(config_path, example_text, 0o600)
        print(f"Created Vibe config: {config_path}")
    else:
        existing_text = config_path.read_text(encoding="utf-8")
        existing = tomllib.loads(existing_text)
        existing_providers = existing.get("providers", [])
        existing_models = existing.get("models", [])
        if not isinstance(existing_providers, list) or not isinstance(existing_models, list):
            raise ValueError("Existing providers and models must be arrays of tables.")

        expected_name = expected_provider["name"]
        matching_provider = next(
            (
                provider
                for provider in existing_providers
                if isinstance(provider, dict) and provider.get("name") == expected_name
            ),
            None,
        )
        if matching_provider is not None and matching_provider.get("api_base") != expected_provider["api_base"]:
            raise ValueError(
                f"Existing provider {expected_name} has a different api_base; edit {config_path} manually."
            )

        blocks = []
        if matching_provider is None:
            blocks.append(format_block("providers", expected_provider))
        for model in example_models:
            alias = model["alias"]
            same_alias = [
                model_entry
                for model_entry in existing_models
                if isinstance(model_entry, dict) and model_entry.get("alias") == alias
            ]
            if same_alias:
                if any(
                    entry.get("name") == model["name"] and entry.get("provider") == model["provider"]
                    for entry in same_alias
                ):
                    continue
                print(f"Skipping alias {alias}: it already names a different model.", file=sys.stderr)
                continue
            if any(
                entry.get("name") == model["name"] and entry.get("provider") == model["provider"]
                for entry in existing_models
                if isinstance(entry, dict)
            ):
                continue
            blocks.append(format_block("models", model))
            existing_models.append(model)

        if not blocks:
            print(f"Vibe config already contains the SIWC entries: {config_path}")
        else:
            new_text = existing_text
            if new_text and not new_text.endswith("\n"):
                new_text += "\n"
            if new_text.strip():
                new_text += "\n"
            new_text += "\n\n".join(blocks) + "\n"
            backup = backup_file(config_path)
            mode = stat.S_IMODE(config_path.stat().st_mode)
            write_atomic(config_path, new_text, mode)
            print(f"Backed up existing config to {backup}")
            print(f"Added {len(blocks)} configuration block(s) to {config_path}")
except (OSError, tomllib.TOMLDecodeError, ValueError) as error:
    print(f"Configuration was not changed: {error}", file=sys.stderr)
    raise SystemExit(1)

print("Next: stop any manually running gateway on port 8765 and start Vibe.")
print("Sign in with 'chatgpt-siwc:gateway', then use list_models and add")
print("[[models]] entries for your account before selecting a model with /model.")
PY
