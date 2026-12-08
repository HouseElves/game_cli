"""Test-only dense-sampling LOS reference; independent of production coordinates."""

from math import sqrt, hypot, floor, ceil


def axial(label: str) -> tuple[int, int]:
    q = ord(label[0]) - ord('A')
    return q, int(label[1:]) - 1 - q // 2


def center(label: str) -> tuple[float, float]:
    q, r = axial(label)
    return 1.5 * q, sqrt(3) * (r + q / 2)


def nearest(x: float, y: float) -> str:
    q = 2 * x / 3
    r = y / sqrt(3) - q / 2
    s = -q - r
    iq, ir, iz = round(q), round(r), round(s)
    errors = abs(iq - q), abs(ir - r), abs(iz - s)
    if errors[0] >= max(errors[1:]):
        iq = -ir - iz
    elif errors[1] >= errors[2]:
        ir = -iq - iz
    return f'{chr(ord("A") + iq)}{ir + iq // 2 + 1}'


def distance(a: str, b: str) -> int:
    q, r = axial(a)
    u, v = axial(b)
    return max(abs(q-u), abs(r-v), abs(q+r-u-v))


def traces(a: str, b: str, steps: int = 1024) -> tuple[list[str], list[str]]:
    if a == b:
        return [a], [a]
    x, y = center(a)
    u, v = center(b)
    dx, dy = u - x, v - y
    length = hypot(dx, dy)
    result = []
    for sign in (-1, 1):
        ox, oy = -dy / length * sign * 1e-6, dx / length * sign * 1e-6
        chain = []
        # Uniform sampling alone skips O(epsilon)-wide vertex grazes. Enrich it
        # with a sample in every interval between infinite lattice-side lines.
        # These three linear forms are integral on every hex side; extra lines
        # inside cells are harmless. This is global point classification, not a
        # neighbor walk or a call to any production geometry code.
        q0, q1 = 2 * (x + ox) / 3, 2 * (u + ox) / 3
        r0, r1 = (y + oy) / sqrt(3) - q0 / 2, (v + oy) / sqrt(3) - q1 / 2
        cuts = {0.0, 1.0}
        for start, end in ((q0 + 2*r0, q1 + 2*r1), (2*q0 + r0, 2*q1 + r1), (q0-r0, q1-r1)):
            if abs(end - start) < 1e-12:
                continue
            for line in range(floor(min(start, end)), ceil(max(start, end)) + 1):
                t = (line - start) / (end - start)
                if 0 < t < 1:
                    cuts.add(t)
        bounds = sorted(cuts)
        samples = {i / steps for i in range(steps + 1)}
        samples.update((lo + hi) / 2 for lo, hi in zip(bounds, bounds[1:]) if hi - lo > 1e-12)
        for t in sorted(samples):
            label = nearest(x + dx * t + ox, y + dy * t + oy)
            if not chain or chain[-1] != label:
                chain.append(label)
        result.append(chain)
    return result[0], result[1]


def visible(a: str, b: str, board: dict, tables: dict) -> bool:
    labels = {f'{c}{r}' for c in board['cols'] for r in range(1, board['rows'] + 1)}
    def elevation(h):
        return board['hexes'].get(h, {}).get('elevation', board['default_elevation'])
    def blocks(h):
        terrain = board['hexes'].get(h, {}).get('terrain', board['default_terrain'])
        return tables['terrain'][terrain]['blocks_los']
    ea, eb = elevation(a), elevation(b)
    lo, hi = sorted((ea, eb))
    high = a if ea > eb else b
    def blocked(chain):
        for h in chain[1:-1]:
            if h not in labels:
                continue
            level = elevation(h)
            if level > hi:
                return True
            if blocks(h):
                if ea == eb and level >= ea:
                    return True
                if ea != eb and any(distance(h, p) == 1 and level >= elevation(p) for p in (a, b)):
                    return True
        for p, q in zip(chain, chain[1:]):
            if p not in labels or q not in labels:
                continue
            feature = board['hexsides'].get('|'.join(sorted((p, q))))
            if feature == 'crest':
                return True
            if ea != eb and feature == 'embankment' and high not in (p, q) and max(elevation(p), elevation(q)) > lo:
                return True
        return False
    return not all(blocked(chain) for chain in traces(a, b))
