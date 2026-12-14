"""Shared M0 data contract between the D&D 5e deterministic kernel and adjudicator.

Keep these structures JSON-serializable so pending reaction windows, snapshots,
and deterministic replays share one canonical representation across tracks.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any, Protocol


RULESET_ID = "srd-5.2.1"


@dataclass(frozen=True)
class Command:
    """Authorized, typed command crossing from adjudicator to deterministic kernel."""

    kind: str
    actor_id: str
    args: dict[str, Any] = field(default_factory=dict)
    request_id: str | None = None
    expected_revision: int | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class RngRoll:
    """Auditable single dice roll emitted only by the kernel RNG."""

    formula: str
    rolls: tuple[int, ...]
    kept: tuple[int, ...]
    modifier: int = 0
    total: int = 0
    mode: str = "normal"  # normal | advantage | disadvantage

    def to_dict(self) -> dict[str, Any]:
        return {
            "formula": self.formula,
            "rolls": list(self.rolls),
            "kept": list(self.kept),
            "modifier": self.modifier,
            "total": self.total,
            "mode": self.mode,
        }


@dataclass(frozen=True)
class AuthoritativeEvent:
    """Committed fact produced by the kernel. Player prose may cite only these."""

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

    trigger_id: str
    kind: str  # reaction | decision
    responder_id: str
    prompt: str
    options: tuple[PendingOption, ...] = ()
    continuation: dict[str, Any] = field(default_factory=dict)
    frozen_rolls: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "trigger_id": self.trigger_id,
            "kind": self.kind,
            "responder_id": self.responder_id,
            "prompt": self.prompt,
            "options": [opt.to_dict() for opt in self.options],
            "continuation": self.continuation,
            "frozen_rolls": self.frozen_rolls,
        }


@dataclass(frozen=True)
class Resolution:
    """Canonical return value of kernel.resolve(state, command, rng)."""

    ok: bool
    state: dict[str, Any]
    events: tuple[AuthoritativeEvent, ...] = ()
    pending: PendingWindow | None = None
    reason: str = ""
    trace: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "ok": self.ok,
            "state": self.state,
            "events": [ev.to_dict() for ev in self.events],
            "pending": self.pending.to_dict() if self.pending else None,
            "reason": self.reason,
            "trace": self.trace,
        }


class DiceRng(Protocol):
    """Deterministic RNG protocol injected into kernel.resolve for reproducible tests."""

    def roll_die(self, sides: int) -> int: ...
