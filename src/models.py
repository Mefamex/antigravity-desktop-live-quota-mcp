"""
Data Structures and Schema Models (src/models.py)

Mefamex Engineering Principle:
Raw responses (`raw_response`) from external/local services are preserved
untruncated; parsed fields are exposed via type-safe dataclasses.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any


@dataclass(frozen=True)
class LanguageServerEndpoint:
    """Connection details for a locally running Antigravity language_server."""

    pid: int
    csrf_token: str
    ports: list[int]


@dataclass(frozen=True)
class BucketQuota:
    """State of a single quota bucket (e.g., 5h or weekly)."""

    bucket_id: str
    display_name: str
    window: str
    remaining_fraction: float
    remaining_percent: int
    reset_time: str
    description: str = ""


@dataclass(frozen=True)
class GroupQuota:
    """Quota group for a model family (e.g., Gemini, Claude/GPT, Argon)."""

    display_name: str
    description: str
    buckets: list[BucketQuota] = field(default_factory=list)


@dataclass(frozen=True)
class BankedReset:
    """Optional banked quota reset entry returned by Antigravity 2.41+."""

    reset_id: str
    display_label: str
    expire_time: str = ""
    claimable: bool = False
    ineligible_reason: str = ""
    remaining_count: int = 0
    bucket_ids: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class QuotaReport:
    """Quota report carrying both the parsed summary and the raw response."""

    ok: bool
    gemini_weekly_pct: int
    gemini_5h_pct: int
    claude_weekly_pct: int
    claude_5h_pct: int
    argon_weekly_pct: int | None = None
    groups: list[GroupQuota] = field(default_factory=list)
    raw_response: dict[str, Any] = field(default_factory=dict)
    error: str = ""
    overage_enabled: bool = False
    banked_resets: list[BankedReset] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        """Returns a dictionary ready for JSON serialization."""
        return asdict(self)

    def format_compact(self) -> str:
        """Returns a single-line summary string."""
        if not self.ok:
            return f"Quota unavailable: {self.error}"
        base = (
            f"⚡ Gemini: {self.gemini_weekly_pct}% (Weekly) • {self.gemini_5h_pct}% (5h) | "
            f"Claude/GPT: {self.claude_weekly_pct}% (Weekly) • {self.claude_5h_pct}% (5h)"
        )
        if self.argon_weekly_pct is not None:
            base = f"{base} | Argon: {self.argon_weekly_pct}%"
        extras: list[str] = []
        active_resets = [r for r in self.banked_resets if r.claimable or r.remaining_count > 0]
        if active_resets:
            total_count = sum(max(1, r.remaining_count) for r in active_resets)
            extras.append(f"Banked resets: {total_count}")
        if self.overage_enabled:
            extras.append("Overage: ON")
        if extras:
            return f"{base} | {' • '.join(extras)}"
        return base
