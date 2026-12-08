"""Focused geometry and content contracts added before Slice 2 implementation."""
from dataclasses import FrozenInstanceError
from itertools import product

import pytest

from ambushkit.content import load_pack
from ambushkit.hexgrid import from_label, to_label, neighbor, hexside_key
from ambushkit.movement import plan_move, change_stance, standing_cost
from ambushkit.los import traces, visible
from red_support import variant


@pytest.mark.parametrize('label', ['', 'a1', 'A0', 'A01', 'A-1', 'AA1', '1A', 'A1x'])
def test_bad_labels(label):
    with pytest.raises(ValueError):
        from_label(label)


def test_coordinate_boundaries():
    assert to_label(from_label('Z123')) == 'Z123'
    with pytest.raises(ValueError):
        neighbor((0, 0), 0)
    with pytest.raises(ValueError):
        neighbor((0, 0), 7)
    with pytest.raises(ValueError):
        hexside_key((0, 0), (2, 0))


def test_map_model(pack):
    assert len(pack.board.hexes) == 36
    assert pack.board.hex_at('A1').terrain == 'clear'
    assert pack.board.hex_at('F2').elevation == 3
    assert pack.board.feature('E2', 'D2') == 'embankment'
    assert pack.board.feature('D3', 'E3') is None
    assert pack.board.edges['friendly_entry'] == tuple(f'A{r}' for r in range(1, 7))
    with pytest.raises(TypeError):
        pack.board.hexes['A1'] = pack.board.hex_at('A2')
    with pytest.raises(FrozenInstanceError):
        pack.board.hex_at('A1').elevation = 5
    with pytest.raises(TypeError):
        pack.paragraphs['mission'][103]['effects'][0]['pc_check']['mod'] = 7


@pytest.mark.parametrize('filename,edit', [
    ('map.yaml', lambda d: d['hexes'].update({'G1': {'terrain': 'clear'}})),
    ('map.yaml', lambda d: d['edges']['east_exit'].append('Z9')),
    ('map.yaml', lambda d: d['hexes']['A3'].update(terrain='unknown')),
    ('map.yaml', lambda d: d['hexsides'].update({'E2|D2': 'crest'})),
    ('mission.yaml', lambda d: d['conditions'][1]['hexes']['C3'].update(move='F6')),
    ('mission.yaml', lambda d: d['conditions'][1]['rand_event'].update({4: {'para': 999}})),
    ('mission.yaml', lambda d: d.update(start_condition=99)),
    ('mission.yaml', lambda d: d['victory'].update(exit_edge='missing')),
    ('paragraphs.yaml', lambda d: d['mission'][103]['effects'][0]['pc_check']['fail'][0]['activation_check']['success'][0].update(goto=999)),
    ('paragraphs.yaml', lambda d: d['enemy_move'][811]['effects'][0]['if_mode']['evade'][0].update(move_to='Z9')),
    ('paragraphs.yaml', lambda d: d['mission'][105]['effects'][1]['commence_rounds'].update(turns={99: 2})),
    ('paragraphs.yaml', lambda d: d['enemy_action'][804]['effects'][-1]['at_end_of_round_if_unseen'][1].update(condition=99)),
    ('enemies.yaml', lambda d: d['enemies'][7]['table'][1].update({'0-2': 999})),
    ('enemies.yaml', lambda d: d['enemies'][7].update(first_turn_para=999)),
    ('tables.yaml', lambda d: d['terrain']['clear'].update(mp=-1)),
    ('squad.yaml', lambda d: d['squad']['A'].update(weapons=['unknown'])),
], ids=['offmap','edge','terrain','noncanonical','nonadjacent-move','event-ref','start-condition','victory-edge','nested-goto','move-to','turn-enemy','hook-condition','action-ref','first-turn-ref','negative-mp','weapon'])
def test_deep_validation(tmp_path, pack_root, filename, edit):
    root = variant(tmp_path, pack_root, filename, edit)
    with pytest.raises(ValueError, match=filename):
        load_pack(root / 'ridge_farm')


def test_duplicate_yaml_key(tmp_path, pack_root):
    root = variant(tmp_path, pack_root, 'map.yaml', lambda d: None)
    path = root / 'ridge_farm/map.yaml'
    with path.open('a') as stream:
        stream.write('\nrows: 7\n')
    with pytest.raises(ValueError, match='duplicate'):
        load_pack(path.parent)


def test_same_hex_and_invalid_endpoint(pack):
    assert visible(pack, 'E2', 'E2')
    assert traces(pack, 'E2', 'E2') == (['E2'], ['E2'])
    with pytest.raises(ValueError):
        visible(pack, 'Z9', 'E2')
    with pytest.raises(ValueError):
        standing_cost(pack, 'A1', 'A3')


