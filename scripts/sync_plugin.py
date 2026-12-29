from __future__ import annotations

import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "siwc_gateway"
DESTINATION = (
    ROOT
    / ".vibe"
    / "plugins"
    / "chatgpt-siwc"
    / "python"
    / "siwc_gateway"
)


def main() -> None:
    DESTINATION.mkdir(parents=True, exist_ok=True)
    for source in sorted(SOURCE.glob("*.py")):
        shutil.copy2(source, DESTINATION / source.name)
        print(f"synced {source.name}")


if __name__ == "__main__":
    main()
