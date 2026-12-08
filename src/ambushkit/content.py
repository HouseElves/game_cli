"""Load independent YAML packs, validating references before publication."""
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
import re
from types import MappingProxyType
from typing import Any

import yaml

from ambushkit.hexgrid import from_label, hexside_key
from ambushkit.mapdata import Board, Hex


class _UniqueLoader(yaml.SafeLoader):
    """Reject duplicate keys rather than silently discarding data."""

    def construct_mapping(self, node, deep=False):
        self.flatten_mapping(node)
        result = {}
        for key_node, value_node in node.value:
            key = self.construct_object(key_node, deep=deep)
            if key in result:
                raise ValueError(f'duplicate YAML key {key!r} at line {key_node.start_mark.line + 1}')
            result[key] = self.construct_object(value_node, deep=deep)
        return result


def _read(path: Path) -> dict:
    try:
        data = yaml.load(path.read_text(encoding='utf-8'), Loader=_UniqueLoader)
        return _mapping(data)
    except (OSError, yaml.YAMLError, ValueError, TypeError, RecursionError) as exc:
        raise ValueError(f'{path.name}: {exc}') from exc


def _require(test: bool, message: str) -> None:
    if not test:
        raise ValueError(message)


def _mapping(value: Any) -> dict:
    _require(isinstance(value, dict), 'expected a mapping')
    return value


def _sequence(value: Any) -> list:
    _require(isinstance(value, list), 'expected a list')
    return value


def _integer(value: Any, minimum: int | None = None) -> None:
    _require(type(value) is int and (minimum is None or value >= minimum), f'invalid integer: {value!r}')


def _ref(value: Any, domain: Any, kind: str) -> None:
    _require(value in domain, f'unknown {kind}: {value!r}')


def _numeric_ref(value: Any, domain: Any, kind: str) -> None:
    _integer(value)
    _ref(value, domain, kind)


def _fields(value: Any, required: set[str], optional: set[str] = frozenset()) -> dict:
    data = _mapping(value)
    _require(required <= data.keys() <= required | optional, f'invalid fields: {list(data)}; required {sorted(required)}')
    return data


def _freeze(value: Any) -> Any:
    if isinstance(value, dict):
        return MappingProxyType({key: _freeze(item) for key, item in value.items()})
    if isinstance(value, list):
        return tuple(_freeze(item) for item in value)
    _require(type(value) in (str, int, bool, float, type(None)), f'unsupported YAML scalar: {value!r}')
    return value


@dataclass(frozen=True, slots=True)
class ContentPack:
    """Validated immutable content; never contains mutable gameplay state."""
    board: Board
    mission: Mapping
    paragraphs: Mapping
    enemies: Mapping
    tables: Mapping
    squad: Mapping
    skin: Mapping
    ranged: Mapping


def _board(data: dict, tables: dict) -> Board:
    _require(data['orientation'] == 'flat_top' and data['offset'] == 'odd_q', 'unsupported map geometry')
    cols, rows = data['cols'], data['rows']
    _require(isinstance(cols, str) and bool(cols) and cols == 'ABCDEFGHIJKLMNOPQRSTUVWXYZ'[:len(cols)], 'invalid columns')
    _integer(rows, 1)
    labels = [f'{col}{row}' for col in cols for row in range(1, rows + 1)]
    terrain = tables['terrain']
    default = data['default_terrain']
    level = data['default_elevation']
    _ref(default, terrain, 'terrain')
    _integer(level)
    overrides = _mapping(data['hexes'])
    for label in overrides:
        _ref(label, labels, 'hex')
    hexes = {}
    for label in labels:
        item = _fields(overrides.get(label, {}), set(), {'terrain', 'elevation'})
        kind, elevation = item.get('terrain', default), item.get('elevation', level)
        _ref(kind, terrain, 'terrain')
        _integer(elevation)
        hexes[label] = Hex(kind, elevation)
    sides = _mapping(data['hexsides'])
    for key, feature in sides.items():
        a, b = key.split('|')
        for label in (a, b):
            _ref(label, hexes, 'hex')
        _require(key == hexside_key(from_label(a), from_label(b)), f'noncanonical hexside: {key}')
        _ref(feature, tables['hexsides'], 'hexside feature')
    edges = _mapping(data['edges'])
    for members in edges.values():
        for label in _sequence(members):
            _ref(label, hexes, 'edge hex')
    _require({'friendly_entry', 'east_exit'} <= edges.keys(), 'missing required edge')
    return Board(data['id'], cols, rows, MappingProxyType(hexes), _freeze(sides), _freeze(edges))


