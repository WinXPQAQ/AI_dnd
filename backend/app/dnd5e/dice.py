"""Server-owned dice and auditable, cursor-addressable rolls."""

from dataclasses import dataclass
from hashlib import sha256
import hmac
import re

from .types import DiceRng, DrawResult, RngRoll


@dataclass(frozen=True)
class SeededRng:
    """A private per-save seed with a version-stable draw sequence."""

    seed: bytes

    def draw(self, cursor: int, sides: int) -> DrawResult:
        if type(cursor) is not int or cursor < 0 or type(sides) is not int or not 2 <= sides <= 1000:
            raise ValueError("invalid dice draw")
        limit = 2**256 - 2**256 % sides
        counter = 0
        while True:
            digest = hmac.new(self.seed, f"dnd5e:{cursor}:{counter}".encode(), sha256).digest()
            value = int.from_bytes(digest, "big")
            if value < limit:
                return DrawResult(value % sides + 1, cursor + 1)
            counter += 1


@dataclass
class Roller:
    rng: DiceRng
    cursor: int

    def _die(self, sides: int) -> int:
        result = self.rng.draw(self.cursor, sides)
        if (type(result.value) is not int or not 1 <= result.value <= sides
                or type(result.next_cursor) is not int or result.next_cursor <= self.cursor):
            raise ValueError("RNG returned an invalid draw")
        self.cursor = result.next_cursor
        return result.value

    def d20(self, modifier: int = 0, *, advantage=False, disadvantage=False) -> RngRoll:
        start = self.cursor
        mode = "normal"
        if bool(advantage) != bool(disadvantage):
            mode = "advantage" if advantage else "disadvantage"
        rolls = tuple(self._die(20) for _ in range(1 if mode == "normal" else 2))
        kept = (max(rolls) if mode == "advantage" else min(rolls),)
        return RngRoll("1d20", rolls, kept, modifier, kept[0] + modifier, mode, start, self.cursor)

    def dice(self, formula: str, *, critical=False, extra_dice=0) -> RngRoll:
        start = self.cursor
        match = re.fullmatch(r"([1-9][0-9]?)d([1-9][0-9]{0,3})([+-][0-9]{1,4})?", formula)
        if not match:
            raise ValueError("invalid dice formula")
        count, sides = int(match[1]) + extra_dice, int(match[2])
        modifier = int(match[3] or 0)
        count *= 2 if critical else 1
        if not 1 <= count <= 200 or not 2 <= sides <= 1000:
            raise ValueError("dice formula exceeds supported bounds")
        rolls = tuple(self._die(sides) for _ in range(count))
        return RngRoll(f"{count}d{sides}", rolls, rolls, modifier, sum(rolls) + modifier,
                       cursor_start=start, cursor_end=self.cursor)
