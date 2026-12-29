from __future__ import annotations

import json
import os
import tempfile
import uuid
from pathlib import Path
from typing import Any


class CredentialStore:
    """Store SIWC credentials without exposing them through the gateway."""

    def __init__(self, path: str | Path) -> None:
        self.path = Path(path).expanduser()

    def load(self) -> dict[str, Any]:
        try:
            with self.path.open(encoding="utf-8") as handle:
                record = json.load(handle)
        except FileNotFoundError:
            return {}
        except json.JSONDecodeError as exc:
            raise ValueError("The SIWC credential file is not valid JSON") from exc
        if not isinstance(record, dict):
            raise ValueError("The SIWC credential file must contain a JSON object")
        return record

    def save(self, record: dict[str, Any]) -> None:
        parent = self.path.parent
        parent.mkdir(parents=True, exist_ok=True)
        try:
            parent.chmod(0o700)
        except OSError:
            pass

        descriptor, temporary_name = tempfile.mkstemp(
            prefix=".siwc-credentials-", dir=parent
        )
        try:
            with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
                json.dump(record, handle, ensure_ascii=False)
                handle.flush()
                os.fsync(handle.fileno())
            os.chmod(temporary_name, 0o600)
            os.replace(temporary_name, self.path)
            os.chmod(self.path, 0o600)
        finally:
            if os.path.exists(temporary_name):
                os.unlink(temporary_name)

    def host_id(self) -> str:
        record = self.load()
        host_id = record.get("host_id")
        if not isinstance(host_id, str) or not host_id:
            host_id = f"urn:uuid:{uuid.uuid4()}"
            record["host_id"] = host_id
            self.save(record)
        return host_id

    def clear(self) -> None:
        self.path.unlink(missing_ok=True)