def _dice_range(value: Any) -> set[int]:
    _require(isinstance(value, str) and bool(re.fullmatch(r'[0-9](?:-[0-9])?', value)), f'invalid die range {value!r}')
    lo, hi = int(value[0]), int(value[-1])
    _require(lo <= hi, f'reversed die range {value}')
    return set(range(lo, hi + 1))


def _partition(ranges: list) -> None:
    seen = set()
    for item in ranges:
        values = _dice_range(item)
        _require(not seen & values, f'overlapping die range {item}')
        seen |= values
    _require(seen == set(range(10)), 'die ranges must cover 0–9')


def _tables(data: dict) -> None:
    for item in _mapping(data['terrain']).values():
        _integer(item['mp'], 0)
        _require(type(item['blocks_los']) is bool, 'blocks_los must be boolean')
    for item in _mapping(data['hexsides']).values():
        _integer(item['mp'], 0)
        _require(type(item.get('uphill_only', False)) is bool, 'uphill_only must be boolean')
    _integer(data['stance_change_mp'], 0)
    _require(data['crawl'] == 'all_mpa', 'unsupported crawl policy')
    for key, entry in _mapping(data['ar_track']).items():
        _integer(key)
        _fields(entry, {'two', 'one', 'panic'})
        _partition([item for values in entry.values() for item in _sequence(values)])
    for entry in _sequence(data['turn_order']):
        _fields(entry, {'space', 'half'}, {'pass'})
        _ref(entry['space'], ('one', 'two'), 'AR space')
        _ref(entry['half'], ('advantage', 'disadvantage'), 'AR half')
        _ref(entry.get('pass', 1), (1, 2), 'AR pass')
    fire = _mapping(data['fire'])
    _ref(fire['resolver'], ('stub', 'standin', 'ranged'), 'fire resolver')
    for bands in _mapping(fire['weapons']).values():
        previous = -1
        for band in _sequence(bands):
            _integer(band['max_range'], previous + 1)
            _integer(band['base'])
            previous = band['max_range']
        _require(previous >= 0, 'empty weapon range bands')
    mods = _mapping(fire['modifiers'])
    for value in _fields(mods['target_stance'], {'stand', 'crouch', 'prone'}).values():
        _integer(value)
    _integer(mods['target_in_blocking_terrain'])
    _integer(mods['shooter_wounded'])
    _integer(mods['long_range']['beyond'], 0)
    _integer(mods['long_range']['mod'])
    _partition(list(_mapping(fire['damage'])))
    for result in fire['damage'].values():
        _ref(result, ('wound', 'kill'), 'damage result')


