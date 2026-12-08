"""Focused command scenarios independent of full playthrough scripts."""
import pytest
from red_support import red, play, extend, variant

SETUP = 'load ridge_farm\nsquad load'
OPS = SETUP + '\nA enter A3\nB enter A4'
STAGED = OPS + '\ngm place A C2\ngm place B C4\ngm activate 7 E2 crouch\ngm sighting 2'
ROUND = STAGED + '\ngm dice 1 2 9 5\ngm rounds friendly'

# Each scenario is independently staged; all commands use the production dispatcher.
CASES = {
    'G2': {
        'prone_operations': OPS + '\nA stance prone\n! A move 3\nexpect at A A3',
        'offmap_atomic': OPS + '\n! A move 3 5 5\nexpect at A A3',
        'round_mpa': ROUND + '\n! A move 4 4 4\nexpect at A C2',
        'crawl_full_mpa': ROUND + '\nA stance crouch\n! A move 1 1\nA move 1\nexpect at A C1\nexpect mp_spent A 4',
        'paid_stance_blocks_crawl': ROUND + '\nA stance prone\nA stance crouch\nexpect mp_spent A 1\n! A move 1',
        'noop_stance': ROUND + '\nA stance stand\nA stance crouch\nexpect mp_spent A 0\nA stance stand\nexpect mp_spent A 1',
        'shared_hex_departure': OPS + '\ngm place A E3\ngm place B A3\ngm activate 7 E3 crouch\ngm sighting 2\ngm dice 0 0 9 5\ngm rounds friendly\nA move 3\nexpect at A F3',
        'stop_on_opponent': OPS + '\ngm place A D1\ngm place B C4\ngm activate 7 E2 crouch\ngm sighting 2\ngm dice 0 0 9 5\ngm rounds friendly\nA move 3 4\nexpect at A E2',
    },
    'G4': {
        'forced_queue_manual_suspend': OPS + '\ngm dice 1\nB move 3\nexpect pending_dice 1\nexpect dice_remaining 0\nroll 1\nexpect para_read 101\nexpect event_marker B4',
        'invalid_roll': OPS + '\nB move 3\nexpect pending_dice 2\n! roll 10 0\nexpect pending_dice 2\nroll 1 1\nexpect para_read 101',
        'suspended_rejects_other_action': OPS + '\nB move 3\n! A move 3\nexpect at A A3\nexpect pending_dice 2',
        'undo_movement': OPS + '\nA move 3\nexpect at A B3\nundo\nexpect at A A3',
    },
    'G5': {
        'entry_edge': SETUP + '\n! A enter C3\nA enter A3\nexpect mode operations\nexpect stance A stand',
        'event_and_marker': OPS + '\ngm dice 1 1\nB move 3\nexpect para_read 101\nexpect event_marker B4\nexpect dice_remaining 0',
        'event_marker_suppression': OPS + '\ngm marker event B4\ngm dice 1 1\nB move 3\nexpect not para_read 101\nexpect dice_remaining 2',
        'sighting_entry_suppression': OPS + '\ngm sighting 1\ngm place B B4\nB move 2\nexpect not para_read 102\nexpect at B C4',
        'sighting_marked': OPS + '\ngm place B B4\nB move 2\nexpect para_read 102\nexpect sighting 1',
        'event_none_marker': OPS + '\ngm dice 9 9\nB move 3\nexpect event_marker B4\nexpect not para_read 101',
        'pc_zero': OPS + '\ngm place A C3\ngm dice 0\nA move 3\nexpect para_read 104\nexpect mode rounds',
        'pc_nine_activation_zero': OPS + '\ngm place A C3\ngm dice 9 0\nA move 3\nexpect para_read 105\nexpect mode rounds',
        'activation_nine': OPS + '\ngm place A C3\ngm dice 9 9\nA move 3\nexpect mode operations\nexpect not para_read 105',
        'interrupted_movement': OPS + '\ngm place A C3\ngm dice 0\nA move 3 2\nexpect at A D3\nexpect mode rounds',
        'condition_event_only': OPS + '\ngm place A D2\ngm marker event B4\ngm dice 1 3\ngm condition 2\nexpect condition 2\nexpect event_marker D2\nexpect not event_marker B4\nexpect dice_remaining 2\nexpect not para_read 101',
    },
    'G6': {
        'activation_awards_vp': OPS + '\ngm activate 7 E2 crouch\nexpect vp 1',
        'round_one_awareness_los': OPS + '\ngm place A D3\ngm place B C4\ngm activate 7 E2 crouch\ngm dice 1 7 4\ngm rounds friendly\nexpect aware B\nexpect unaware A\nexpect round 1\nexpect dice_remaining 0',
        'round_two_awareness': OPS + '\ngm place A D3\ngm place B C4\ngm activate 7 E2 crouch\ngm dice 1 7 4 5 3 3 3 9 8\ngm rounds friendly\nB done\nexpect round 2\nexpect aware A\nexpect dice_remaining 0',
    },
    'G7': {
        'initiative_override_on_tie': OPS + '\ngm place A C2\ngm place B C4\ngm place A C3\ngm dice 0 0 5 5\nA move 3\nexpect advantage friendly',  # override wins despite tied dice
        'override_still_rolls': ROUND + '\nexpect advantage friendly\nexpect ar A two advantage\nexpect ar B two advantage\nexpect ar Q one disadvantage\nexpect dice_remaining 0',
        'wrong_slot': ROUND + '\nA done\n! A done\nB done\nexpect pending_dice 1',
        'panic_no_turns': STAGED + '\ngm dice 0 0 0 5\ngm rounds friendly\nexpect ar A panic\nexpect ar B panic\nexpect pending_dice 1',
        'friendly_order_arbitrary': ROUND + '\nB done\nA done\nexpect pending_dice 1',
    },
    'G8': {
        'first_turn_para': STAGED + '\ngm dice 1 2 7 4 9\ngm rounds friendly\nA done\nB done\nexpect log paragraph_read 802\nexpect log fire_declared Q A',
        'closest_target_stub': STAGED + '\ngm dice 1 2 7 4 5\ngm rounds friendly\nA done\nB done\nexpect log fire_declared Q A',
        'self_preservation_and_move_ref': OPS + '\ngm place A E3\ngm place B C4\ngm activate 7 E2 crouch\ngm sighting 2\ngm dice 1 7 4 5 1 0 0 9 8 6\ngm rounds friendly\nB done\nA done\nB done\nexpect log paragraph_read 804\nexpect log paragraph_read 811\nexpect enemy Q at F1 stance prone\nexpect mp_spent Q 4',
    },
    'G9': {
        'exit_victory_undo': OPS + '\ngm condition 2\ngm place A F3\nA exit\nexpect victory\nundo\nexpect at A F3\nexpect not victory',
        'nonedge_exit_rejected': OPS + '\n! A exit\nexpect at A A3',
        'unseen_end_round_hook': OPS + '\ngm place A E3\ngm place B C4\ngm activate 7 E2 crouch\ngm sighting 2\ngm dice 1 7 4 5 1 0 0 9 8 6 9\ngm rounds friendly\nB done\nA done\nB done\nA done\nB done\nexpect enemy Q removed\nexpect mode operations\nexpect condition 2\nexpect para_read 109\nexpect unaware A',
    },
    'G13': {
        'stub_no_dice': ROUND + '\nA fire Q\nexpect log fire_declared A Q\nexpect dice_remaining 0',
        'fire_invalid_target': ROUND + '\n! A fire Z\nexpect at A C2',
        'fire_blocked_los': OPS + '\ngm place A D3\ngm place B C4\ngm activate 7 E2 crouch\ngm dice 1 7 4 5 1 0 0 9 8\ngm rounds friendly\nB done\n! A fire Q',
    },
}


