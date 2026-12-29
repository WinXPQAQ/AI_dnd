"""Shared M0 data contract between the D&D 5e deterministic kernel and adjudicator.

Aligned to #848 / #850 consensus:
  resolve(state, command, rules, rng) -> Resolution(status, state, events, pending)
  rng.draw(cursor, sides)             -> DrawResult(value, next_cursor)

All structures are JSON-serializable so pending reaction windows, RNG cursors,
snapshots, and deterministic replays share one canonical representation.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any, Literal, Protocol


RULESET_ID = "srd-5.2.1"
ResolutionStatus = Literal["committed", "pending", "rejected"]


@dataclass(frozen=True)
class Command:
    """Authorized, typed command crossing from adjudicator to deterministic kernel."""

    kind: str
    actor_id: str
    args: dict[str, Any] = field(default_factory=dict)
    request_id: str | None = None
    state_version: int | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class DrawResult:
    """Pure cursor-based dice draw result emitted by DiceRng.draw(cursor, sides)."""

    value: int
    next_cursor: int

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class RngRoll:
    """Auditable dice roll emitted only by the kernel RNG."""

    formula: str
    rolls: tuple[int, ...]
    kept: tuple[int, ...]
    modifier: int = 0
    total: int = 0
    mode: str = "normal"  # normal | advantage | disadvantage
    cursor_start: int = 0
    cursor_end: int = 0

    def to_dict(self) -> dict[str, Any]:
        return {
            "formula": self.formula,
            "rolls": list(self.rolls),
            "kept": list(self.kept),
            "modifier": self.modifier,
            "total": self.total,
            "mode": self.mode,
            "cursor_start": self.cursor_start,
            "cursor_end": self.cursor_end,
        }


@dataclass(frozen=True)
class AuthoritativeEvent:
    """Committed fact produced by the kernel. HUD and narration consume projected events."""

    kind: str
    actor_id: str | None = None
    target_id: str | None = None
    public: bool = True
    summary: str = ""
    payload: dict[str, Any] = field(default_factory=dict)
    rolls: tuple[RngRoll, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        return {
            "kind": self.kind,
            "actor_id": self.actor_id,
            "target_id": self.target_id,
            "public": self.public,
            "summary": self.summary,
            "payload": self.payload,
            "rolls": [roll.to_dict() for roll in self.rolls],
        }


@dataclass(frozen=True)
class PendingOption:
    """One legal choice presented inside an open reaction/decision window."""

    option_id: str
    label: str
    command_kind: str
    args: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class PendingWindow:
    """Serializable interrupt window (e.g. opportunity attack, Shield reaction)."""

    pending_id: str
    kind: str  # reaction | decision | awaiting_ruling
    responder_id: str
    prompt: str
    options: tuple[PendingOption, ...] = ()
    continuation: dict[str, Any] = field(default_factory=dict)
    frozen_rolls: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "pending_id": self.pending_id,
            "kind": self.kind,
            "responder_id": self.responder_id,
            "prompt": self.prompt,
            "options": [opt.to_dict() for opt in self.options],
            "continuation": self.continuation,
            "frozen_rolls": self.frozen_rolls,
        }


@dataclass(frozen=True)
class Resolution:
    """Canonical return value of resolve(state, command, rules, rng)."""

    status: ResolutionStatus
    state: dict[str, Any]
    events: tuple[AuthoritativeEvent, ...] = ()
    pending: PendingWindow | None = None
    reason: str = ""
    trace: dict[str, Any] = field(default_factory=dict)

    @property
    def ok(self) -> bool:
        return self.status != "rejected"

    def to_dict(self) -> dict[str, Any]:
        return {
            "status": self.status,
            "state": self.state,
            "events": [ev.to_dict() for ev in self.events],
            "pending": self.pending.to_dict() if self.pending else None,
            "reason": self.reason,
            "trace": self.trace,
        }


class DiceRng(Protocol):
    """Pure cursor-based deterministic RNG protocol for reproducible replay."""

    def draw(self, cursor: int, sides: int) -> DrawResult: ...