class _References:
    """Validate the closed effect vocabulary and cross-file references."""
    def __init__(self, board: Board, mission: dict, paragraphs: dict, enemies: dict, squad: dict):
        self.board = board
        self.conditions = _mapping(mission['conditions'])
        self.paragraphs = paragraphs
        self.enemies = enemies
        self.letters = set(squad) | {entry['letter'] for entry in enemies.values()}
        self.ids = set()
        _fields(paragraphs, {'mission', 'enemy_action', 'enemy_move'})
        for section in paragraphs.values():
            for number in _mapping(section):
                _integer(number, 1)
                _require(number not in self.ids, f'duplicate paragraph {number}')
                self.ids.add(number)

    def ref(self, value: Any, section: str) -> None:
        ref = _fields(value, {'para'}, {'sighting'})
        _numeric_ref(ref['para'], self.paragraphs[section], 'paragraph')
        if 'sighting' in ref:
            _integer(ref['sighting'], 1)

    def mission(self, data: dict) -> None:
        for key in ('id', 'title', 'briefing'):
            _require(isinstance(data[key], str), f'{key} must be a string')
        _require(data['map'] == self.board.id, 'mission map ID mismatch')
        _require(data['squad'] == 'squad.yaml', 'unsupported squad reference')
        _numeric_ref(data['start_condition'], self.conditions, 'condition')
        _require(data['activation_levels'].keys() == self.conditions.keys(), 'activation levels must match conditions')
        for level in data['activation_levels'].values():
            _integer(level)
        _ref(data['victory']['exit_edge'], self.board.edges, 'exit edge')
        if 'condition' in data['victory']:
            _numeric_ref(data['victory']['condition'], self.conditions, 'victory condition')
        for number, condition in self.conditions.items():
            _integer(number, 1)
            for label, slots in _mapping(condition['hexes']).items():
                self.board.hex_at(label)
                _fields(slots, set(), {'entry', 'move'})
                entry, move = slots.get('entry', 'none'), slots.get('move', 'none')
                if entry not in ('none', 'event'):
                    self.ref(entry, 'mission')
                if isinstance(move, dict):
                    self.ref(move, 'enemy_move')
                elif move not in ('none', 'exit'):
                    self.board.hex_at(move)
                    hexside_key(from_label(label), from_label(move))
            for roll, entry in _mapping(condition['rand_event']).items():
                _integer(roll, 0)
                _require(roll <= 18, 'event sum exceeds 18')
                if entry != 'none':
                    self.ref(entry, 'mission')

    def effects(self, effects: Any) -> None:
        for effect in _sequence(effects):
            _require(len(_mapping(effect)) == 1, 'effect must have exactly one verb')
            verb, args = next(iter(effect.items()))
            if verb == 'goto':
                _numeric_ref(args, self.ids, 'paragraph')
            elif verb in ('pc_check', 'activation_check'):
                _fields(args, {'mod'}, {'success', 'fail'})
                _integer(args['mod'])
                for branch in ('success', 'fail'):
                    self.effects(args.get(branch, []))
            elif verb == 'activate':
                _fields(args, {'enemy', 'hex', 'stance'})
                _numeric_ref(args['enemy'], self.enemies, 'enemy')
                self.board.hex_at(args['hex'])
                _ref(args['stance'], ('stand', 'crouch', 'prone'), 'stance')
            elif verb == 'commence_rounds':
                _fields(args, set(), {'advantage', 'turns'})
                if 'advantage' in args:
                    _ref(args['advantage'], ('friendly', 'enemy'), 'advantage')
                for enemy, turns in _mapping(args.get('turns', {})).items():
                    _numeric_ref(enemy, self.enemies, 'enemy')
                    _integer(turns, 0)
                    _require(turns <= 2, 'turn override exceeds two')
            elif verb == 'condition':
                _numeric_ref(args, self.conditions, 'condition')
            elif verb == 'stance':
                _fields(args, {'to'}, {'free_only'})
                _ref(args['to'], ('stand', 'crouch', 'prone'), 'stance')
                _require(type(args.get('free_only', False)) is bool, 'free_only must be boolean')
            elif verb == 'move_via_card':
                _fields(args, {'mode'})
                _ref(args['mode'], ('run', 'crawl', 'evade'), 'movement mode')
            elif verb == 'move_to':
                self.board.hex_at(args)
            elif verb == 'end_movement':
                _require(args is True, 'end_movement requires true')
            elif verb in ('if_mode', 'if_friendly_in_sight'):
                keys = {'run', 'crawl', 'evade', 'else'} if verb == 'if_mode' else {'then', 'else'}
                _fields(args, set(), keys)
                for branch in args.values():
                    self.effects(branch)
            elif verb == 'fire':
                _fields(args, {'target'}, {'style', 'weapon'})
                _ref(args['target'], self.letters | {'closest_in_sight'}, 'target')
                _ref(args.get('style', 'aimed'), ('aimed', 'snap'), 'fire style')
                if 'weapon' in args:
                    _require(isinstance(args['weapon'], str), 'invalid fire weapon')
            elif verb == 'clear_jam':
                _fields(args, set(), {'weapon'})
                if 'weapon' in args:
                    _require(isinstance(args['weapon'], str), 'invalid jam weapon')
            elif verb == 'at_end_of_round_if_unseen':
                self.effects(args)
            elif verb == 'remove_enemy':
                _require(args == 'self', 'remove_enemy requires self')
            else:
                raise ValueError(f'unknown effect verb: {verb}')

    def validate_paragraphs(self) -> None:
        for section in self.paragraphs.values():
            for number, paragraph in section.items():
                try:
                    _require(isinstance(paragraph['text'], str), 'paragraph text must be a string')
                    if 'sighting' in paragraph:
                        _integer(paragraph['sighting'], 1)
                    if paragraph['effects'] != 'manual':
                        self.effects(paragraph['effects'])
                except (ValueError, KeyError, TypeError, RecursionError) as exc:
                    raise ValueError(f'paragraph {number}: {exc}') from exc

    def validate_enemies(self) -> None:
        for number, enemy in self.enemies.items():
            _integer(number, 1)
            if 'first_turn_para' in enemy:
                _numeric_ref(enemy['first_turn_para'], self.paragraphs['enemy_action'], 'action paragraph')
            for column, entries in _mapping(enemy['table']).items():
                if type(column) is int:
                    _ref(column, self.conditions, 'condition')
                else:
                    _require(isinstance(column, str) and len(column) == 1 and column.isupper(), 'invalid action column')
                _partition(list(_mapping(entries)))
                for para in entries.values():
                    _numeric_ref(para, self.paragraphs['enemy_action'], 'action paragraph')
            _require(self.conditions.keys() <= enemy['table'].keys() and 'S' in enemy['table'], 'missing action column')


