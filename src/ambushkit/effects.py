"""Bounded mission paragraph interpreter; the session owns state and dice."""
from collections.abc import Generator, Mapping, Sequence
from typing import TYPE_CHECKING, Any

from ambushkit.dice import NeedDice
from ambushkit.hexgrid import distance, from_label
from ambushkit.movement import standing_cost
from ambushkit.los import visible

if TYPE_CHECKING:
    from ambushkit.engine import _Session

Procedure = Generator[NeedDice, None, None]


def check_success(die: int, threshold: int) -> bool:
    """Apply the unconditional decimal-die extremes before the threshold."""
    return die == 0 or (die != 9 and die <= threshold)


class Effects:
    """One budget shared by nested paragraphs and condition rechecks."""

    def __init__(self, session: '_Session', *, enemy: str | None = None) -> None:
        self.session = session
        self.remaining = 1024
        self.depth = 0
        self.enemy = enemy
        self.move_mode: str | None = None
        self.movement_stopped = False
        self.removed = False

    def _step(self) -> None:
        self.remaining -= 1
        if self.remaining < 0:
            raise ValueError('Paragraph execution budget exhausted')

    def read(self, number: int, actors: tuple[str, ...]) -> Procedure:
        """Read a mission paragraph, suppressing its own sighting if already known."""
        self._step()
        s = self.session
        assert s.pack is not None
        sections = ('enemy_action', 'enemy_move') if self.enemy else ('mission',)
        section = next((name for name in sections if number in s.pack.paragraphs[name]), None)
        if section is None:
            raise ValueError('Paragraph in invalid context')
        para = s.pack.paragraphs[section][number]
        sighting = para.get('sighting')
        if sighting is not None and sighting in s.sightings:
            s.emit('paragraph_skipped', number)
            return
        if self.depth >= 48:
            raise ValueError('Paragraph nesting depth exceeded')
        self.depth += 1
        try:
            s.read.add(number)
            if sighting is not None:
                s.sightings.add(sighting)
            if s.mode == 'rounds':
                s.round_read.add(number)
            s.emit('paragraph_read', number, text=para['text'])
            if self.enemy:
                s.events[-1]['private'] = True
            if para['effects'] == 'manual':
                raise NotImplementedError('Manual paragraph completion: Q03')
            yield from self.execute(para['effects'], actors)
        finally:
            self.depth -= 1

    def execute(self, effects: Sequence[Mapping[str, Any]], actors: tuple[str, ...]) -> Procedure:
        """Execute the Operations subset in source order, preserving actor context."""
        s = self.session
        assert s.pack is not None
        for effect in effects:
            verb, args = next(iter(effect.items()))
            if self.enemy and s.enemies[self.enemy]['status'] != 'active':
                if not self.removed:
                    return
                if verb != 'condition':
                    raise ValueError('Only condition effects may follow Enemy removal')
            self._step()
            if verb == 'goto':
                yield from self.read(args, actors)
            elif verb in ('pc_check', 'activation_check'):
                if verb == 'pc_check':
                    if not actors:
                        raise ValueError('PC Check requires a triggering Friendly soldier')
                    threshold = max(s.soldiers[letter]['PC'] for letter in actors)
                else:
                    threshold = s.pack.mission['activation_levels'][s.condition]
                die, = yield from s.dice.roll(1, verb)
                branch = 'success' if check_success(die, threshold + args['mod']) else 'fail'
                yield from self.execute(args.get(branch, ()), actors)
            elif verb == 'activate':
                s._activate(args['enemy'], args['hex'], args['stance'])
            elif verb == 'commence_rounds':
                s._commence_rounds(args.get('advantage'), args.get('turns', {}))
            elif verb == 'condition':
                yield from s._change_condition(args, self)
            elif self.enemy and verb == 'stance':
                s._turn_stance(self.enemy, args['to'], free_only=args.get('free_only', False))
            elif self.enemy and verb == 'if_friendly_in_sight':
                branch = 'then' if s._enemy_visible(s.enemies[self.enemy]) else 'else'
                yield from self.execute(args.get(branch, ()), actors)
            elif self.enemy and verb == 'fire':
                yield from s._enemy_fire(self.enemy, args)
            elif self.enemy and verb == 'clear_jam':
                if s.fire != 'ranged':
                    raise ValueError('Jam clearing requires ranged rules')
                unit = s.enemies[self.enemy]
                if not s.turns[self.enemy].get('action') and s._jammed_weapon(unit, args.get('weapon')) is not None:
                    s.turns[self.enemy]['action'] = 'clear_jam'
                    yield from s._clear_jam(self.enemy, args.get('weapon'), repeat=False)
            elif self.enemy and verb == 'move_via_card':
                yield from self._move_via_card(args['mode'])
            elif self.enemy and verb == 'move_to' and self.move_mode is not None:
                if not self.movement_stopped:
                    self._move_to(args)
            elif self.enemy and verb == 'end_movement' and self.move_mode is not None:
                self.movement_stopped = True
            elif self.enemy and verb == 'if_mode' and self.move_mode is not None:
                yield from self.execute(args.get(self.move_mode, args.get('else', ())), actors)
            elif self.enemy and verb == 'remove_enemy':
                s._remove_enemy(self.enemy)
                self.removed = True
                self.movement_stopped = True
            elif self.enemy and verb == 'at_end_of_round_if_unseen':
                from ambushkit.engine import _plain
                s.hooks.append((self.enemy, _plain(args)))
            elif verb == 'stance' and s.mode == 'rounds' and len(actors) == 1:
                s._turn_stance(actors[0], args['to'], free_only=args.get('free_only', False))
            elif verb == 'stance' and s.mode == 'operations':
                if len(actors) != 1:
                    raise ValueError('Stance effect requires one acting soldier')
                s._stance(actors[0], args['to'])
            else:
                raise NotImplementedError(f'Effect {verb}: later slice or unsupported context')

    def _move_to(self, target: str) -> None:
        s = self.session
        assert s.pack is not None and self.enemy is not None
        unit = s.enemies[self.enemy]
        turn = s.turns[self.enemy]
        if distance(from_label(unit['hex']), from_label(target)) != 1:
            raise ValueError('Enemy movement reference is not adjacent')
        crawl = self.move_mode == 'crawl'
        cost = unit['MPA'] if crawl else standing_cost(s.pack, unit['hex'], target)
        if (crawl and (unit['stance'] != 'crouch' or turn['spent'] != 0)) or (
                not crawl and unit['stance'] != 'stand') or turn['spent'] + cost > unit['MPA']:
            self.movement_stopped = True
            return
        unit['hex'] = target
        turn['spent'] += cost
        s.emit('enemy_moved', self.enemy, target)
        s.events[-1]['private'] = True
        self.movement_stopped = (crawl or any(s.soldiers[f]['hex'] == target for f in s._active_friends())
                                 or (self.move_mode == 'evade' and not s._enemy_visible(unit)))

    def _move_via_card(self, mode: str) -> Procedure:
        s = self.session
        assert s.pack is not None and self.enemy is not None
        if self.move_mode is not None:
            raise ValueError('Nested Enemy movement loop')
        unit = s.enemies[self.enemy]
        if s.fire == 'ranged' and s.turns[self.enemy].get('action') in ('fire', 'clear_jam'):
            return
        if unit['stance'] != ('crouch' if mode == 'crawl' else 'stand'):
            return
        if mode == 'crawl' and s.turns[self.enemy]['spent'] != 0:
            return
        if s.fire == 'ranged':
            s.turns[self.enemy]['action'] = 'move'
        self.move_mode = mode
        self.movement_stopped = False
        try:
            while not self.movement_stopped:
                self._step()
                ref = s.pack.mission['conditions'][s.condition]['hexes'].get(unit['hex'], {}).get('move', 'none')
                if ref == 'none':
                    break
                if ref == 'exit':
                    unit.update(status='exited', hex=None)
                    s.emit('enemy_exited', self.enemy)
                    break
                if isinstance(ref, str):
                    self._move_to(ref)
                else:
                    yield from self.read(ref['para'], ())
        finally:
            self.move_mode = None
            self.movement_stopped = False