def scenarios(goal):
    return list(CASES[goal].items())

# Generate separately marked test items, keeping descriptive ids for selection/review.
@pytest.mark.parametrize('goal,name,commands', [
    pytest.param(goal,name,commands, id=f'{goal}-{name}', marks=[pytest.mark.goal(goal)] + (
        [] if goal in ('G2', 'G4', 'G5', 'G6', 'G7', 'G8', 'G9', 'G13') else [pytest.mark.xfail(strict=True, raises=NotImplementedError, reason=f'{goal}: implementation pending')]))
    for goal, cases in CASES.items() for name,commands in cases.items()])
def test_scenario(pack_root,goal,name,commands):
    play(pack_root, commands)


@pytest.mark.goal('G4')
def test_seeded_replay_and_save_resume(pack_root,tmp_path):
    first = play(pack_root, OPS + '\ndice rng 42\nB move 3')
    state,events,log = first.snapshot(),first.events(),first.input_log()
    file = tmp_path / 'session.jsonl'
    assert first.dispatch(f'save {file}')
    assert file.is_file()
    from ambushkit.engine import Engine
    second = Engine(pack_root)
    assert second.dispatch(f'resume {file}')
    assert second.snapshot() == state
    assert second.events() == events
    assert second.input_log() == log


@pytest.mark.goal('G4')
def test_query_does_not_change_game(pack_root):
    game = play(pack_root, OPS)
    before = game.snapshot(),game.input_log(),game.events()
    for command in ('status','map','look A','log'):
        assert isinstance(game.query(command),str)
    assert (game.snapshot(),game.input_log(),game.events()) == before