def _ranged_rules(data: dict) -> None:
    """Validate the optional full ranged-rule data pack before publishing it."""
    _fields(data, {'default_clips', 'aliases', 'weapons', 'hit_by_range', 'terrain', 'stances',
                   'prone_in_brush', 'wounded_modifier', 'snap_modifier', 'jam_percent',
                   'depletion_percent', 'clear_jam'})
    _integer(data['default_clips'], 0)
    weapons = _mapping(data['weapons'])
    _require(bool(weapons), 'empty ranged weapon list')
    for name, weapon in weapons.items():
        _require(isinstance(name, str) and bool(name), 'invalid weapon name')
        _fields(weapon, {'bands', 'automatic', 'damage'})
        bands = _sequence(weapon['bands'])
        _require(len(bands) == 3, 'three weapon range limits required')
        previous = 1
        for index, limit in enumerate(bands):
            if index == 2 and limit is None:
                continue
            _integer(limit, previous + 1)
            previous = limit
        _require(type(weapon['automatic']) is bool, 'automatic must be boolean')
        outcomes = _sequence(weapon['damage'])
        _require(len(outcomes) == 10, 'damage table requires ten entries')
        for outcome in outcomes:
            _ref(outcome, ('panic', 'wound', 'incapacitate', 'kill'), 'ranged damage')
    for alias, name in _mapping(data['aliases']).items():
        _require(isinstance(alias, str) and bool(alias) and alias not in weapons, 'invalid weapon alias')
        _ref(name, weapons, 'weapon alias target')
    thresholds = _sequence(data['hit_by_range'])
    _require(len(thresholds) == 5, 'five hit thresholds required')
    for value in thresholds:
        _integer(value, 0)
        _require(value <= 8, 'base hit threshold exceeds eight')
    for value in _mapping(data['terrain']).values():
        _integer(value)
    for value in _fields(data['stances'], {'stand', 'crouch', 'prone'}).values():
        _integer(value)
    for key in ('prone_in_brush', 'wounded_modifier', 'snap_modifier'):
        _integer(data[key])
    for key, fields in (('jam_percent', {'aimed', 'snap', 'automatic_snap'}),
                        ('depletion_percent', {'automatic', 'other'})):
        for value in _fields(data[key], fields).values():
            _integer(value, 0)
            _require(value <= 100, 'percentage exceeds 100')
    clearing = _mapping(data['clear_jam'])
    _require(bool(clearing), 'empty jam clearing table')
    for skill, outcomes in clearing.items():
        _integer(skill)
        _require(len(_sequence(outcomes)) == 10, 'jam clearing table requires ten entries per skill')
        for outcome in outcomes:
            _ref(outcome, ('clear', 'jam', 'break'), 'jam clearing outcome')


