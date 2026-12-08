"""Round scheduler acceptance through the public command path."""
from ambushkit.engine import Engine
from red_support import ROOT, play, extend, variant
from test_engine_red import ROUND, OPS
from test_slice3 import checkpoint


def test_round_slot_state_and_reset(pack_root):
    game = play(pack_root, ROUND)
    assert game.snapshot()['eligible'] == ['A', 'B']
    extend(game, 'B stance crouch\nB done\n! B stance stand\nA done\nexpect pending_dice 1')
    assert game.snapshot()['eligible'] == []
    extend(game, 'roll 5\nexpect round 1')
    assert game.snapshot()['eligible'] == ['A', 'B']
    assert game.snapshot()['turns']['B'] == {'spent': 0, 'free': True}
    extend(game, 'A done\nB done\nexpect round 2')
    assert game.snapshot()['pending']['purpose'] == 'event_check'


def test_enemy_slot_suspend_replay(pack_root, tmp_path):
    game = play(pack_root, ROUND + '\nA done\nB done')
    path = tmp_path / 'round.jsonl'
    assert game.dispatch(f'save {path}')
    clone = Engine(pack_root)
    assert clone.dispatch(f'resume {path}')
    for session in (game, clone):
        extend(session, 'roll 5\nexpect log fire_declared Q A\nexpect round 1')
    assert checkpoint(game) == checkpoint(clone)
    extend(clone, 'undo')
    assert clone.snapshot()['eligible'] == ['B']


def test_a_through_second_enemy_slot(pack_root, tmp_path):
    from ambushkit.script import run_script
    source = (ROOT / 'tests/fixtures/playthrough_A.txt').read_text()
    path = tmp_path / 'prefix.txt'
    path.write_text(source.split('roll 9 ', 1)[0])
    game = run_script(path, pack_root)
    assert game.snapshot()['pending']['purpose'] == 'enemy_action'
    assert len(game.snapshot()['hooks']) == 1
    assert [d['value'] for r in game.input_log() for d in r['draws']] == [1,1,2,1,7,4,5,3,3,3,9,8,6]


def test_two_enemies_share_action_number(pack_root, tmp_path):
    def edit(data):
        card = dict(data['enemies'][7])
        card['letter'] = 'R'
        data['enemies'][8] = card
    root = variant(tmp_path, pack_root, 'enemies.yaml', edit)
    game = play(root, OPS + '\ngm place A C2\ngm place B C4\ngm activate 7 E2 crouch\n'
                'gm activate 8 E2 crouch\ngm dice 0 0 0 5 4\ngm rounds enemy\nexpect round 2')
    assert [e['args'][0] for e in game.events() if e['type'] == 'fire_declared'] == ['Q', 'R']
    assert sum(d['purpose'] == 'enemy_action' for r in game.input_log() for d in r['draws']) == 1


def test_enemy_run_respects_movement_paragraph_and_free_only(pack_root, tmp_path):
    root = variant(tmp_path, pack_root, 'paragraphs.yaml', lambda data:
                   data['enemy_action'][802].update(effects=data['enemy_action'][801]['effects']))
    game = play(root, OPS + '\ngm place A D3\ngm place B C4\ngm activate 7 E2 crouch\n'
                'gm dice 0 0 5 1\ngm rounds enemy\nexpect enemy Q at E1 stance stand\n'
                'expect log paragraph_read 811\nexpect mp_spent Q 2')
    assert not game.snapshot()['turns']['Q']['free']


def test_enemy_crawl_consumes_entire_mpa(pack_root, tmp_path):
    root = variant(tmp_path, pack_root, 'paragraphs.yaml', lambda data:
                   data['enemy_action'][802].update(effects=[{'move_via_card': {'mode': 'crawl'}}]))
    play(root, OPS + '\ngm place A D3\ngm place B C4\ngm activate 7 E2 crouch\n'
         'gm dice 0 0 5 1\ngm rounds enemy\nexpect enemy Q at E1 stance crouch\n'
         'expect mp_spent Q 4\nexpect not log paragraph_read 811')


def test_enemy_move_no_progress_budget(pack_root, tmp_path):
    import pytest
    root = variant(tmp_path, pack_root, 'paragraphs.yaml', lambda data: (
        data['enemy_action'][802].update(effects=[{'move_via_card': {'mode': 'run'}}]),
        data['enemy_move'][811].update(effects=[])))
    game = play(root, OPS + '\ngm place A A3\ngm place B A3\ngm activate 7 E1 stand\n'
                'gm dice 4 5\ngm rounds enemy\nexpect pending_dice 1')
    before = checkpoint(game)
    with pytest.raises(ValueError, match='budget'):
        game.dispatch('roll 1')
    assert checkpoint(game) == before


def test_enemy_paragraph_does_not_enter_public_view(pack_root):
    game = play(pack_root, ROUND + '\nA done\nB done\nroll 5')
    assert 802 in game.snapshot()['read']
    assert 802 not in game.player_view()['read']
    assert '802' not in game.query('log')
    assert 'fire_declared Q A' in game.query('log')
