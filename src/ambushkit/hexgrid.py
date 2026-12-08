"""Flat-top odd-q hex geometry, independent of map bounds."""
import re

Coord = tuple[int, int]
_DIRECTIONS = ((0, -1), (1, -1), (1, 0), (0, 1), (-1, 1), (-1, 0))


def from_label(label: str) -> Coord:
    """Convert a canonical single-column label to axial coordinates."""
    if not isinstance(label, str) or not re.fullmatch(r'[A-Z][1-9][0-9]*', label):
        raise ValueError(f'Invalid hex label: {label!r}')
    q = ord(label[0]) - ord('A')
    return q, int(label[1:]) - 1 - q // 2


def to_label(coord: Coord) -> str:
    """Convert axial coordinates to a canonical board label."""
    q, r = coord
    row = r + q // 2 + 1
    if not 0 <= q < 26 or row < 1:
        raise ValueError(f'Coordinate outside label space: {coord!r}')
    return f'{chr(ord("A") + q)}{row}'


def neighbor(coord: Coord, direction: int) -> Coord:
    """Return the neighbor in a numbered direction, clockwise from north."""
    if type(direction) is not int or not 1 <= direction <= 6:
        raise ValueError(f'Invalid direction: {direction!r}')
    dq, dr = _DIRECTIONS[direction - 1]
    return coord[0] + dq, coord[1] + dr


def distance(a: Coord, b: Coord) -> int:
    """Return cube-metric distance between axial coordinates."""
    dq, dr = a[0] - b[0], a[1] - b[1]
    return max(abs(dq), abs(dr), abs(dq + dr))


def hexside_key(a: Coord, b: Coord) -> str:
    """Return the canonical key for an adjacent pair."""
    if distance(a, b) != 1:
        raise ValueError('Hexside endpoints must be adjacent')
    return '|'.join(sorted((to_label(a), to_label(b))))
