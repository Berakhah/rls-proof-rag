"""What every runner returns."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True)
class Finding:
    tool: str
    check_id: str
    object: str          # "schema.name"
    level: str
    raw: dict[str, Any]

    @property
    def key(self) -> tuple[str, str, str]:
        return self.tool, self.check_id, self.object


@dataclass
class ToolResult:
    tool: str
    status: str                                   # "ok", "inapplicable" or "error"
    findings: list[Finding] = field(default_factory=list)
    probed: int = 0
    skipped: int = 0
    error: str = ""
    skip_reasons: list[Any] = field(default_factory=list)
