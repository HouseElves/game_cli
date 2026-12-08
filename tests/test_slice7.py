"""Combat regressions using the synthetic pack and owner-supplied simplified mechanics."""
import pytest
from ambushkit import fire
from red_support import play, extend


@pytest.mark.parametrize('roll,expected', [(0, True), (9, False), (4, True), (5, False)])
def test_hit_boundary(roll, expected):
    assert fire.hits(4, roll) == expected


def test_ranged_suspension(pack_root, tmp_path):
    engine = play(pack_root, '''load ridge_farm
rules fire ranged
squad load
A enter A3
B enter A4
gm place A C2
gm place B C4
gm activate 7 E2 crouch
gm dice 1 2 9 5
gm rounds friendly
A fire Q''')
    assert engine.snapshot()['pending']['purpose'] == 'jam'
    extend(engine, 'roll 9 9')
    assert engine.snapshot()['pending']['purpose'] == 'hit'
    extend(engine, 'roll 9\nroll 9 9')
    assert engine.snapshot()['eligible'] == ['B']
    extend(engine, 'undo')
    assert engine.snapshot()['eligible'] == ['A', 'B']

from dataclasses import replace
from ambushkit import ranged
from ambushkit.dice import DiceSource
from ambushkit.engine import Engine
from ambushkit.fire import FireContext
from red_support import variant

STAGED = '''load ridge_farm
rules fire ranged
squad load
A enter A3
B enter A4
gm place A C2
gm place B C4
gm activate 7 E2 crouch
gm dice 1 2 9 5
gm rounds friendly'''


def shot(**changes):
    return replace(FireContext('A', 'Q', 'smg', 1, 2, 'stand', 'clear', 0, 0, 1), **changes)


def resolve(pack, ctx, rolls):
    draws = []
    dice = DiceSource(draws.append)
    dice.push(rolls)
    procedure = ranged.RangedResolver(pack.ranged).resolve(ctx, dice)
    with pytest.raises(StopIteration) as stopped:
        next(procedure)
    return stopped.value.value, draws, dice.remaining


@pytest.mark.parametrize('weapon,limits', [('pistol', (3, 5, 20)), ('semi', (6, 14, None)),
                                         ('smg', (4, 9, None)), ('BAR', (9, 16, None))])
def test_range_bands(pack, weapon, limits):
    for distance in range(35):
        short, medium, maximum = limits
        expected = distance if distance < 2 else (2 if distance <= short else 3 if distance <= medium
                                                   else 4 if maximum is None or distance <= maximum else None)
        assert ranged.range_band(pack.ranged, weapon, distance) == expected


@pytest.mark.parametrize('context,style,count,expected', [
    ({'range': 0}, 'aimed', 1, 8), ({'range': 1}, 'aimed', 1, 8),
    ({'range': 2}, 'aimed', 1, 7), ({'range': 5}, 'aimed', 1, 6),
    ({'range': 10}, 'aimed', 1, 5), ({'target_terrain': 'woods', 'target_stance': 'crouch'}, 'aimed', 1, 3),
    ({'target_terrain': 'brush', 'target_stance': 'prone'}, 'aimed', 1, 3),
    ({'target_terrain': 'rough', 'target_stance': 'prone', 'shooter_wounds': 1}, 'snap', 1, 0),
    ({'ws': 2, 'shooter_wounds': 1}, 'aimed', 1, 5),
    ({'target_terrain': 'woods'}, 'aimed', 3, 6),
    ({'weapon': 'semi', 'target_terrain': 'woods'}, 'aimed', 3, 4),
    ({'target_terrain': 'woods'}, 'snap', 3, 2),
])
def test_ranged_threshold(pack, context, style, count, expected):
    assert ranged.fire_number(pack.ranged, shot(**context), style, count) == expected


@pytest.mark.parametrize('weapon,style,percent', [('pistol','aimed',5), ('semi','snap',5), ('smg','snap',10), ('BAR','aimed',5)])
def test_jam_probability_boundaries(pack, weapon, style, percent):
    ctx = shot(weapon=weapon, style=style)
    for value in range(100):
        events, draws, left = resolve(pack, ctx, [*divmod(value, 10), 9, 9, 9])
        jammed = events[0][0] == 'weapon_jammed'
        assert jammed == (value < percent)
        assert left == (3 if jammed else 0)
        assert len(draws) == (2 if jammed else 5)


