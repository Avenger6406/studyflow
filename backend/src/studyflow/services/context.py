"""Application-wide services, created once per process and injected into routes."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from studyflow.config import Settings
from studyflow.db import Database
from studyflow.security.ratelimit import RateLimiter
from studyflow.security.tokens import KeyBox

RECORDINGS_DIR = Path(__file__).resolve().parent.parent / "ai" / "recordings"


def _utcnow() -> datetime:
    return datetime.now(UTC)


@dataclass
class AppContext:
    settings: Settings
    db: Database
    limiter: RateLimiter = field(default_factory=RateLimiter)
    clock: Callable[[], datetime] = _utcnow
    recordings_dir: Path = RECORDINGS_DIR

    def __post_init__(self) -> None:
        self.keybox = KeyBox(self.settings.secret_key.get_secret_value())

    def now(self) -> datetime:
        return self.clock()

    def today_in(self, timezone: str) -> date:
        return self.now().astimezone(ZoneInfo(timezone)).date()
