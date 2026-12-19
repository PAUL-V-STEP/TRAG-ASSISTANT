"""Контекст одного пользовательского запроса."""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any


@dataclass
class RequestContext:
    request_no: int
    session_id: str
    source: str = "console"
    user_id: str | None = None
    username: str | None = None
    tracer: Any = None
    memory: Any = None
    request_uuid: str = field(default_factory=lambda: str(uuid.uuid4()))
    created_utc: str = field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat()
    )
    request_log_id: int | None = None

    @property
    def origin(self) -> str:
        return "eval" if self.source == "eval" else "request"
