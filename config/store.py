"""JSON-backed configuration store using platformdirs."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from platformdirs import user_config_dir

_DEFAULTS: dict[str, Any] = {
    "output_folder": "",       # Linux: path to write clipboard content into
    "watch_folder": "",        # macOS: path to watch for incoming clipboard content
    "poll_interval_ms": 500,   # Linux clipboard poll interval
    "show_notifications": True,
}


class ConfigStore:
    """Persistent per-machine JSON config file."""

    def __init__(self) -> None:
        config_dir = Path(user_config_dir("klipshare", appauthor=False))
        config_dir.mkdir(parents=True, exist_ok=True)
        self._path = config_dir / "config.json"
        self._data: dict[str, Any] = dict(_DEFAULTS)
        self._load()

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def get(self, key: str) -> Any:
        return self._data.get(key, _DEFAULTS.get(key))

    def set(self, key: str, value: Any) -> None:
        self._data[key] = value
        self._save()

    # ------------------------------------------------------------------
    # Internal
    # ------------------------------------------------------------------

    def _load(self) -> None:
        if self._path.exists():
            try:
                stored = json.loads(self._path.read_text(encoding="utf-8"))
                self._data.update(stored)
            except (json.JSONDecodeError, OSError):
                pass

    def _save(self) -> None:
        self._path.write_text(
            json.dumps(self._data, indent=2), encoding="utf-8"
        )