@pytest.mark.goal('G5')
def test_paragraph_suppression_through_goto(pack_root,tmp_path):
    def edit(data):
        data['mission'][101]['effects'] = [{'goto':102}]
    root = variant(tmp_path,pack_root,'paragraphs.yaml',edit)
    play(root, OPS + '\ngm sighting 1\ngm dice 1 1\nB move 3\nexpect para_skipped 102\nexpect not para_read 102')


@pytest.mark.goal('G5')
def test_pc_extremes_outside_threshold(pack_root,tmp_path):
    def edit(data):
        data['mission'][103]['effects'][0]['pc_check']['mod'] = -20
    root = variant(tmp_path,pack_root,'paragraphs.yaml',edit)
    play(root, OPS + '\ngm place A C3\ngm dice 0\nA move 3\nexpect para_read 104')


@pytest.mark.goal('G11')
def test_unseen_enemy_noninterference(pack_root):
    before = play(pack_root, OPS + '\ngm place A D3\ngm place B D3')
    after = play(pack_root, OPS + '\ngm place A D3\ngm place B D3\ngm activate 7 E2 crouch')
    # A hidden activation may legitimately affect VP, so compare only visible enemies and map.
    assert before.player_view()['enemies'] == after.player_view()['enemies'] == []
    assert before.query('map') == after.query('map')
    assert before.gm_view()['enemies'] != after.gm_view()['enemies']


@pytest.mark.goal('G11')
def test_visible_enemy_in_projection(pack_root):
    game = play(pack_root, STAGED)
    assert any(enemy['letter']=='Q' for enemy in game.player_view()['enemies'])


@pytest.mark.goal('G11')
def test_unread_paragraph_not_in_queries(pack_root,raw_pack):
    game = play(pack_root, OPS)
    for command in ('status','map','look A','log'):
        output = game.query(command)
        for section in raw_pack['paragraphs'].values():
            for paragraph in section.values():
                assert paragraph['text'] not in output


@pytest.mark.goal('G7')
def test_unoverridden_tie_goes_to_enemy(pack_root,tmp_path):
    def edit(data):
        data['mission'][104]['effects'][1] = {'commence_rounds':{}}
    root = variant(tmp_path,pack_root,'paragraphs.yaml',edit)
    play(root, OPS + '\ngm place A C3\ngm place B C4\ngm dice 0 0 5 5\nA move 3\nexpect advantage enemy')


@pytest.mark.goal('G6')
def test_round_three_automatic_awareness(pack_root):
    # A is out of sight in R1, fails the R2 check, and gets no R2 action.
    # B and Q both have one turn in R1/R2; Q lies prone on its second turn.
    play(pack_root, OPS + '\ngm place A D3\ngm place B C4\ngm activate 7 E2 crouch\n'
         'gm dice 1 7 4 5 9 0 0 4 3 9 0 0 4 3\ngm rounds friendly\n'
         'B done\nexpect round 2\nexpect unaware A\nB done\nexpect round 3\nexpect aware A\nexpect aware B')


@pytest.mark.goal('G7')
def test_forced_enemy_two_turns(pack_root):
    play(pack_root, OPS + '\ngm place A C3\ngm place B C4\ngm dice 9 0 0 5 5\n'
         'A move 3\nexpect advantage enemy\nexpect ar Q two advantage')


@pytest.mark.goal('G8')
def test_exit_ref_skips_remaining_effects(pack_root,tmp_path):
    def edit(data):
        data['enemy_action'][802]['effects'] = [{'stance':{'to':'stand'}},
            {'move_via_card':{'mode':'run'}},{'condition':2}]
    root = variant(tmp_path,pack_root,'paragraphs.yaml',edit)
    # Q starts at F1; both friends at A3, with no LOS to F1.
    play(root, OPS + '\ngm place B A3\ngm activate 7 F1 stand\n'
         'gm dice 4 5 1\ngm rounds enemy\nexpect enemy Q exited\nexpect condition 1')


@pytest.mark.goal('G5')
def test_round_entry_event_does_not_roll(pack_root):
    # C2 -> B2 (SW from even column). B2 has an Event entry.
    play(pack_root, ROUND + '\nA move 5\nexpect at A B2\nexpect not para_read 101\nexpect dice_remaining 0')


