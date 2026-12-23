"""Shared configuration management stored outside the git repository."""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

from .paths import get_base_data_dir

DEFAULT_CONFIG: dict[str, Any] = {
    "theme": "dark",
    "language": "tr",
    "ollama_url": "http://127.0.0.1:11434",
    "ollama_model": "",
    "openai_api_key": "",
    "openai_base_url": "https://api.openai.com/v1",
    "openai_model": "gpt-4o-mini",
    "gemini_api_key": "",
    "gemini_model": "gemini-2.0-flash",
    "groq_api_key": "",
    "groq_model": "llama-3.3-70b-versatile",
    "whisper_model": "small",
    "whisper_device": "cpu",
    "whisper_compute_type": "int8",
    "default_output_dir": str(Path.home() / "Downloads" / "myTools_Output"),
}


def get_config_path() -> Path:
    return get_base_data_dir() / "config.json"


def load_config() -> dict[str, Any]:
    """Load merged user configuration with environment variable overrides."""
    cfg = dict(DEFAULT_CONFIG)
    path = get_config_path()
    if path.is_file():
        try:
            stored = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(stored, dict):
                cfg.update(stored)
        except Exception:
            pass

    # Environment variable overrides when local keys are blank
    env_map = {
        "openai_api_key": "OPENAI_API_KEY",
        "gemini_api_key": "GEMINI_API_KEY",
        "groq_api_key": "GROQ_API_KEY",
        "ollama_url": "OLLAMA_HOST",
    }
    for cfg_key, env_key in env_map.items():
        env_val = os.environ.get(env_key)
        if env_val and not cfg.get(cfg_key):
            cfg[cfg_key] = env_val
    return cfg


def save_config(updates: dict[str, Any]) -> dict[str, Any]:
    """Persist partial config updates to local config.json."""
    cfg = load_config()
    for k, v in updates.items():
        if v is not None:
            cfg[k] = v
    path = get_config_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(cfg, indent=2, ensure_ascii=False), encoding="utf-8")
    return cfg


def redact_config(cfg: dict[str, Any]) -> dict[str, Any]:
    """Return a copy of config with API keys masked for safe UI display."""
    safe = dict(cfg)
    for key in ("openai_api_key", "gemini_api_key", "groq_api_key"):
        val = safe.get(key) or ""
        if len(val) > 8:
            safe[f"{key}_masked"] = f"{val[:4]}...{val[-4:]}"
            safe[f"{key}_set"] = True
        elif val:
            safe[f"{key}_masked"] = "****"
            safe[f"{key}_set"] = True
        else:
            safe[f"{key}_masked"] = ""
            safe[f"{key}_set"] = False
        safe[key] = ""
    return safe
