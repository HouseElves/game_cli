"""Pure combat calculations and suspendable resolution shared by both sides."""
from collections.abc import Mapping, Generator
from dataclasses import dataclass
from typing import Any, Protocol
from ambushkit.dice import DiceSource, NeedDice


def fire_number(tables: Mapping, **context: Any) -> int:
    """Compute the synthetic stand-in fire number."""
    mods = tables['modifiers']
    base = next(b['base'] for b in tables['weapons'][context['weapon']] if context['range'] <= b['max_range'])
    return (base + context['ws'] + mods['target_stance'][context['target_stance']]
            + (mods['target_in_blocking_terrain'] if context['target_terrain'] in ('woods', 'brush', 'rough') else 0)
            + (mods['long_range']['mod'] if context['range'] > mods['long_range']['beyond'] else 0)
            + context['shooter_wounds'] * mods['shooter_wounded'])


def hits(number: int, roll: int) -> bool:
    """Apply unconditional decimal-die extremes."""
    return roll == 0 or (roll != 9 and roll <= number)


def damage(tables: Mapping, ds: int, wounds: int, die: int) -> dict[str, Any]:
    """Return the synthetic damage result without mutating state."""
    outcome = next(v for k, v in tables['damage'].items() if int(k.split('-')[0]) <= die <= int(k.split('-')[-1]))
    killed = outcome == 'kill' or wounds >= ds
    return {'outcome': outcome, 'wounds': wounds + int(outcome == 'wound' and not killed), 'killed': killed}


@dataclass(frozen=True)
class FireContext:
    shooter: str
    target: str
    weapon: str
    ws: int
    range: int
    target_stance: str
    target_terrain: str
    shooter_wounds: int
    wounds: int
    ds: int
    style: str = 'aimed'
    others: tuple[tuple[str, int], ...] = ()


class FireResolver(Protocol):
    """Resolve a validated shot, consuming only requested dice and returning events."""
    def resolve(self, ctx: FireContext, dice: DiceSource) -> Generator[NeedDice, None, list[tuple]]: ...


class StandinResolver:
    """Original synthetic rules retained for unchanged acceptance fixtures."""
    def __init__(self, tables: Mapping):
        self.tables = tables

    def resolve(self, ctx: FireContext, dice: DiceSource) -> Generator[NeedDice, None, list[tuple]]:
        number = fire_number(self.tables, weapon=ctx.weapon, ws=ctx.ws, range=ctx.range,
                             target_stance=ctx.target_stance, target_terrain=ctx.target_terrain,
                             shooter_wounds=ctx.shooter_wounds)
        roll, = yield from dice.roll(1, 'hit')
        hit = hits(number, roll)
        events = [('fire_resolved', ctx.shooter, ctx.target, number, roll, 'hit' if hit else 'miss')]
        if hit:
            die, = yield from dice.roll(1, 'damage')
            result = damage(self.tables, ctx.ds, ctx.wounds, die)
            events.append(('damage_rolled', ctx.target, die, result['outcome']))
            events.append(('apply_damage', ctx.target, result['wounds'], 'killed' if result['killed'] else 'active'))
        return events
