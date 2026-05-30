"""Configuration for OpenAI-compatible LLM providers."""

from __future__ import annotations

import os
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Optional

import yaml


def _resolve_config_dir() -> Path:
    env_dir = os.environ.get("PM_AGENT_CONFIG_DIR")
    if env_dir:
        return Path(env_dir)
    cwd_config = Path.cwd() / ".pm-agent" / "config.yaml"
    if cwd_config.exists():
        return Path.cwd() / ".pm-agent"
    return Path.home() / ".pm_agent"


CONFIG_DIR = _resolve_config_dir()
CONFIG_FILE = CONFIG_DIR / "config.yaml"


@dataclass
class ProviderConfig:
    api_key: Optional[str] = None
    base_url: Optional[str] = None
    model: Optional[str] = None
    timeout: Optional[float] = None


class ConfigError(RuntimeError):
    """Raised when LLM config is missing or invalid."""


def load_config() -> ProviderConfig:
    if not CONFIG_FILE.exists():
        return ProviderConfig()
    try:
        raw = yaml.safe_load(CONFIG_FILE.read_text(encoding="utf-8")) or {}
    except Exception:
        return ProviderConfig()
    provider = raw.get("provider", raw)
    if not isinstance(provider, dict):
        return ProviderConfig()
    return ProviderConfig(
        api_key=provider.get("api_key"),
        base_url=provider.get("base_url"),
        model=provider.get("model"),
        timeout=float(provider["timeout"]) if provider.get("timeout") else None,
    )


def save_config(provider: ProviderConfig) -> None:
    CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    raw = {"provider": {k: v for k, v in asdict(provider).items() if v}}
    CONFIG_FILE.write_text(yaml.safe_dump(raw, allow_unicode=True, sort_keys=False), encoding="utf-8")


def set_config(*, api_key: str = "", base_url: str = "", model: str = "", timeout: Optional[float] = None) -> ProviderConfig:
    provider = load_config()
    if api_key:
        provider.api_key = api_key
    if base_url:
        provider.base_url = base_url
    if model:
        provider.model = model
    if timeout is not None:
        provider.timeout = timeout
    save_config(provider)
    return provider


def resolve_provider() -> ProviderConfig:
    provider = load_config()
    resolved = ProviderConfig(
        api_key=os.environ.get("PM_AGENT_API_KEY") or provider.api_key,
        base_url=os.environ.get("PM_AGENT_BASE_URL") or provider.base_url,
        model=os.environ.get("PM_AGENT_MODEL") or provider.model,
        timeout=float(os.environ["PM_AGENT_TIMEOUT"]) if os.environ.get("PM_AGENT_TIMEOUT") else provider.timeout,
    )
    missing = []
    if not resolved.api_key:
        missing.append("api_key")
    if not resolved.base_url:
        missing.append("base_url")
    if not resolved.model:
        missing.append("model")
    if missing:
        raise ConfigError(
            "缺少 LLM 配置: "
            + ", ".join(missing)
            + "。可用 pm-agent config set 或 PM_AGENT_API_KEY/PM_AGENT_BASE_URL/PM_AGENT_MODEL 配置。"
        )
    return resolved