def test_movement_planning(pack):
    plan = plan_move(pack, 'A3', [3, 2], stance='stand', mpa=4)
    assert plan.path == ('B3', 'C3') and plan.cost == 2
    assert plan_move(pack, 'A3', [3], stance='crouch', mpa=4).cost == 4
    assert plan_move(pack, 'A3', [3, 3], stance='crouch', mpa=None).cost == 0
    assert plan_move(pack, 'A3', [3, 2], stance='stand', mpa=4, opponents={'B3'}).path == ('B3',)
    assert plan_move(pack, 'A3', [3], stance='stand', mpa=4, opponents={'A3'}).path == ('B3',)


@pytest.mark.parametrize('directions,stance,mpa,spent', [
    ([3, 5, 5], 'stand', 4, 0), ([3], 'prone', None, 0),
    ([3, 3], 'crouch', 4, 0), ([3], 'crouch', 4, 1),
    ([3, 3], 'stand', 1, 0), ([3, 2], 'stand', 1, 0),
    ([], 'stand', 4, 0), ([7], 'stand', 4, 0),
])
def test_movement_rejects_complete_route(pack, directions, stance, mpa, spent):
    with pytest.raises(ValueError):
        plan_move(pack, 'A3', directions, stance=stance, mpa=mpa, spent=spent, opponents={'B3'})


def test_stance_costs(pack):
    assert change_stance(pack, 'stand', 'stand', mpa=4, spent=0, free=True) == (0, True)
    assert change_stance(pack, 'stand', 'crouch', mpa=4, spent=0, free=True) == (0, False)
    assert change_stance(pack, 'crouch', 'stand', mpa=4, spent=0, free=False) == (1, False)
    with pytest.raises(ValueError):
        change_stance(pack, 'stand', 'prone', mpa=4, spent=4, free=False)


def test_trace_reversal(pack):
    for a, b in product(pack.board.labels, repeat=2):
        forward = traces(pack, a, b)
        backward = traces(pack, b, a)
        assert forward == tuple(list(reversed(chain)) for chain in reversed(backward))


def test_static_cli(pack_root, capsys):
    from ambushkit.cli import main
    path = str(pack_root / 'ridge_farm')
    assert main(['validate', path]) == 0
    assert 'ridge_farm' in capsys.readouterr().out
    assert main(['map', path]) == 0
    text = capsys.readouterr().out
    assert 'A1 clear/1' in text and 'F2 clear/3' in text and 'E2|E3 crest' in text
    assert 'Artillery rumbles' not in text and 'Rifleman' not in text
    assert main(['validate', str(pack_root / 'absent')]) == 2
    assert 'map.yaml' in capsys.readouterr().err


def test_costs_from_content(tmp_path, pack_root):
    def edit(data):
        data['terrain']['brush']['mp'] = 4
        data['hexsides']['embankment']['mp'] = 3
    root = variant(tmp_path, pack_root, 'tables.yaml', edit)
    pack = load_pack(root / 'ridge_farm')
    assert standing_cost(pack, 'D2', 'E2') == 4
    assert standing_cost(pack, 'E2', 'D2') == 4


def test_vertex_slivers_not_skipped(pack, raw_pack):
    from los_oracle import traces as sampled, visible as oracle_visible
    for a, b, slivers in [('A1', 'E4', {'B2', 'D2'}), ('C1', 'D5', {'C4', 'D2'})]:
        chains = sampled(a, b)
        assert all(any(label in slivers for label in chain[1:-1]) for chain in chains)
        assert not oracle_visible(a, b, raw_pack['map'], raw_pack['tables'])
        assert not visible(pack, a, b)


@pytest.mark.parametrize('filename,edit', [
    ('tables.yaml', lambda d: d['fire']['modifiers']['target_stance'].pop('prone')),
    ('mission.yaml', lambda d: d.pop('briefing')),
    ('squad.yaml', lambda d: d['squad']['A'].pop('name')),
    ('enemies.yaml', lambda d: d['enemies'][7]['table'][1].update({'1-3': 801})),
], ids=['missing-fire-modifier', 'missing-briefing', 'missing-squad-name', 'overlap-action-roll'])
def test_required_fields_and_roll_partitions(tmp_path, pack_root, filename, edit):
    root = variant(tmp_path, pack_root, filename, edit)
    with pytest.raises(ValueError, match=filename):
        load_pack(root / 'ridge_farm')


def test_unsafe_yaml_and_missing_file(tmp_path, pack_root):
    root = variant(tmp_path, pack_root, 'map.yaml', lambda d: None) / 'ridge_farm'
    path = root / 'map.yaml'
    path.write_text('!!python/object/apply:os.system ["echo forbidden"]', encoding='utf-8')
    with pytest.raises(ValueError, match='map.yaml'):
        load_pack(root)
    path.unlink()
    with pytest.raises(ValueError, match='map.yaml'):
        load_pack(root)