@pytest.mark.goal('G11')
def test_gm_reveal_explicit(pack_root):
    game = play(pack_root, OPS + '\ngm place A D3\ngm place B D3\ngm activate 7 E2 crouch')
    hidden = game.query('map')
    assert game.dispatch('gm reveal on')
    revealed = game.query('map')
    assert revealed != hidden
    assert game.dispatch('gm reveal off')
    assert game.query('map') == hidden


@pytest.mark.goal('G8')
def test_enemy_stops_on_occupied_hex(pack_root,tmp_path):
    def edit(data):
        data['enemy_action'][802]['effects'] = [{'move_via_card':{'mode':'run'}}]
    root = variant(tmp_path,pack_root,'paragraphs.yaml',edit)
    play(root, OPS + '\ngm place A D3\ngm place B A3\ngm activate 7 C3 stand\n'
         'gm dice 0 0 0 5 1\ngm rounds enemy\nexpect enemy Q active at D3 stance stand')


@pytest.mark.goal('G8')
def test_enemy_no_target_in_sight(pack_root):
    play(pack_root, OPS + '\ngm place B A3\ngm activate 7 F1 stand\n'
         'gm dice 4 5 1\ngm rounds enemy\nexpect not log fire_declared Q A\n'
         'expect not log fire_declared Q B\nexpect round 2')


@pytest.mark.goal('G8')
def test_closest_tie_lower_letter(pack_root):
    play(pack_root, OPS + '\ngm place A D1\ngm place B D2\ngm activate 7 E2 crouch\n'
         'gm dice 0 0 0 5 4\ngm rounds enemy\nexpect log fire_declared Q A\n'
         'expect not log fire_declared Q B')


@pytest.mark.goal('G9')
def test_end_round_hook_expires(pack_root,tmp_path):
    def edit(data):
        data['enemy_action'][802]['effects'] = [
            {'at_end_of_round_if_unseen':[{'remove_enemy':'self'},{'condition':2}]}]
    root = variant(tmp_path,pack_root,'paragraphs.yaml',edit)
    play(root, OPS + '\ngm place A D3\ngm place B C4\ngm activate 7 E2 crouch\n'
         'gm dice 1 7 4 5 1 0 0 4 3 9 0 0 4 3\ngm rounds friendly\n'
         'B done\nexpect round 2\nA done\nB move 4\nexpect round 3\n'
         'expect enemy Q active at E2 stance prone\nexpect condition 1')


@pytest.mark.goal('G9')
def test_condition_change_rechecks_stop_on_rounds(pack_root,tmp_path):
    def edit(data):
        data['conditions'][2]['hexes']['D2']['entry'] = {'para':105}
    root = variant(tmp_path,pack_root,'mission.yaml',edit)
    play(root, OPS + '\ngm place A D2\ngm place B E3\ngm condition 2\n'
         'expect mode rounds\nexpect para_read 105\nexpect not para_read 109')


@pytest.mark.goal('G9')
def test_condition_switch_during_rounds_no_recheck(pack_root,tmp_path):
    def edit(data):
        data['enemy_action'][802]['effects'] = [{'condition':2}]
    root = variant(tmp_path,pack_root,'paragraphs.yaml',edit)
    play(root, OPS + '\ngm place A E3\ngm place B C4\ngm activate 7 E2 crouch\n'
         'gm dice 1 7 4 5\ngm rounds friendly\nB done\nexpect condition 2\n'
         'expect mode rounds\nexpect not para_read 109')


@pytest.mark.goal('G6')
def test_round_two_event_not_tied_to_hex(pack_root):
    play(pack_root, OPS + '\ngm place A D3\ngm place B C4\ngm activate 7 E2 crouch\n'
         'gm dice 1 7 4 5 1 1 1 9 8\ngm rounds friendly\nB done\n'
         'expect round 2\nexpect para_read 101\nexpect not event_marker D3\n'
         'expect not event_marker C4')


@pytest.mark.goal('G5')
def test_nine_fails_above_threshold(pack_root,tmp_path):
    def edit(data):
        check = data['mission'][103]['effects'][0]['pc_check']
        check['mod'] = 20
        check['fail'][0]['activation_check']['mod'] = 20
    root = variant(tmp_path,pack_root,'paragraphs.yaml',edit)
    play(root, OPS + '\ngm place A C3\ngm dice 9 9\nA move 3\n'
         'expect not para_read 104\nexpect not para_read 105\nexpect mode operations')
