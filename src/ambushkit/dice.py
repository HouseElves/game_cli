"""Decimal dice with deterministic priority and explicit suspension."""
from collections import deque
from collections.abc import Callable, Generator, Iterable
from dataclasses import dataclass
from random import Random


@dataclass(frozen=True, slots=True)
class NeedDice:
    """Outstanding dice count and purpose of the current request."""
    count: int
    purpose: str


@dataclass(frozen=True, slots=True)
class Draw:
    """One consumed die, with its provenance."""
    value: int
    purpose: str
    source: str


class DiceSource:
    """Serve forced values first, then manual input or a seeded PRNG."""

    def __init__(self, on_draw: Callable[[Draw], None]) -> None:
        self.mode = 'manual'
        self.seed: int | None = None
        self._rng: Random | None = None
        self._bank: deque[tuple[int, str]] = deque()
        self._on_draw = on_draw
        self._partial: tuple[int, ...] = ()

    def configure(self, seed: int | None) -> None:
        """Switch modes; retain any unconsumed forced values."""
        self.seed = seed
        self.mode = 'manual' if seed is None else 'rng'
        self._rng = None if seed is None else Random(seed)

    def push(self, values: Iterable[int], *, manual: bool = False) -> None:
        """Validate the whole batch before adding any values."""
        batch = tuple(values)
        if not batch or any(type(value) is not int or not 0 <= value <= 9 for value in batch):
            raise ValueError('Dice must be integers from 0 to 9')
        self._bank.extend((value, 'manual' if manual else 'forced') for value in batch)

    def roll(self, count: int, purpose: str) -> Generator[NeedDice, None, tuple[int, ...]]:
        """Consume dice in order; yield only the outstanding request."""
        if type(count) is not int or count < 1 or not isinstance(purpose, str) or not purpose:
            raise ValueError('A dice request requires a positive count and purpose')
        values = []
        while len(values) < count:
            if self._bank:
                value, source = self._bank.popleft()
            elif self._rng is not None:
                value, source = self._rng.randrange(10), 'rng'
            else:
                self._partial = tuple(values)
                yield NeedDice(count - len(values), purpose)
                continue
            values.append(value)
            self._on_draw(Draw(value, purpose, source))
        self._partial = ()
        return tuple(values)

    @property
    def remaining(self) -> int:
        """Return the unconsumed bank length."""
        return len(self._bank)

    def snapshot(self) -> dict:
        """Return detached full dice state (privileged)."""
        return {'mode': self.mode, 'seed': self.seed, 'bank': list(self._bank),
                'partial': list(self._partial), 'rng_state': None if self._rng is None else self._rng.getstate()}
