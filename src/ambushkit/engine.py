"""Input-sourced session driver and deterministic turn execution."""
from collections.abc import Generator, Mapping
from copy import deepcopy
from dataclasses import asdict
import json
from pathlib import Path
import secrets
import shlex
from typing import Any

from ambushkit.content import ContentPack, load_pack
from ambushkit.dice import DiceSource, Draw, NeedDice
from ambushkit.effects import Effects, check_success
from ambushkit.los import visible
from ambushkit.hexgrid import distance, from_label, neighbor, to_label
from ambushkit.journal import canonical_json, content_identity, read_journal, write_journal
from ambushkit.movement import change_stance, plan_move
from ambushkit.view import render_board
from ambushkit.fire import FireContext, FireResolver, StandinResolver
from ambushkit.ranged import RangedResolver, range_band, uniform_index


class Rejected(ValueError):
    """An invalid player command, as distinct from an engine defect."""


def _require(condition: bool, reason: str) -> None:
    if not condition:
        raise Rejected(reason)


def _numbers(tokens: list[str]) -> list[int]:
    try:
        return [int(token) for token in tokens]
    except ValueError as exc:
        raise Rejected('Expected integer arguments') from exc


def _plain(value: Any) -> Any:
    if isinstance(value, Mapping):
        return {key: _plain(item) for key, item in value.items()}
    if isinstance(value, tuple):
        return [_plain(item) for item in value]
    return value


Procedure = Generator[NeedDice, None, None]


