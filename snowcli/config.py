"""Configuration loading: env vars + optional YAML config file."""

import os
from pathlib import Path
from typing import Any

import yaml


# ── Default values ──────────────────────────────────────────────────

_DEFAULTS: dict[str, Any] = {
    "snowcli_default_permission_mode": "plan",
    "snowcli_process_timeout_sec": 600,
    "snowcli_idle_timeout_sec": 1800,
    "snowcli_log_level": "info",
    "snowcli_http_prompt_port": 8765,
}


# ── Config path ─────────────────────────────────────────────────────

def _config_path() -> Path:
    """Return the path to the user config file."""
    default = Path.home() / ".snowcli" / "config.yaml"
    return Path(os.environ.get("SNOWCLI_CONFIG", str(default)))


# ── Loading ─────────────────────────────────────────────────────────

_config_cache: dict[str, Any] | None = None


def _load_yaml_config() -> dict[str, Any]:
    """Load optional YAML config file, returning empty dict if missing."""
    path = _config_path()
    if not path.exists():
        return {}
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = yaml.safe_load(f)
            if isinstance(data, dict):
                return data
    except Exception:
        pass
    return {}


def get(key: str, default: str | None = None) -> str:
    """Get a config value, resolved from env vars (primary) → YAML config → defaults."""
    env_key = key.upper()
    env_val = os.environ.get(env_key)
    if env_val is not None:
        return env_val

    global _config_cache
    if _config_cache is None:
        _config_cache = _load_yaml_config()

    # YAML keys may be kebab-case; try exact + converted forms
    for candidate in (key, key.replace("_", "-")):
        val = _config_cache.get(candidate)
        if val is not None:
            return str(val)

    return os.environ.get(env_key, default or _DEFAULTS.get(key, ""))


def get_int(key: str, default: int = 0) -> int:
    """Get an integer config value."""
    val = get(key)
    try:
        return int(val)
    except (ValueError, TypeError):
        return default


def get_str_list(key: str, default: list[str] | None = None) -> list[str]:
    """Get a comma-separated list from env vars."""
    val = os.environ.get(key.upper())
    if val:
        return [x.strip() for x in val.split(",") if x.strip()]
    return default or []