def _soldiers(soldiers: dict, tables: dict, ranged: dict, enemies: bool = False) -> None:
    for key, soldier in soldiers.items():
        letter = soldier['letter'] if enemies else key
        _require(isinstance(letter, str) and bool(re.fullmatch('[A-Z]', letter)), 'invalid soldier letter')
        for attr in ('IN', 'PC', 'WS', 'MPA', 'DS'):
            _integer(soldier[attr], 0 if attr in ('MPA', 'DS') else None)
        _numeric_ref(soldier['IN'], tables['ar_track'], 'initiative track')
        weapons = _sequence(soldier['weapons'])
        for weapon in weapons:
            _ref(weapon, tables['fire']['weapons'].keys() | ranged['weapons'].keys() | ranged['aliases'].keys(), 'weapon')
        _require(len(set(weapons)) == len(weapons), 'duplicate weapon identifier')
        for weapon, count in _mapping(soldier.get('clips', {})).items():
            _ref(weapon, weapons, 'inventory weapon')
            _integer(count, 0)
        if enemies:
            _integer(soldier['activation_vp'])
            _require(isinstance(soldier['type'], str), 'enemy type must be a string')
        else:
            _require(isinstance(soldier['name'], str), 'soldier name must be a string')


def load_pack(path: Path) -> ContentPack:
    """Load all six required files and optional skin; fail before returning invalid content."""
    data = {name: _read(path / f'{name}.yaml') for name in ('map', 'mission', 'paragraphs', 'enemies', 'tables', 'squad')}
    filename = 'tables.yaml'
    try:
        _tables(data['tables'])
        filename = 'ranged.yaml'
        ranged = _read(path / filename if (path / filename).exists() else Path(__file__).with_name('ranged_defaults.yaml'))
        _ranged_rules(ranged)
        filename = 'map.yaml'
        board = _board(data['map'], data['tables'])
        filename = 'squad.yaml'
        squad = _mapping(data['squad']['squad'])
        _soldiers(squad, data['tables'], ranged)
        filename = 'enemies.yaml'
        enemies = _mapping(data['enemies']['enemies'])
        _soldiers(enemies, data['tables'], ranged, True)
        letters = list(squad) + [enemy['letter'] for enemy in enemies.values()]
        _require(len(set(letters)) == len(letters), 'duplicate soldier letter')
        filename = 'paragraphs.yaml'
        refs = _References(board, data['mission'], data['paragraphs'], enemies, squad)
        refs.validate_paragraphs()
        filename = 'mission.yaml'
        refs.mission(data['mission'])
        filename = 'enemies.yaml'
        refs.validate_enemies()
        filename = 'skin.yaml'
        skin = _read(path / filename) if (path / filename).exists() else {}
        filename = 'content pack'
        return ContentPack(board, _freeze(data['mission']), _freeze(data['paragraphs']), _freeze(enemies),
                           _freeze(data['tables']), _freeze(squad), _freeze(skin), _freeze(ranged))
    except (ValueError, TypeError, KeyError, AttributeError, RecursionError) as exc:
        raise ValueError(f'{filename}: {exc}') from exc
