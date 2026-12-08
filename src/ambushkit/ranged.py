"""Owner-supplied simplified tabletop ranged combat, with a pure suspendable resolver."""
from collections.abc import Generator, Mapping

from ambushkit.dice import DiceSource, NeedDice
from ambushkit.fire import FireContext, hits


def profile(rules: Mapping, weapon: str) -> Mapping:
    """Resolve a content-facing weapon identifier to its game profile."""
    return rules['weapons'][rules['aliases'].get(weapon, weapon)]


def range_band(rules: Mapping, weapon: str, distance: int) -> int | None:
    """Return the five-band index or None for an out-of-range target."""
    if distance < 0:
        raise ValueError('Range cannot be negative')
    if distance <= 1:
        return distance
    for index, limit in enumerate(profile(rules, weapon)['bands'], 2):
        if limit is None or distance <= limit:
            return index
    return None


def fire_number(rules: Mapping, ctx: FireContext, style: str, count: int) -> int:
    """Calculate the clamped game threshold without consuming dice."""
    band = range_band(rules, ctx.weapon, ctx.range)
    if band is None:
        raise ValueError('Target out of range')
    if style not in ('aimed', 'snap') or count < 1:
        raise ValueError('Invalid firing style or target count')
    stance = (rules['prone_in_brush'] if ctx.target_stance == 'prone' and ctx.target_terrain == 'brush'
              else rules['stances'][ctx.target_stance])
    total = (rules['hit_by_range'][band] + rules['terrain'][ctx.target_terrain] + stance
             + (rules['wounded_modifier'] if ctx.shooter_wounds else ctx.ws))
    if style == 'snap':
        total += rules['snap_modifier']
    elif profile(rules, ctx.weapon)['automatic']:
        total += count - 1
    return min(8, max(0, total))


def percentile(dice: DiceSource, purpose: str) -> Generator[NeedDice, None, int]:
    """Combine two journaled decimal dice, tens first, into 0–99."""
    tens, ones = yield from dice.roll(2, purpose)
    return tens * 10 + ones


def uniform_index(dice: DiceSource, count: int) -> Generator[NeedDice, None, int]:
    """Choose an unbiased index, consuming no randomness for a singleton."""
    if count < 1:
        raise ValueError('No selectable targets')
    if count == 1:
        return 0
    digits = len(str(count - 1))
    limit = 10 ** digits
    cutoff = limit - limit % count
    for _ in range(1024):
        values = yield from dice.roll(digits, 'target_selection')
        number = 0
        for value in values:
            number = number * 10 + value
        if number < cutoff:
            return number % count
    raise ValueError('Target selection budget exhausted')


def damage_events(target: str, wounds: int, die: int, outcome: str) -> list[tuple]:
    """Translate a damage result into foldable events; no mutable state access."""
    events = [('damage_rolled', target, die, outcome)]
    if outcome == 'panic':
        events.append(('apply_panic', target))
    elif outcome == 'wound':
        events.append(('apply_damage', target, wounds + 1, 'incapacitated' if wounds else 'active'))
    else:
        events.append(('apply_damage', target, wounds, 'killed' if outcome == 'kill' else 'incapacitated'))
    return events


class RangedResolver:
    """Resolve one shot against immutable context; return events to the session fold."""

    def __init__(self, rules: Mapping) -> None:
        self.rules = rules

    def resolve(self, ctx: FireContext, dice: DiceSource) -> Generator[NeedDice, None, list[tuple]]:
        shot = ctx
        weapon = profile(self.rules, shot.weapon)
        automatic = weapon['automatic']
        number = fire_number(self.rules, shot, ctx.style, 1 + len(ctx.others))
        jam_key = 'automatic_snap' if automatic and ctx.style == 'snap' else ctx.style
        jam_roll = yield from percentile(dice, 'jam')
        if jam_roll < self.rules['jam_percent'][jam_key]:
            return [('weapon_jammed', shot.shooter, shot.weapon)]
        roll, = yield from dice.roll(1, 'hit')
        hit = hits(number, roll)
        events = [('fire_resolved', shot.shooter, shot.target, number, roll, 'hit' if hit else 'miss')]
        if hit:
            primary, = yield from dice.roll(1, 'damage')
            events.extend(damage_events(shot.target, shot.wounds, primary, weapon['damage'][primary]))
            if automatic and ctx.style == 'aimed':
                for target, wounds in ctx.others:
                    extra, = yield from dice.roll(1, 'spillover_damage')
                    if extra >= primary:
                        break
                    events.extend(damage_events(target, wounds, extra, weapon['damage'][extra]))
        depletion = yield from percentile(dice, 'clip_depletion')
        if depletion < self.rules['depletion_percent']['automatic' if automatic else 'other']:
            events.append(('clip_depleted', shot.shooter, shot.weapon))
        return events
