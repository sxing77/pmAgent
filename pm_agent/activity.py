"""Activity logging for PM Agent workflows."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterable, List


def now_iso() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


@dataclass(frozen=True)
class ActivityEvent:
    timestamp: str
    action: str
    message: str


class ActivityLog:
    """Append-only log stored in `.pmmemory/activity.log`."""

    def __init__(self, path: Path):
        self.path = path

    def append(self, action: str, message: str) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        safe_message = " ".join(str(message).splitlines()).strip()
        line = f"{now_iso()}\t{action}\t{safe_message}\n"
        with self.path.open("a", encoding="utf-8") as f:
            f.write(line)

    def tail(self, limit: int = 50) -> List[ActivityEvent]:
        if not self.path.exists():
            return []
        lines = self.path.read_text(encoding="utf-8").splitlines()
        events: List[ActivityEvent] = []
        for line in lines[-max(limit, 1) :]:
            parts = line.split("\t", 2)
            if len(parts) != 3:
                continue
            events.append(ActivityEvent(timestamp=parts[0], action=parts[1], message=parts[2]))
        return events
