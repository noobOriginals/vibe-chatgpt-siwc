from __future__ import annotations

import json
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PLUGIN = ROOT / ".vibe" / "plugins" / "chatgpt-siwc"
DIST = ROOT / "dist"
EXCLUDED_DIRECTORIES = {".venv", "__pycache__", ".data"}
EXCLUDED_FILES = {"gateway-state.json", "gateway.lock", "gateway.log"}


def main() -> None:
    manifest = json.loads((PLUGIN / "plugin.json").read_text(encoding="utf-8"))
    version = manifest["version"]
    DIST.mkdir(parents=True, exist_ok=True)
    archive_path = DIST / "release.zip"
    with zipfile.ZipFile(archive_path, "w", zipfile.ZIP_DEFLATED) as archive:
        for path in sorted(PLUGIN.rglob("*")):
            if not path.is_file():
                continue
            relative = path.relative_to(PLUGIN)
            if any(part in EXCLUDED_DIRECTORIES for part in relative.parts):
                continue
            if path.name in EXCLUDED_FILES or path.suffix in {".pyc", ".pyo"}:
                continue
            archive.write(path, Path("chatgpt-siwc") / relative)
        archive.write(ROOT / "DISTRIBUTION.md", "INSTALL.md")
        archive.write(ROOT / "README.md", "README.md")
        archive.write(ROOT / "install.sh", "install.sh")
        archive.write(ROOT / "vibe-global.example.toml", "global-config.example.toml")
    print(f"{archive_path} (plugin {version})")


if __name__ == "__main__":
    main()
