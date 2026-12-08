"""Operations and first-Round initialization, independently staged."""
import pytest

from ambushkit.engine import Engine
from red_support import ROOT, extend, play, variant
from test_engine_red import OPS
from test_slice3 import checkpoint


def test_a_operations_prefix(pack_root, tmp_path):
    from ambushkit.script import run_script
    source = (ROOT / 'tests/fixtures/playthrough_A.txt').read_text()
    path = tmp_path / 'prefix.txt'
    path.write_text(source.split('B fire Q', 1)[0])
    game = run_script(path, pack_root)
    assert game.snapshot()['round_phase'] == 'turns_pending'
    assert [d['value'] for r in game.input_log() for d in r['draws']] == [1, 1, 2, 1, 7, 4]
    assert game.snapshot()['dice']['bank'] == [(5, 'forced'), (3, 'forced'), (3, 'forced'), (3, 'forced'),
                                               (9, 'forced'), (8, 'forced'), (6, 'forced')]


@pytest.mark.parametrize('die,success', [(4, True), (5, False)])
def test_pc_exact_boundary(pack_root, die, success):
    game = play(pack_root, OPS + f'\ngm place A C3\ngm dice {die} 9\nA move 3')
    assert (104 in game.snapshot()['read']) == success


def test_event_reference_sighting_suppresses_but_marks(pack_root, tmp_path):
    def edit(data):
        data['conditions'][1]['rand_event'][2] = {'para': 101, 'sighting': 1}
    root = variant(tmp_path, pack_root, 'mission.yaml', edit)
    play(root, OPS + '\ngm sighting 1\ngm dice 1 1\nB move 3\nexpect event_marker B4\nexpect not para_read 101')


def test_activation_repeat_no_second_award(pack_root):
    game = play(pack_root, OPS + '\ngm activate 7 E2 crouch')
    before = checkpoint(game)
    assert not game.dispatch('gm activate 7 F1 stand')
    assert checkpoint(game) == before
    extend(game, 'expect vp 1')


def test_goto_cycle_bounded_and_atomic(pack_root, tmp_path):
    def edit(data):
        data['mission'][101]['effects'] = [{'goto': 107}]
        data['mission'][107]['effects'] = [{'goto': 101}]
    root = variant(tmp_path, pack_root, 'paragraphs.yaml', edit)
    game = play(root, OPS + '\ngm dice 1 1')
    before = checkpoint(game)
    with pytest.raises(ValueError, match='budget|depth'):
        game.dispatch('B move 3')
    assert checkpoint(game) == before


def test_nested_checks_resume_and_undo(pack_root, tmp_path):
    game = play(pack_root, OPS + '\ngm place A C3\ngm place B C4')
    before = checkpoint(game)
    extend(game, 'A move 3 2\nexpect pending_dice 1\nroll 9\nexpect pending_dice 1')
    path = tmp_path / 'nested.jsonl'
    assert game.dispatch(f'save {path}')
    clone = Engine(pack_root)
    assert clone.dispatch(f'resume {path}')
    for session in (game, clone):
        extend(session, 'roll 0\nexpect mode rounds\nexpect at A D3\nexpect pending_dice 1\n'
                        'roll 1\nexpect pending_dice 2\nroll 7 4\nexpect vp 1\nexpect ar Q two advantage')
    assert checkpoint(game) == checkpoint(clone)
    extend(clone, 'undo')
    assert checkpoint(clone) == before


def test_hidden_activation_does_not_narrate_location(pack_root):
    game = play(pack_root, OPS + '\ngm place A D3\ngm place B D3\ngm activate 7 E2 crouch')
    assert not game.player_view()['enemies']
    assert 'enemy_activated' not in game.query('log')


def test_condition_recheck_one_per_occupied_hex(pack_root, tmp_path):
    def edit(data):
        data['conditions'][2]['hexes']['D2']['entry'] = {'para': 107}
    root = variant(tmp_path, pack_root, 'mission.yaml', edit)
    play(root, OPS + '\ngm place A D2\ngm place B D2\ngm condition 2\nexpect log_count paragraph_read 107 1')


@pytest.mark.parametrize('die,activated', [(3, True), (4, False)])
def test_activation_exact_boundary(pack_root, die, activated):
    game = play(pack_root, OPS + f'\ngm place A C3\ngm dice 9 {die}\nA move 3')
    assert (105 in game.snapshot()['read']) == activated


def test_event_paragraph_own_sighting_suppresses(pack_root, tmp_path):
    root = variant(tmp_path, pack_root, 'paragraphs.yaml',
                   lambda data: data['mission'][101].update(sighting=1))
    play(root, OPS + '\ngm sighting 1\ngm dice 1 1\nB move 3\nexpect event_marker B4\n'
         'expect para_skipped 101\nexpect not para_read 101')


def test_condition_stack_uses_highest_pc(pack_root, tmp_path):
    def edit(data):
        data['conditions'][2]['hexes']['D2']['entry'] = {'para': 103}
    root = variant(tmp_path, pack_root, 'mission.yaml', edit)
    play(root, OPS + '\ngm place A D2\ngm place B D2\ngm dice 4\ngm condition 2\n'
         'expect para_read 104\nexpect log_count paragraph_read 103 1\nexpect mode rounds')


@pytest.mark.parametrize('command', ['gm activate 9 E2 stand', 'gm activate 7 Z1 stand',
                                      'gm activate 7 E2 fly', 'gm condition 99', 'gm sighting 0',
                                      'gm place Z A1', 'gm place A Z1', 'gm stance A fly',
                                      'gm marker event Z1', 'gm rounds friendly'])
def test_invalid_gm_commands_are_atomic(pack_root, command):
    game = play(pack_root, OPS)
    before = checkpoint(game)
    assert not game.dispatch(command)
    assert checkpoint(game) == before


def test_unsupported_enemy_slot_continuation_is_atomic(pack_root, tmp_path):
    # Ordinary Enemy actions now execute. Keep the rollback test on the manual escape hatch.
    root = variant(tmp_path, pack_root, 'paragraphs.yaml',
                   lambda data: data['enemy_action'][802].update(effects='manual'))
    game = play(root, OPS + '\ngm place A C2\ngm place B C4\ngm activate 7 E2 crouch\n'
                'gm dice 0 0 0 5\ngm rounds friendly\nexpect pending_dice 1')
    before = checkpoint(game)
    with pytest.raises(NotImplementedError, match='Manual paragraph'):
        game.dispatch('roll 7')
    assert checkpoint(game) == before