@pytest.mark.parametrize('weapon,percent', [('pistol',25), ('semi',25), ('smg',50), ('BAR',50)])
def test_depletion_probability_boundaries(pack, weapon, percent):
    for value in range(100):
        events, draws, left = resolve(pack, shot(weapon=weapon), [9, 9, 9, *divmod(value,10)])
        assert any(e[0] == 'clip_depleted' for e in events) == (value < percent)
        assert left == 0
        assert [d.purpose for d in draws] == ['jam','jam','hit','clip_depletion','clip_depletion']


@pytest.mark.parametrize('weapon,codes', [('pistol','PPPWWWWWIK'), ('semi','PPWWWWIIIK'),
                                           ('smg','PPWWWIIIKK'), ('BAR','PWWWIIIKKK')])
def test_damage_tables(pack, weapon, codes):
    outcomes = dict(P='panic', W='wound', I='incapacitate', K='kill')
    for die, code in enumerate(codes):
        events, draws, left = resolve(pack, shot(weapon=weapon), [9,9,0,die,9,9])
        assert ('damage_rolled','Q',die,outcomes[code]) in events
        assert left == 0


@pytest.mark.parametrize('primary,others,expected,remaining', [(7,[2,5,7],['Q','R','S'],0), (4,[4,0,0],['Q'],2), (0,[0,0,0],['Q'],2)])
def test_spillover_compares_primary_and_stops(pack, primary, others, expected, remaining):
    # Put all potential rolls in the bank. Depletion uses the next two after any failed spillover.
    events, draws, left = resolve(pack, shot(others=(('R',0),('S',1),('T',0))), [9,9,0,primary,*others,9,9])
    assert [e[1] for e in events if e[0]=='damage_rolled'] == expected
    assert left == remaining
    if 'S' in expected:
        assert ('apply_damage','S',1,'incapacitated') in events


def test_snap_turn_and_ammo(pack_root):
    game = play(pack_root, STAGED + '\ngm dice 9 9 9 0 0\nA fire Q snap smg')
    assert game.player_view()['snap_pending'] == ['A']
    assert game.snapshot()['soldiers']['A']['weapon_state']['smg']['clips'] == 2
    extend(game, '! A move 3\n! A stance crouch\n! A fire Q aimed\n! A clear_jam\n! A exit')
    extend(game, 'gm dice 9 9 9 9 9\nA fire Q snap')
    assert game.snapshot()['eligible'] == ['B']
    extend(game, '! A fire Q snap\nundo')
    assert game.player_view()['snap_pending'] == ['A']


def test_jam_ends_snap_turn_and_no_hit_dice(pack_root):
    game = play(pack_root, STAGED + '\ngm dice 0 9\nA fire Q snap')
    assert game.snapshot()['eligible'] == ['B']
    assert game.snapshot()['soldiers']['A']['weapon_state']['smg'] == {'condition':'jammed','clips':3}
    assert game.input_log()[-1]['draws'] == [{'value':0,'purpose':'jam','source':'forced'},
                                             {'value':9,'purpose':'jam','source':'forced'}]
    assert not any(e['type']=='fire_resolved' for e in game.events())


def test_wound_removes_round_turn_and_second_wound_incapacitation(pack_root):
    game = play(pack_root, STAGED + '\ngm dice 9 9 0 2 9 9\nA fire Q')
    q = game.snapshot()['enemies']['Q']
    assert (q['wounds'], q['stance'], q['MPA'], q['status']) == (1,'prone',2,'active')
    assert 'Q' not in game.snapshot()['ar']
    extend(game, 'gm dice 9 9 0 2 9 9\nB fire Q')
    assert game.snapshot()['enemies']['Q']['status'] == 'incapacitated'
    assert game.snapshot()['enemies']['Q']['wounds'] == 2
    assert game.snapshot()['eligible'] == ['A','B']  # pass two
    extend(game, '! A fire Q\nA done\nB done\nexpect mode operations')
    assert game.player_view()['enemies'][0]['status'] == 'incapacitated'


