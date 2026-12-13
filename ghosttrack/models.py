"""Shared data model.

One `Finding` is one claim plus its evidence. Renderers never invent data
that is not present here.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from typing import Any


def utcnow() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


class Status:
    FOUND = "found"
    NOT_FOUND = "not_found"
    UNKNOWN = "unknown"
    ERROR = "error"
    SKIPPED = "skipped"


class Confidence:
    CONFIRMED = "confirmed"   # two independent sources, or direct verification
    FIRM = "firm"             # directly observed from a single source
    TENTATIVE = "tentative"   # indirect indication only


@dataclass
class Finding:
    kind: str                      # username | ip | phone | email | domain
    key: str                       # the target that was tested
    source: str                    # site, provider, or record type
    status: str = Status.UNKNOWN
    url: str = ""
    confidence: str = Confidence.FIRM
    data: dict[str, Any] = field(default_factory=dict)
    note: str = ""
    evidence: dict[str, Any] = field(default_factory=dict)
    ts: str = field(default_factory=utcnow)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class Report:
    """One run's result, ready for any output format."""

    query: str
    module: str
    findings: list[Finding] = field(default_factory=list)
    meta: dict[str, Any] = field(default_factory=dict)

    def add(self, finding: Finding) -> None:
        self.findings.append(finding)

    def extend(self, findings: list[Finding]) -> None:
        self.findings.extend(findings)

    @property
    def found(self) -> list[Finding]:
        return [f for f in self.findings if f.status == Status.FOUND]

    @property
    def errors(self) -> list[Finding]:
        return [f for f in self.findings if f.status == Status.ERROR]

    def counts(self) -> dict[str, int]:
        out: dict[str, int] = {}
        for finding in self.findings:
            out[finding.status] = out.get(finding.status, 0) + 1
        return out

    def to_dict(self) -> dict[str, Any]:
        return {
            "query": self.query,
            "module": self.module,
            "generated_at": utcnow(),
            "counts": self.counts(),
            "meta": self.meta,
            "findings": [f.to_dict() for f in self.findings],
        }
