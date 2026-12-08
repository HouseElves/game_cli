"""Pure movement and stance planning; the engine will apply accepted plans."""
from collections.abc import Collection, Sequence
from dataclasses import dataclass

from ambushkit.content import ContentPack
from ambushkit.hexgrid import from_label, neighbor, to_label

_STANCES = ('stand', 'crouch', 'prone')


@dataclass(frozen=True, slots=True)
class MovePlan:
    """An executable prefix of a fully validated requested route."""
    path: tuple[str, ...]
    step_costs: tuple[int, ...]

    @property
    def cost(self) -> int:
        """Return MP cost of the executable prefix."""
        return sum(self.step_costs)


def standing_cost(pack: ContentPack, origin: str, destination: str) -> int:
    """Return terrain entry cost plus any applicable crossed-side surcharge."""
    source = pack.board.hex_at(origin)
    target = pack.board.hex_at(destination)
    feature = pack.board.feature(origin, destination)
    cost = pack.tables['terrain'][target.terrain]['mp']
    if feature is not None:
        rule = pack.tables['hexsides'][feature]
        if not rule.get('uphill_only', False) or target.elevation > source.elevation:
            cost += rule['mp']
    return cost


def _budget(mpa: int | None, spent: int) -> None:
    if type(spent) is not int or spent < 0 or (mpa is not None and (type(mpa) is not int or spent > mpa)):
        raise ValueError('Invalid movement budget')


def plan_move(pack: ContentPack, origin: str, directions: Sequence[int], *, stance: str,
              mpa: int | None, spent: int = 0, opponents: Collection[str] = ()) -> MovePlan:
    """Validate the entire route, then truncate at an opposing occupant in Rounds.

    mpa=None denotes Operations (no MP accounting). No game state is mutated.
    Paragraph-triggered interruption is the caller's responsibility.
    """
    _budget(mpa, spent)
    pack.board.hex_at(origin)
    if stance not in ('stand', 'crouch') or not directions:
        raise ValueError('Movement requires standing/crouching and a nonempty route')
    if mpa is not None and stance == 'crouch' and (len(directions) != 1 or spent != 0):
        raise ValueError('A crawl requires exactly one hex and the full MPA')
    path, costs = [], []
    current = origin
    for direction in directions:
        target = to_label(neighbor(from_label(current), direction))
        pack.board.hex_at(target)
        cost = 0 if mpa is None else mpa if stance == 'crouch' else standing_cost(pack, current, target)
        path.append(target)
        costs.append(cost)
        current = target
    if mpa is not None and spent + sum(costs) > mpa:
        raise ValueError('Insufficient movement points for requested route')
    if mpa is not None:
        for index, label in enumerate(path):
            if label in opponents:
                path, costs = path[:index + 1], costs[:index + 1]
                break
    return MovePlan(tuple(path), tuple(costs))


def change_stance(pack: ContentPack, current: str, target: str, *, mpa: int | None,
                  spent: int, free: bool) -> tuple[int, bool]:
    """Return new MP spent and free-change availability; reject invalid changes."""
    _budget(mpa, spent)
    if current not in _STANCES or target not in _STANCES:
        raise ValueError('Invalid stance')
    if current == target or mpa is None:
        return spent, free
    if free:
        return spent, False
    cost = spent + pack.tables['stance_change_mp']
    if cost > mpa:
        raise ValueError('Insufficient MP for stance change')
    return cost, False
