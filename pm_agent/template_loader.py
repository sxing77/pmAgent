"""Small template loader and renderer."""

from __future__ import annotations

from collections import defaultdict
from importlib import resources
from typing import Any


def load_template(name: str) -> str:
    """Load a packaged template by file name."""
    return resources.files("pm_agent.templates").joinpath(name).read_text(encoding="utf-8")


def render_template(name: str, **values: Any) -> str:
    """Render a simple `{placeholder}` template."""
    template = load_template(name)
    safe_values = defaultdict(str, {key: str(value) for key, value in values.items()})
    return template.format_map(safe_values)
