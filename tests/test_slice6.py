"""Mission completion and public/privileged view regression tests."""
from ambushkit.engine import Engine
from ambushkit.script import run_script
from red_support import ROOT, play, extend, variant
from test_engine_red import OPS
from test_slice3 import checkpoint


def test_exit_before_victory_is_permanent(pack_root):
    game = play(pack_root, OPS + '\ngm place A F3\nA exit\nexpect not victory\n! A enter A3\n! gm place A A3')
    assert game.snapshot()['soldiers']['A']['exited']
    extend(game, 'undo\nexpect at A F3')


def test_victory_terminal_and_replay(pack_root, tmp_path):
    game = play(pack_root, OPS + '\ngm condition 2\ngm place A F3\nA exit\nexpect victory\n! B move 3')
    path = tmp_path / 'won.jsonl'
    assert game.dispatch(f'save {path}')
    clone = Engine(pack_root)
    assert clone.dispatch(f'resume {path}')
    assert checkpoint(clone) == checkpoint(game)
    extend(clone, 'undo\nexpect not victory\nexpect at A F3')


def test_reveal_does_not_change_player_projection(pack_root):
    game = play(pack_root, OPS + '\ngm place A D3\ngm place B D3\ngm activate 7 E2 crouch')
    original = game.player_view()
    extend(game, 'gm reveal on')
    assert game.player_view() == original
    assert 'Q at E2' in game.query('map')
    assert 'first_turn' in game.query('status')
    extend(game, 'undo')
    assert 'Q at E2' not in game.query('map')
    assert game.player_view() == original


def test_full_a_dice_and_private_events(pack_root):
    game = run_script(ROOT / 'tests/fixtures/playthrough_A.txt', pack_root)
    assert [d['value'] for r in game.input_log() for d in r['draws']] == [1,1,2,1,7,4,5,3,3,3,9,8,6,9]
    assert game.snapshot()['hooks'] == []
    assert game.player_view()['enemies'] == []
    assert game.player_view()['pending'] is None
    assert 'enemy_removed Q' not in game.query('log')
    assert 'enemy_moved Q F1' not in game.query('log')
    assert 'paragraph_read 804' not in game.query('log')
    assert 'paragraph_read 109' in game.query('log')
    assert not game.player_view()['victory']