class _Session:
    """A replayable mutable candidate; only Engine publishes a candidate."""

    def __init__(self, pack_root: Path, cached: tuple[str, ContentPack, str] | None = None) -> None:
        self.pack_root = pack_root
        self.cached = cached
        self.pack: ContentPack | None = None
        self.pack_name: str | None = None
        self.pack_hash: str | None = None
        self.mode = 'setup'
        self.condition: int | None = None
        self.soldiers: dict[str, dict] = {}
        self.markers: set[str] = set()
        self.sightings: set[int] = set()
        self.read: set[int] = set()
        self.fire = 'stub'
        self.fire_override = None
        self.enemies: dict[str, dict] = {}
        self.vp = 0
        self.victory = False
        self.defeat = False
        self.reveal = False
        self.recheck_pending = False
        self.round = 0
        self.round_phase: str | None = None
        self.advantage: str | None = None
        self.turn_overrides: dict[int, int] = {}
        self.ar: dict[str, list[str]] = {}
        self.slot = 0
        self.eligible: list[str] = []
        self.turns: dict[str, dict] = {}
        self.round_read: set[int] = set()
        self.hooks: list[tuple[str, list]] = []
        self.records: list[dict] = []
        self.events: list[dict] = []
        self.pending: NeedDice | None = None
        self.procedure: Procedure | None = None
        self.draws: list[dict] = []
        self.dice = DiceSource(self._draw)

    def _draw(self, draw: Draw) -> None:
        self.draws.append(asdict(draw))

    def emit(self, kind: str, *args: Any, text: str | None = None) -> None:
        event = {'type': kind, 'args': list(args)}
        if text is not None:
            event['text'] = text
        self.events.append(event)

    def _drive(self) -> None:
        assert self.procedure is not None
        try:
            self.pending = next(self.procedure)
            if not isinstance(self.pending, NeedDice):
                raise TypeError('Invalid procedure suspension')
        except StopIteration:
            self.pending = None
            self.procedure = None

    def _load(self, name: str) -> None:
        _require(self.pack is None and name not in ('', '.', '..') and Path(name).name == name, 'Invalid pack selection')
        if self.cached and self.cached[0] == name:
            _, self.pack, self.pack_hash = self.cached
        else:
            # Keep invalid pack diagnostics as ValueError at the Python boundary (Slice 2 contract).
            self.pack = load_pack(self.pack_root / name)
            self.pack_hash = content_identity(self.pack)
        self.pack_name = name
        self.condition = self.pack.mission['start_condition']
        self._select_fire(self.fire_override or self.pack.tables['fire']['resolver'])

    def _squad(self) -> None:
        _require(self.pack is not None and self.mode == 'setup' and not self.soldiers, 'Cannot load squad now')
        assert self.pack is not None
        self.soldiers = {letter: {**_plain(attrs), 'hex': None, 'stance': 'stand', 'wounds': 0, 'aware': False, 'exited': False}
                         for letter, attrs in self.pack.squad.items()}
        if self.fire == 'ranged':
            for unit in self.soldiers.values():
                self._initialize_inventory(unit)

    def _active_friends(self) -> list[str]:
        return sorted(letter for letter, soldier in self.soldiers.items() if soldier['hex'] is not None and soldier.get('status', 'active') == 'active')

    def _enemy_visible(self, enemy: dict) -> bool:
        assert self.pack is not None
        return enemy['status'] == 'active' and any(
            visible(self.pack, self.soldiers[letter]['hex'], enemy['hex']) for letter in self._active_friends())

    def _activate(self, number: int, label: str, stance: str) -> None:
        assert self.pack is not None
        _require(number in self.pack.enemies and label in self.pack.board.hexes
                 and stance in ('stand', 'crouch', 'prone'), 'Invalid activation')
        card = self.pack.enemies[number]
        letter = card['letter']
        _require(letter not in self.enemies, 'Enemy already activated')
        if self.mode == 'rounds':
            raise NotImplementedError('Mid-Round activation outside prototype scope')
        enemy = {**_plain(card), 'id': number, 'hex': label, 'stance': stance, 'status': 'active', 'wounds': 0, 'first_turn': True}
        if self.fire == 'ranged':
            self._initialize_inventory(enemy)
        self.enemies[letter] = enemy
        self.vp += card['activation_vp']
        self.emit('enemy_activated', letter, label, stance)

    def _commence_rounds(self, advantage: str | None, turns: Mapping[int, int]) -> None:
        _require(not self.defeat and self.mode == 'operations' and any(e['status'] == 'active' for e in self.enemies.values()),
                 'Rounds require Operations and an active Enemy')
        self.mode = 'rounds'
        self.round = 1
        self.round_phase = 'starting'
        self.advantage = advantage
        self.turn_overrides = dict(turns)
        for soldier in self.soldiers.values():
            soldier['aware'] = False
        self.emit('round_started', self.round)

    def _prepare_round(self) -> Procedure:
        """Resolve awareness, Event phase, initiative and placement."""
        assert self.pack is not None
        for letter in self._active_friends():
            soldier = self.soldiers[letter]
            if soldier['aware']:
                continue
            if self.round >= 3:
                soldier['aware'] = True
            elif self.round == 2 or any(e['status'] == 'active' and visible(self.pack, soldier['hex'], e['hex'])
                                        for e in self.enemies.values()):
                die, = yield from self.dice.roll(1, 'awareness')
                soldier['aware'] = check_success(die, soldier['PC'])
        if self.round >= 2:
            yield from self._event_check(None, (), Effects(self))
        friendly_die, enemy_die = yield from self.dice.roll(2, 'initiative')
        if self.round != 1 or self.advantage is None:
            self.advantage = 'friendly' if friendly_die > enemy_die else 'enemy'
        self.ar = {}
        for side, units, die in (('friendly', self.soldiers, friendly_die), ('enemy', self.enemies, enemy_die)):
            for letter, soldier in sorted(units.items()):
                if self.fire == 'ranged':
                    soldier['panicked'] = False
                if side == 'friendly' and (letter not in self._active_friends() or not soldier['aware']):
                    continue
                if side == 'enemy' and soldier['status'] != 'active':
                    continue
                placement = next(space for space, ranges in self.pack.tables['ar_track'][soldier['IN']].items()
                                 if any(int(r[0]) <= die <= int(r[-1]) for r in ranges))
                if side == 'enemy' and self.round == 1 and soldier['id'] in self.turn_overrides:
                    placement = {0: 'panic', 1: 'one', 2: 'two'}[self.turn_overrides[soldier['id']]]
                if self.fire == 'ranged':
                    if soldier['wounds'] and placement == 'two':
                        placement = 'one'
                    soldier['panicked'] = placement == 'panic'
                half = 'advantage' if side == self.advantage else 'disadvantage'
                self.ar[letter] = [placement] if placement == 'panic' else [placement, half]
                self.emit('ar_placed', letter, *self.ar[letter])
        self.slot = 0
        self.eligible = []
        self.round_phase = 'turns_pending'

    def _initialize_round(self) -> Procedure:
        yield from self._prepare_round()
        yield from self._advance_slots()

    def _reset_turn(self, letter: str) -> None:
        unit = self.soldiers.get(letter, self.enemies.get(letter))
        self.turns[letter] = {'spent': 0, 'free': not (self.fire == 'ranged' and unit['wounds'])}

    def _advance_slots(self) -> Procedure:
        """Run automatic slots until the next player decision or Operations."""
        assert self.pack is not None
        # A pack with no reachable Friendly decisions must not monopolize a command.
        for _ in range(1024):
            if self._check_defeat():
                return
            while self.slot < len(self.pack.tables['turn_order']):
                slot = self.pack.tables['turn_order'][self.slot]
                self.slot += 1
                side = self.advantage if slot['half'] == 'advantage' else (
                    'enemy' if self.advantage == 'friendly' else 'friendly')
                units = self._active_friends() if side == 'friendly' else sorted(
                    letter for letter, unit in self.enemies.items() if unit['status'] == 'active')
                members = [letter for letter in units if self.ar.get(letter) == [slot['space'], slot['half']]]
                if not members:
                    continue
                if side == 'friendly':
                    self.eligible = members
                    for letter in members:
                        self._reset_turn(letter)
                    self.round_phase = 'turns_pending'
                    return
                self.round_phase = 'enemy_action_pending'
                action, = yield from self.dice.roll(1, 'enemy_action')
                for letter in members:
                    if self.enemies[letter]['status'] == 'active':
                        self._reset_turn(letter)
                        yield from self._enemy_turn(letter, action)
                        if self._check_defeat():
                            return
            if self.fire == 'ranged':
                self._finish_panic()
            hooks, self.hooks = self.hooks, []
            for letter, effects in hooks:
                unit = self.enemies[letter]
                if unit['status'] == 'active' and not self._enemy_visible(unit):
                    yield from Effects(self, enemy=letter).execute(effects, ())
            self.hooks.clear()
            if not any(unit['status'] == 'active' for unit in self.enemies.values()):
                yield from self._return_to_operations()
                if self.round_phase == 'starting':
                    yield from self._prepare_round()
                    continue
                return
            self.round += 1
            self.round_read.clear()
            self.round_phase = 'starting'
            self.emit('round_started', self.round)
            yield from self._prepare_round()
        raise ValueError('Automatic round execution budget exhausted')

    def _enemy_turn(self, letter: str, action: int) -> Procedure:
        unit = self.enemies[letter]
        column = 'S' if any(distance(from_label(unit['hex']), from_label(self.soldiers[f]['hex'])) <= 1
                            for f in self._active_friends()) else self.condition
        if unit['first_turn'] and 'first_turn_para' in unit:
            number = unit['first_turn_para']
        else:
            number = next(n for band, n in unit['table'][column].items()
                          if int(band.split('-')[0]) <= action <= int(band.split('-')[-1]))
        unit['first_turn'] = False
        yield from Effects(self, enemy=letter).read(number, ())

    def _turn_stance(self, letter: str, stance: str, *, free_only: bool = False) -> bool:
        assert self.pack is not None
        unit = self.soldiers.get(letter) if letter in self.soldiers else self.enemies[letter]
        turn = self.turns[letter]
        if self.fire == 'ranged' and (unit.get('panicked') or turn.get('action') in ('fire', 'clear_jam')):
            return False
        if free_only and not turn['free']:
            return False
        try:
            spent, free = change_stance(self.pack, unit['stance'], stance, mpa=unit['MPA'],
                                        spent=turn['spent'], free=turn['free'])
        except ValueError:
            return False
        turn.update(spent=spent, free=free)
        if unit['stance'] != stance:
            unit['stance'] = stance
            self.emit('stance_changed', letter, stance)
            if letter in self.enemies and not self._enemy_visible(unit):
                self.events[-1]['private'] = True
        return True

    def _select_fire(self, resolver: str) -> None:
        """Validate a selected ruleset before any gameplay consumes its data."""
        if self.pack is not None:
            cards = [*self.pack.squad.values(), *self.pack.enemies.values()]
            if resolver == 'standin':
                _require(all(w in self.pack.tables['fire']['weapons'] for u in cards for w in u['weapons']),
                         'Stand-in weapon profile missing')
            elif resolver == 'ranged':
                rules = self.pack.ranged
                names = rules['weapons'].keys() | rules['aliases'].keys()
                _require(all(w in names for u in cards for w in u['weapons']), 'Ranged weapon profile missing')
                _require(all(u['WS'] in rules['clear_jam'] for u in cards if u['weapons']), 'Missing jam clearing skill row')
                _require(all(h.terrain in rules['terrain'] for h in self.pack.board.hexes.values()), 'Missing ranged terrain modifier')
        changed = resolver != self.fire
        self.fire = resolver
        if changed:
            for unit in (*self.soldiers.values(), *self.enemies.values()):
                if resolver == 'ranged':
                    self._initialize_inventory(unit)
                else:
                    unit.pop('weapon_state', None)
                    unit.pop('panicked', None)

    def _initialize_inventory(self, unit: dict) -> None:
        assert self.pack is not None
        unit['weapon_state'] = {weapon: {'clips': unit.get('clips', {}).get(weapon, self.pack.ranged['default_clips']),
                                         'condition': 'ready'} for weapon in unit['weapons']}
        unit['panicked'] = False

    def _available_weapons(self, unit: dict, target_range: int, requested: str | None = None) -> list[str]:
        assert self.pack is not None
        if self.fire != 'ranged':
            return [w for w in unit['weapons'] if (requested is None or requested == w)
                    and any(target_range <= b['max_range'] for b in self.pack.tables['fire']['weapons'][w])]
        return [w for w in unit['weapons'] if (requested is None or requested == w)
                and unit['weapon_state'][w]['condition'] == 'ready' and unit['weapon_state'][w]['clips'] > 0
                and range_band(self.pack.ranged, w, target_range) is not None]

    def _resolve_fire(self, shooter: str, target: str, style: str = 'aimed',
                      weapon: str | None = None) -> Generator[NeedDice, None, bool]:
        """Resolve a single legal shot and return whether its weapon jammed."""
        assert self.pack is not None
        friendly = shooter in self.soldiers
        source = (self.soldiers if friendly else self.enemies)[shooter]
        opponents = self.enemies if friendly else self.soldiers
        unit = opponents.get(target)
        _require(source.get('status', 'active') == 'active' and not source.get('panicked'), 'Shooter is inactive')
        _require(unit is not None and unit['hex'] is not None and unit.get('status', 'active') == 'active'
                 and visible(self.pack, source['hex'], unit['hex']), 'Target is not active and in sight')
        _require(style in ('aimed', 'snap'), 'Invalid fire style')
        if self.fire == 'stub':
            self.emit('fire_declared', shooter, target)
            return False
        target_range = distance(from_label(source['hex']), from_label(unit['hex']))
        available = self._available_weapons(source, target_range, weapon)
        _require(bool(available), 'No available weapon for target')
        weapon = available[0]
        others = tuple((letter, other['wounds']) for letter, other in sorted(opponents.items())
                       if letter != target and other['hex'] == unit['hex'] and other.get('status', 'active') == 'active')
        ctx = FireContext(shooter, target, weapon, source['WS'], target_range,
                          unit['stance'], self.pack.board.hexes[unit['hex']].terrain,
                          source['wounds'], unit['wounds'], unit['DS'], style, others)
        self.emit('fire_declared', shooter, target)
        resolver: FireResolver = (RangedResolver(self.pack.ranged) if self.fire == 'ranged'
                                  else StandinResolver(self.pack.tables['fire']))
        events = yield from resolver.resolve(ctx, self.dice)
        self._fold_combat(events)
        return any(event[0] == 'weapon_jammed' for event in events)

    def _fold_combat(self, events: list[tuple]) -> None:
        """Apply resolver output to the candidate session; inventory details are side-private."""
        for event, *args in events:
            if event == 'apply_damage':
                self._apply_damage(*args)
            elif event == 'apply_panic':
                self._apply_panic(args[0])
            elif event in ('weapon_jammed', 'clip_depleted'):
                shooter, weapon = args
                unit = self.soldiers.get(shooter, self.enemies.get(shooter))
                inventory = unit['weapon_state'][weapon]
                if event == 'weapon_jammed':
                    inventory['condition'] = 'jammed'
                else:
                    inventory['clips'] -= 1
                self.emit(event, *args)
                if shooter in self.enemies:
                    self.events[-1]['private'] = True
            else:
                self.emit(event, *args)

    def _cancel_turns(self, target: str) -> None:
        self.ar.pop(target, None)
        if target in self.eligible:
            self.eligible.remove(target)
        if target in self.turns:
            self.turns[target]['free'] = False

    def _apply_damage(self, target: str, wounds: int, status: str) -> None:
        unit = self.soldiers.get(target, self.enemies.get(target))
        wounded = wounds > unit['wounds']
        unit['wounds'] = wounds
        if wounded and self.fire == 'ranged':
            unit['stance'] = 'prone'
            unit['MPA'] = min(unit['MPA'], 2)
            self._cancel_turns(target)
            self.emit('soldier_wounded', target, wounds)
        if status != 'active':
            unit['status'] = status
            if target in self.soldiers:
                unit['aware'] = False
            self._cancel_turns(target)
            self.hooks = [(letter, effects) for letter, effects in self.hooks if letter != target]
            self.emit('soldier_killed' if status == 'killed' else 'soldier_incapacitated', target)

    def _apply_panic(self, target: str) -> None:
        unit = self.soldiers.get(target, self.enemies.get(target))
        unit['panicked'] = True
        self._cancel_turns(target)
        self.ar[target] = ['panic']
        self.emit('soldier_panicked', target)

    def _finish_panic(self) -> None:
        for letter, unit in sorted({**self.soldiers, **self.enemies}.items()):
            if unit.get('panicked') and unit['hex'] is not None and unit.get('status', 'active') == 'active':
                unit['stance'] = 'prone'
                self.emit('stance_changed', letter, 'prone')
                if letter in self.enemies and not self._enemy_visible(unit):
                    self.events[-1]['private'] = True
            unit['panicked'] = False

    def _check_defeat(self) -> bool:
        """Stop automatic rounds when casualties leave no deployed Friendly combatants."""
        if not self._active_friends() and any(u.get('status', 'active') != 'active' for u in self.soldiers.values()):
            self.defeat = True
            self.mode = 'operations'
            self.round_phase = None
            self.eligible.clear()
            self.ar.clear()
            self.hooks.clear()
            self.advantage = None
            self.emit('mission_defeated')
            return True
        return False

    def _jammed_weapon(self, unit: dict, requested: str | None) -> str | None:
        return next((w for w in unit['weapons'] if (requested is None or w == requested)
                     and unit['weapon_state'][w]['condition'] == 'jammed'), None)

    def _clear_jam(self, letter: str, requested: str | None, *, repeat: bool) -> Procedure:
        assert self.pack is not None
        unit = self.soldiers.get(letter, self.enemies.get(letter))
        _require(self.fire == 'ranged', 'Jam clearing requires ranged rules')
        weapon = self._jammed_weapon(unit, requested)
        _require(weapon is not None, 'No matching jammed weapon')
        for _ in range(1024):
            die, = yield from self.dice.roll(1, 'clear_jam')
            result = self.pack.ranged['clear_jam'][unit['WS']][die]
            unit['weapon_state'][weapon]['condition'] = {'clear': 'ready', 'jam': 'jammed', 'break': 'broken'}[result]
            self.emit('jam_clearing', letter, weapon, die, result)
            if letter in self.enemies:
                self.events[-1]['private'] = True
            if not repeat or result != 'jam':
                return
        raise ValueError('Jam clearing execution budget exhausted')

    def _enemy_fire(self, letter: str, args: Mapping) -> Procedure:
        """Choose the card's target and share the same resolver with Friendly actions."""
        assert self.pack is not None
        unit = self.enemies[letter]
        if self.fire == 'ranged' and self.turns[letter].get('action'):
            return
        style = args.get('style', 'aimed')
        requested = args.get('weapon')
        if self.fire != 'ranged' and ('style' in args or 'weapon' in args):
            raise ValueError('Explicit Enemy weapon/style requires ranged rules')
        shots = 2 if self.fire == 'ranged' and style == 'snap' else 1
        for _ in range(shots):
            targets = [f for f in self._active_friends() if visible(self.pack, unit['hex'], self.soldiers[f]['hex'])]
            designated = args['target']
            if designated != 'closest_in_sight':
                if designated not in targets:
                    return
                targets = [f for f in targets if (self.soldiers[f]['hex'] == self.soldiers[designated]['hex']
                                                  if self.fire == 'ranged' else f == designated)]
            def target_range(f: str) -> int:
                return distance(from_label(unit['hex']), from_label(self.soldiers[f]['hex']))
            if self.fire != 'stub':
                targets = [f for f in targets if self._available_weapons(unit, target_range(f), requested)]
            if not targets:
                return
            target = min(targets, key=lambda f: (target_range(f), f))
            if self.fire == 'ranged':
                same_hex = [f for f in targets if self.soldiers[f]['hex'] == self.soldiers[target]['hex']]
                index = yield from uniform_index(self.dice, len(same_hex))
                target = same_hex[index]
                self.turns[letter]['action'] = 'fire'
            jammed = yield from self._resolve_fire(letter, target, style, requested)
            if jammed:
                return

    def _round_action(self, letter: str, verb: str, args: list[str]) -> None:
        assert self.pack is not None
        _require(letter in self.eligible, f'Eligible soldiers: {", ".join(self.eligible)}')
        unit = self.soldiers[letter]
        turn = self.turns[letter]
        snap_pending = turn.get('snap_shots', 0) == 1
        if snap_pending:
            _require(verb in ('fire', 'done'), 'Finish snap fire or end the turn')
        style, weapon = 'aimed', None
        if verb == 'stance':
            _require(len(args) == 1 and self._turn_stance(letter, args[0]), 'Invalid or unaffordable stance')
            return
        if verb == 'move':
            try:
                plan = plan_move(self.pack, unit['hex'], _numbers(args), stance=unit['stance'], mpa=unit['MPA'],
                                 spent=turn['spent'], opponents={e['hex'] for e in self.enemies.values()
                                                                  if e['status'] == 'active'})
            except ValueError as exc:
                raise Rejected(str(exc)) from exc
        elif verb == 'fire':
            if self.fire == 'ranged':
                _require(1 <= len(args) <= 3, 'Fire requires target [aimed|snap] [weapon]')
                style = args[1] if len(args) > 1 else 'aimed'
                weapon = args[2] if len(args) > 2 else None
                _require(not snap_pending or style == 'snap', 'Second shot must be snap fire')
            else:
                _require(len(args) == 1, 'Fire requires one target')
        elif verb == 'clear_jam':
            _require(self.fire == 'ranged' and len(args) <= 1, 'Clear jam requires ranged rules and optional weapon')
        elif verb == 'done':
            _require(not args, 'Done takes no arguments')
        elif verb == 'exit':
            self._exit(letter, args)
            if self.victory:
                return
        else:
            raise Rejected('Unknown Round action')

        def action() -> Procedure:
            if verb == 'fire':
                jammed = yield from self._resolve_fire(letter, args[0], style, weapon)
                if self.fire == 'ranged' and style == 'snap' and not jammed and not snap_pending:
                    turn['snap_shots'] = 1
                    return
            elif verb == 'clear_jam':
                yield from self._clear_jam(letter, args[0] if args else None, repeat=False)
            elif verb == 'move':
                effects = Effects(self)
                for label, cost in zip(plan.path, plan.step_costs):
                    turn['spent'] += cost
                    unit['hex'] = label
                    self.emit('soldier_entered', letter, label)
                    yield from self._entry_check(label, (letter,), effects)
            self.eligible.remove(letter)
            if not self.eligible:
                yield from self._advance_slots()
        self._start(action())

    def _start(self, procedure: Procedure) -> None:
        def action() -> Procedure:
            yield from procedure
            if self.round_phase == 'starting':
                yield from self._initialize_round()
        self.procedure = action()
        self._drive()

    def _read_ref(self, ref: Any, actors: tuple[str, ...], effects: Effects) -> Procedure:
        if ref != 'none' and (ref.get('sighting') is None or ref['sighting'] not in self.sightings):
            yield from effects.read(ref['para'], actors)

    def _event_check(self, label: str | None, actors: tuple[str, ...], effects: Effects) -> Procedure:
        assert self.pack is not None
        values = yield from self.dice.roll(2, 'event_check')
        condition = self.pack.mission['conditions'][self.condition]
        yield from self._read_ref(condition['rand_event'].get(sum(values), 'none'), actors, effects)
        if label is not None:
            self.markers.add(label)
            self.emit('event_marker', label)

    def _entry_check(self, label: str, actors: tuple[str, ...], effects: Effects,
                     *, condition_recheck: bool = False) -> Procedure:
        assert self.pack is not None
        if label in self.markers:
            return
        condition = self.pack.mission['conditions'][self.condition]
        entry = condition['hexes'].get(label, {}).get('entry', 'none')
        if entry == 'event':
            if self.mode == 'operations':
                if condition_recheck:
                    self.markers.add(label)
                    self.emit('event_marker', label)
                else:
                    yield from self._event_check(label, actors, effects)
        else:
            yield from self._read_ref(entry, actors, effects)

    def _change_condition(self, number: int, effects: Effects) -> Procedure:
        assert self.pack is not None
        _require(number in self.pack.mission['conditions'], 'Unknown Condition')
        if number == self.condition:
            return
        self.condition = number
        self.markers.clear()
        self.emit('condition_changed', number)
        if self.mode == 'operations':
            yield from self._recheck(effects)
        elif self.mode == 'rounds':
            self.recheck_pending = True

    def _recheck(self, effects: Effects) -> Procedure:
        self.recheck_pending = False
        number = self.condition
        occupied: dict[str, list[str]] = {}
        for letter in self._active_friends():
            occupied.setdefault(self.soldiers[letter]['hex'], []).append(letter)
        for label in sorted(occupied, key=lambda value: (value[0], int(value[1:]))):
            yield from self._entry_check(label, tuple(occupied[label]), effects, condition_recheck=True)
            if self.mode == 'rounds' or self.condition != number:
                break

    def _return_to_operations(self) -> Procedure:
        self.mode = 'operations'
        self.round_phase = None
        self.ar.clear()
        self.eligible.clear()
        self.advantage = None
        for unit in self.soldiers.values():
            unit['aware'] = False
        if self.recheck_pending:
            yield from self._recheck(Effects(self))

    def _remove_enemy(self, letter: str) -> None:
        _require(letter in self.enemies and self.enemies[letter]['status'] == 'active', 'Invalid Enemy removal')
        self.enemies[letter].update(status='removed', hex=None)
        self.emit('enemy_removed', letter)
        self.events[-1]['private'] = True

    def _exit(self, letter: str, args: list[str]) -> None:
        assert self.pack is not None
        soldier = self.soldiers[letter]
        rule = self.pack.mission['victory']
        _require(not args and soldier['hex'] in self.pack.board.edges['east_exit'], 'Invalid exit')
        winning = soldier['hex'] in self.pack.board.edges[rule['exit_edge']] and self.condition == rule.get('condition', 2)
        soldier.update(hex=None, exited=True, aware=False)
        self.emit('soldier_exited', letter)
        if winning:
            self.victory = True
            self.eligible.clear()
            self.emit('victory', text=rule['text'])

    def _movement(self, letter: str, path: tuple[str, ...]) -> Procedure:
        effects = Effects(self)
        for label in path:
            self.soldiers[letter]['hex'] = label
            self.emit('soldier_entered', letter, label)
            yield from self._entry_check(label, (letter,), effects)
            if self.mode == 'rounds':
                break

    def _stance(self, letter: str, stance: str) -> None:
        if self.soldiers[letter]['stance'] != stance:
            self.soldiers[letter]['stance'] = stance
            self.emit('stance_changed', letter, stance)

    def _gm(self, parts: list[str]) -> None:
        _require(self.pack is not None and len(parts) >= 2, 'GM requires a loaded pack')
        assert self.pack is not None
        _, verb, *args = parts
        if verb == 'activate' and len(args) == 3:
            self._activate(_numbers(args[:1])[0], args[1], args[2])
        elif verb == 'condition' and len(args) == 1:
            self._start(self._change_condition(_numbers(args)[0], Effects(self)))
        elif verb == 'sighting' and len(args) == 1:
            number = _numbers(args)[0]
            _require(number > 0, 'Invalid sighting')
            self.sightings.add(number)
        elif verb == 'place' and len(args) == 2:
            _require(args[0] in self.soldiers and not self.soldiers[args[0]]['exited'] and self.soldiers[args[0]].get('status', 'active') == 'active' and args[1] in self.pack.board.hexes, 'Invalid placement')
            self.soldiers[args[0]]['hex'] = args[1]
        elif verb == 'stance' and len(args) == 2:
            _require(args[0] in self.soldiers and self.soldiers[args[0]].get('status', 'active') == 'active' and args[1] in ('stand', 'crouch', 'prone'), 'Invalid stance')
            self._stance(*args)
        elif verb == 'marker' and len(args) == 2:
            _require(args[0] == 'event' and args[1] in self.pack.board.hexes, 'Invalid marker')
            self.markers.add(args[1])
        elif verb == 'rounds' and len(args) == 1:
            _require(args[0] in ('friendly', 'enemy'), 'Invalid advantage')
            self._commence_rounds(args[0], {})
            self.procedure = self._initialize_round()
            self._drive()
        elif verb == 'remove' and len(args) == 1:
            self._remove_enemy(args[0])
        elif verb == 'reveal' and args in (['on'], ['off']):
            self.reveal = args == ['on']
        else:
            raise Rejected('Unknown or malformed GM command')

    def _friendly(self, parts: list[str]) -> None:
        letter, verb, *args = parts
        _require(self.pack is not None and letter in self.soldiers, 'Unknown soldier')
        assert self.pack is not None
        soldier = self.soldiers[letter]
        _require(not self.victory and not self.defeat and not soldier['exited'] and soldier.get('status', 'active') == 'active', 'Mission ended or soldier exited')
        if self.mode == 'rounds':
            self._round_action(letter, verb, args)
            return
        if verb == 'enter':
            _require(len(args) == 1 and soldier['hex'] is None and self.mode in ('setup', 'operations'), 'Invalid entry')
            _require(args[0] in self.pack.board.edges['friendly_entry'], 'Entry must be on the west edge')
            self.mode = 'operations'
            soldier['stance'] = 'stand'
            path = (args[0],)
        elif verb == 'move':
            _require(self.mode == 'operations' and soldier['hex'] is not None, 'Soldier is not in Operations')
            try:
                path = plan_move(self.pack, soldier['hex'], _numbers(args), stance=soldier['stance'], mpa=None).path
            except ValueError as exc:
                raise Rejected(str(exc)) from exc
        elif verb == 'stance':
            _require(self.mode == 'operations' and soldier['hex'] is not None and len(args) == 1
                     and args[0] in ('stand', 'crouch', 'prone'), 'Invalid stance command')
            self._stance(letter, args[0])
            return
        elif verb == 'exit':
            self._exit(letter, args)
            return
        elif verb == 'clear_jam':
            _require(self.mode == 'operations' and soldier['hex'] is not None and self.fire == 'ranged' and len(args) <= 1, 'Invalid jam clearing command')
            self._start(self._clear_jam(letter, args[0] if args else None, repeat=True))
            return
        elif verb in ('fire', 'done'):
            raise Rejected('Action requires Rounds')
        else:
            raise Rejected('Unknown soldier command')
        self._start(self._movement(letter, path))

    def apply(self, parts: list[str]) -> None:
        """Execute and append a single canonical, non-administrative input."""
        _require(bool(parts), 'Empty command')
        self.draws = []
        continuing = self.pending is not None
        group = self.records[-1]['group'] if continuing else len(self.records)
        is_bank = parts[:2] == ['gm', 'dice']
        if continuing:
            _require(is_bank or parts[0] == 'roll', 'Awaiting dice')
        if is_bank or parts[0] == 'roll':
            manual = not is_bank
            values = _numbers(parts[1:] if manual else parts[2:])
            if manual:
                _require(self.pending is not None and len(values) == self.pending.count, 'Wrong number of manual dice')
            try:
                self.dice.push(values, manual=manual)
            except ValueError as exc:
                raise Rejected(str(exc)) from exc
            if continuing:
                self._drive()
        elif parts[0] == 'dice':
            if parts == ['dice', 'manual']:
                self.dice.configure(None)
            elif len(parts) == 3 and parts[1] == 'rng':
                self.dice.configure(_numbers(parts[2:])[0])
            else:
                raise Rejected('Invalid dice mode')
        elif parts[0] == 'load':
            _require(len(parts) == 2, 'Expected pack name')
            self._load(parts[1])
        elif parts == ['squad', 'load']:
            self._squad()
        elif parts[:2] == ['squad', 'load'] or parts[0] == 'recruit':
            raise NotImplementedError('Custom squad setup: later slice')
        elif parts[:2] == ['rules', 'fire']:
            _require(self.mode == 'setup' and len(parts) == 3 and parts[2] in ('stub', 'standin', 'ranged'), 'Invalid fire selection')
            self._select_fire(parts[2])
            self.fire_override = parts[2]
        elif parts[0] == 'gm':
            self._gm(parts)
        elif len(parts) >= 2 and len(parts[0]) == 1 and parts[0].isupper():
            self._friendly(parts)
        else:
            raise Rejected('Unknown command')
        record = {'command': shlex.join(parts), 'group': group, 'draws': self.draws}
        if parts[0] == 'load':
            record['content'] = self.pack_hash
        self.records.append(record)

    def snapshot(self) -> dict:
        """Include all live state plus the visible suspension descriptor."""
        return {'pack': self.pack_name, 'content': self.pack_hash, 'mode': self.mode,
                'condition': self.condition, 'soldiers': deepcopy(self.soldiers), 'fire': self.fire,
                'enemies': deepcopy(self.enemies), 'victory': self.victory, 'defeat': self.defeat, 'reveal': self.reveal, 'recheck_pending': self.recheck_pending, 'vp': self.vp, 'round': self.round, 'round_phase': self.round_phase,
                'advantage': self.advantage, 'ar': deepcopy(self.ar), 'turn_overrides': dict(self.turn_overrides),
                'slot': self.slot, 'eligible': list(self.eligible), 'turns': deepcopy(self.turns),
                'round_read': sorted(self.round_read), 'hooks': deepcopy(self.hooks),
                'markers': sorted(self.markers), 'sightings': sorted(self.sightings), 'read': sorted(self.read),
                'dice': self.dice.snapshot(), 'pending': asdict(self.pending) if self.pending else None}


