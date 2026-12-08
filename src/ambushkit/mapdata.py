"""Immutable map data, separate from session state."""
from collections.abc import Mapping
from dataclasses import dataclass

from ambushkit.hexgrid import from_label, hexside_key


@dataclass(frozen=True, slots=True)
class Hex:
    """Terrain and elevation of one map hex."""
    terrain: str
    elevation: int


@dataclass(frozen=True, slots=True)
class Board:
    """Validated static board with canonical label keys."""
    id: str
    cols: str
    rows: int
    hexes: Mapping[str, Hex]
    hexsides: Mapping[str, str]
    edges: Mapping[str, tuple[str, ...]]

    @property
    def labels(self) -> tuple[str, ...]:
        """Return labels in column-then-numeric-row order."""
        return tuple(self.hexes)

    def hex_at(self, label: str) -> Hex:
        """Return hex data or reject an off-board label."""
        if label not in self.hexes:
            raise ValueError(f'Hex not on map: {label!r}')
        return self.hexes[label]

    def feature(self, a: str, b: str) -> str | None:
        """Return the feature on a shared side, if any."""
        self.hex_at(a)
        self.hex_at(b)
        return self.hexsides.get(hexside_key(from_label(a), from_label(b)))
