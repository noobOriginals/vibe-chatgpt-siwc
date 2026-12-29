from __future__ import annotations

import os
from pathlib import Path, PurePosixPath
import subprocess
import tempfile
import tomllib
import zipfile

ROOT = Path(__file__).resolve().parents[1]
ARCHIVE = ROOT / "dist" / "release.zip"
REQUIRED = {
    "chatgpt-siwc/plugin.json",
    "chatgpt-siwc/README.md",
    "install.sh",
    "global-config.example.toml",
}
EXCLUDED_DIRECTORIES = {".venv", "__pycache__", ".data"}
EXCLUDED_FILENAMES = {
    "credentials.json",
    "gateway-state.json",
    "gateway.lock",
    "gateway.log",
}


def main() -> None:
    if not ARCHIVE.is_file():
        raise SystemExit(f"Build the distribution first: {ARCHIVE} is missing")

    with zipfile.ZipFile(ARCHIVE) as archive:
        names = archive.namelist()
        missing = REQUIRED.difference(names)
        if missing:
            raise SystemExit(f"Distribution is missing required files: {sorted(missing)}")
        for name in names:
            path = PurePosixPath(name)
            if path.is_absolute() or ".." in path.parts:
                raise SystemExit(f"Unsafe archive path: {name}")
            if any(part in EXCLUDED_DIRECTORIES for part in path.parts):
                raise SystemExit(f"Excluded directory in archive: {name}")
            if path.name in EXCLUDED_FILENAMES or any(
                part.startswith(".env") for part in path.parts
            ):
                raise SystemExit(f"Excluded credential/runtime file in archive: {name}")
            if name in {".vibe/config.toml", "curlout.txt"}:
                raise SystemExit(f"Account-specific file in archive: {name}")
        example = tomllib.loads(
            archive.read("global-config.example.toml").decode("utf-8")
        )
        if example.get("models") or "active_model" in example:
            raise SystemExit("The release example must not contain account models")

    with tempfile.TemporaryDirectory(prefix="siwc-dist-test-") as directory:
        temporary = Path(directory)
        bundle = temporary / "bundle"
        with zipfile.ZipFile(ARCHIVE) as archive:
            for name in archive.namelist():
                archive.extract(name, bundle)

        vibe_home = temporary / "vibe-home"
        environment = os.environ.copy()
        environment["VIBE_HOME"] = str(vibe_home)
        environment["HOME"] = str(temporary / "home")
        subprocess.run(
            ["bash", str(bundle / "install.sh")],
            cwd=bundle,
            env=environment,
            check=True,
        )

        config = tomllib.loads(
            (vibe_home / "config.toml").read_text(encoding="utf-8")
        )
        if len(config.get("providers", [])) != 1:
            raise SystemExit("Installer smoke test did not create one provider")
        if config.get("models", []) or "active_model" in config:
            raise SystemExit("Installer smoke test created account-specific models")
        if not (vibe_home / "plugins" / "chatgpt-siwc" / "README.md").is_file():
            raise SystemExit("Installed plugin documentation is missing")
        if (vibe_home / "plugins" / "chatgpt-siwc" / "credentials.json").exists():
            raise SystemExit("Installer copied a credential file")

    print("Distribution validation and installer smoke test passed")


if __name__ == "__main__":
    main()