class Engine:
    """Command-driven game session; replay is the rollback/undo mechanism."""

    def __init__(self, pack_root: Path) -> None:
        self._pack_root = Path(pack_root)
        self._session = _Session(self._pack_root)

    def _replay(self, records: list[dict], *, cached: bool) -> _Session:
        live = self._session
        pack_cache = None
        if cached and live.pack is not None:
            assert live.pack_name is not None and live.pack_hash is not None
            pack_cache = (live.pack_name, live.pack, live.pack_hash)
        candidate = _Session(self._pack_root, pack_cache)
        for index, record in enumerate(records):
            candidate.apply(shlex.split(record['command']))
            if canonical_json(candidate.records[-1]) != canonical_json(record):
                raise ValueError(f'Journal mismatch at record {index + 1}')
        return candidate

    def dispatch(self, command: str) -> bool:
        """Execute accepted commands until suspension; reject without mutation."""
        try:
            parts = shlex.split(command)
        except ValueError:
            return False
        if not parts:
            return False
        session = self._session
        if parts[0] in ('status', 'look', 'map', 'log'):
            try:
                self.query(command)
                return True
            except Rejected:
                return False
        if parts == ['undo']:
            if not session.records:
                return False
            self._session = self._replay(session.records[:session.records[-1]['group']], cached=True)
            return True
        if parts[0] in ('save', 'resume'):
            if len(parts) != 2 or (parts[0] == 'resume' and session.pending is not None):
                return False
            try:
                if parts[0] == 'save':
                    write_journal(Path(parts[1]), session.records)
                else:
                    candidate = self._replay(read_journal(Path(parts[1])), cached=False)
                    self._session = candidate
            except (OSError, ValueError, NotImplementedError, RecursionError):
                return False
            return True
        if parts == ['dice', 'rng']:
            parts.append(str(secrets.randbits(64)))
        candidate = self._replay(session.records, cached=True)
        try:
            candidate.apply(parts)
        except Rejected:
            return False
        self._session = candidate
        return True

    def snapshot(self) -> dict:
        """Return a detached privileged snapshot."""
        return self._session.snapshot()

    def input_log(self) -> list[dict]:
        """Return a detached privileged authoritative journal."""
        return deepcopy(self._session.records)

    def events(self) -> list[dict]:
        """Return detached privileged derived events."""
        return deepcopy(self._session.events)

    def player_view(self) -> dict[str, Any]:
        """Project only implemented public state, not future content or dice bank values."""
        s = self._session
        return {'mode': s.mode, 'condition': s.condition, 'fire': s.fire, 'soldiers': deepcopy(s.soldiers),
                'enemies': [{key: enemy[key] for key in ('letter', 'hex', 'stance', 'type', 'wounds', 'status')}
                            for _, enemy in sorted(s.enemies.items()) if enemy['hex'] is not None
                            and enemy['status'] in ('active', 'killed', 'incapacitated')
                            and any(visible(s.pack, s.soldiers[f]['hex'], enemy['hex']) for f in s._active_friends())],
                'round': s.round, 'advantage': s.advantage, 'victory': s.victory, 'defeat': s.defeat,
                'ar': {k: list(v) for k, v in s.ar.items() if k in s.soldiers}, 'markers': sorted(s.markers), 'sightings': sorted(s.sightings),
                'eligible': list(s.eligible) if s.pending is None else [],
                'snap_pending': [letter for letter in s.eligible if s.turns.get(letter, {}).get('snap_shots') == 1] if s.pending is None else [],
                'read': sorted(s.read & s.pack.paragraphs['mission'].keys()) if s.pack else [], 'pending': asdict(s.pending) if s.pending else None}

    def gm_view(self) -> dict[str, Any]:
        """Return privileged session state, including hidden enemies."""
        return self.snapshot()

    def public_board(self) -> dict | None:
        """Return static map geometry, excluding mission lookup data."""
        pack = self._session.pack
        if pack is None:
            return None
        board = pack.board
        return {'id': board.id, 'cols': board.cols, 'rows': board.rows,
                'orientation': 'flat_top', 'offset': 'odd_q',
                'hexes': {label: asdict(tile) for label, tile in board.hexes.items()},
                'hexsides': dict(board.hexsides), 'edges': _plain(board.edges)}

    def briefing(self) -> dict | None:
        """Return the declared public title and briefing only."""
        pack = self._session.pack
        return {key: pack.mission[key] for key in ('title', 'briefing')} if pack else None

    def public_events(self) -> list[dict]:
        """Return the same filtered events used by ordinary terminal logs."""
        soldiers = self._session.soldiers
        return [event for event in self.events() if not event.get('private')
                and event['type'] not in ('paragraph_skipped', 'enemy_activated', 'enemy_exited')
                and not (event['type'] == 'ar_placed' and event['args'][0] not in soldiers)]

    def query(self, command: str, *, allow_reveal: bool = True) -> str:
        """Render implemented public queries without journal or state changes."""
        parts = shlex.split(command)
        view = self.player_view()
        reveal = allow_reveal and self._session.reveal
        if parts == ['status'] and reveal:
            return json.dumps(self.gm_view())
        if parts == ['status']:
            return json.dumps(view, sort_keys=True)
        if parts == ['map']:
            if self._session.pack is None:
                return 'No map loaded.'
            occupants = [f'{letter} at {soldier["hex"]}' for letter, soldier in sorted(view['soldiers'].items()) if soldier['hex']]
            occupants.extend(f'{enemy["letter"]} at {enemy["hex"]}' for enemy in (self._session.enemies.values() if reveal else view['enemies']) if enemy['hex'])
            return '\n'.join([render_board(self._session.pack.board), *occupants])
        if len(parts) == 2 and parts[0] == 'look':
            enemies = self._session.enemies if reveal else {enemy['letter']: enemy for enemy in view['enemies']}
            return json.dumps(view['soldiers'].get(parts[1], enemies.get(parts[1], {})))
        if parts and parts[0] == 'log' and len(parts) <= 2:
            events = self.events() if reveal else self.public_events()
            if len(parts) == 2:
                count = _numbers(parts[1:])[0]
                _require(count >= 0, 'Invalid log count')
                events = events[-count:] if count else []
            return '\n'.join(' '.join([event['type'], *map(str, event['args']), *([event['text']] if 'text' in event else [])]) for event in events)
        raise Rejected('Unknown query')
