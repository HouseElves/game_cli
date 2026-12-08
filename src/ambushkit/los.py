"""Trace nudged segments by walking successive hexside intersections (SPEC §9)."""
from math import hypot, sqrt

from ambushkit.content import ContentPack
from ambushkit.hexgrid import Coord, distance, from_label, neighbor

_EPSILON = 1e-6


def _center(coord: Coord) -> tuple[float, float]:
    q, r = coord
    return 1.5 * q, sqrt(3) * (r + q / 2)


def _walk(a: Coord, b: Coord, sign: int) -> list[Coord]:
    """Intersect the current hex's six bisector planes; cross the earliest exit."""
    if a == b:
        return [a]
    x, y = _center(a)
    u, v = _center(b)
    dx, dy = u - x, v - y
    length = hypot(dx, dy)
    x -= sign * _EPSILON * dy / length
    y += sign * _EPSILON * dx / length
    current, chain, previous_t = a, [a], 0.0
    # A segment can cross at most O(distance) cells. Guard numerical failure.
    for _ in range(3 * distance(a, b) + 6):
        if current == b:
            return chain
        cx, cy = _center(current)
        exits = []
        for direction in range(1, 7):
            other = neighbor(current, direction)
            ox, oy = _center(other)
            nx, ny = ox - cx, oy - cy
            speed = dx * nx + dy * ny
            if speed <= 1e-12:
                continue
            # The shared side is (p-c) dot n = |n|²/2.
            t = ((nx * nx + ny * ny) / 2 - (x - cx) * nx - (y - cy) * ny) / speed
            if t > previous_t + 1e-12:
                exits.append((t, other))
        if not exits:
            break
        previous_t, current = min(exits)
        if previous_t >= 1:
            break
        chain.append(current)
    raise ArithmeticError(f'LOS walker failed to reach {b} from {a}')


def _trace_label(coord: Coord) -> str:
    # Off-map grazes retain diagnostic labels (e.g. A0), not valid board labels.
    q, r = coord
    return f'{chr(ord("A") + q)}{r + q // 2 + 1}'


def traces(pack: ContentPack, a: str, b: str) -> tuple[list[str], list[str]]:
    """Return both ordered chains, including any off-map slivers."""
    pack.board.hex_at(a)
    pack.board.hex_at(b)
    start, end = from_label(a), from_label(b)
    return ([_trace_label(c) for c in _walk(start, end, -1)],
            [_trace_label(c) for c in _walk(start, end, 1)])


def _blocked(pack: ContentPack, chain: list[str], a: str, b: str) -> bool:
    board = pack.board
    ea, eb = board.hex_at(a).elevation, board.hex_at(b).elevation
    lo, hi = min(ea, eb), max(ea, eb)
    high = a if ea > eb else b
    for label in chain[1:-1]:
        if label not in board.hexes:
            continue
        tile = board.hex_at(label)
        if tile.elevation > hi:
            return True
        if not pack.tables['terrain'][tile.terrain]['blocks_los']:
            continue
        if ea == eb and tile.elevation >= ea:
            return True
        if ea != eb and any(distance(from_label(label), from_label(p)) == 1 and tile.elevation >= level
                            for p, level in ((a, ea), (b, eb))):
            return True
    for p, q in zip(chain, chain[1:]):
        if p not in board.hexes or q not in board.hexes:
            continue
        feature = board.feature(p, q)
        if feature == 'crest':
            return True
        if (ea != eb and feature == 'embankment' and high not in (p, q)
                and max(board.hex_at(p).elevation, board.hex_at(q).elevation) > lo):
            return True
    return False


def visible(pack: ContentPack, a: str, b: str) -> bool:
    """Return true when either nudged LOS trace is unobstructed."""
    return not all(_blocked(pack, chain, a, b) for chain in traces(pack, a, b))