def test_jam_clear_repeated_in_operations(pack_root):
    game = play(pack_root, STAGED + '\ngm dice 0 0\nA fire Q\ngm dice 9 9 0 9 9 9\nB fire Q\nA done\nB done\nexpect mode operations')
    extend(game, 'gm dice 6 8 0\nA clear_jam')
    assert game.snapshot()['soldiers']['A']['weapon_state']['smg']['condition'] == 'ready'
    assert [d['purpose'] for d in game.input_log()[-1]['draws']] == ['clear_jam']*3
    extend(game, 'undo')
    assert game.snapshot()['soldiers']['A']['weapon_state']['smg']['condition'] == 'jammed'
    # Undo the bank as well, then break it on a 9.
    extend(game, 'undo\ngm dice 9\nA clear_jam smg\n! A clear_jam smg')
    assert game.snapshot()['soldiers']['A']['weapon_state']['smg']['condition'] == 'broken'


def test_jam_clear_consumes_round_turn(pack_root):
    game = play(pack_root, STAGED + '\ngm dice 0 0\nA fire Q\nB done\ngm dice 4 9 9 9 9 9')
    # Enemy missed; both Friendly units retain their second turns.
    assert game.snapshot()['eligible'] == ['A','B']
    extend(game, 'gm dice 6\nA clear_jam smg')
    assert game.snapshot()['soldiers']['A']['weapon_state']['smg']['condition'] == 'jammed'
    assert game.snapshot()['eligible'] == ['B']
    extend(game, '! A clear_jam smg')


def test_suspended_shot_save_and_resume(pack_root,tmp_path):
    game = play(pack_root, STAGED + '\nA fire Q\ngm dice 9')
    assert game.snapshot()['pending'] == {'count':1,'purpose':'jam'}
    path = tmp_path/'shot.jsonl'
    assert game.dispatch(f'save {path}')
    clone = Engine(pack_root)
    assert clone.dispatch(f'resume {path}')
    for session in (game,clone):
        extend(session,'roll 9\nroll 0\nroll 2\nroll 0 0')
    assert (game.snapshot(),game.input_log(),game.events()) == (clone.snapshot(),clone.input_log(),clone.events())
    extend(clone,'undo')
    assert clone.snapshot()['enemies']['Q']['wounds'] == 0
    assert clone.snapshot()['soldiers']['A']['weapon_state']['smg']['clips'] == 3


def test_random_enemy_selects_one_in_hex(pack_root):
    game = play(pack_root, STAGED.replace('gm place B C4','gm place B C2') + '\nA done\nB done\ngm dice 4 1 9 9 0 2 9 9')
    assert game.snapshot()['soldiers']['B']['wounds'] == 1
    assert game.snapshot()['soldiers']['A']['wounds'] == 0
    assert game.snapshot()['eligible'] == ['A']
    assert [d['purpose'] for d in game.input_log()[-1]['draws']][:2] == ['enemy_action','target_selection']
    assert 'weapon_state' not in game.player_view()['enemies'][0]


def test_panic_loses_remaining_turns_and_falls_prone(pack_root):
    game = play(pack_root, STAGED + '\ngm dice 9 9 0 0 9 9\nA fire Q')
    assert game.snapshot()['enemies']['Q']['panicked']
    assert game.snapshot()['enemies']['Q']['stance'] == 'crouch'
    extend(game,'B done\nA done\nB done')
    assert game.snapshot()['enemies']['Q']['stance'] == 'prone'
    assert not game.snapshot()['enemies']['Q']['panicked']
    assert game.snapshot()['round'] == 2
    assert not any(e['type']=='fire_declared' and e['args'][0]=='Q' for e in game.events())


def test_zero_ammo_rejects_before_dice(pack_root,tmp_path):
    root = variant(tmp_path,pack_root,'squad.yaml',lambda d:d['squad']['A'].update(clips={'smg':0}))
    game = play(root,STAGED+'\n! A fire Q\n! A fire Q aimed rifle')
    assert game.snapshot()['pending'] is None
    assert game.snapshot()['soldiers']['A']['weapon_state']['smg']['clips'] == 0
