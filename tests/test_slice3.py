"""Focused red-first engine spine regression tests, using synthetic content only."""
import json
import shutil

import pytest

from ambushkit.engine import Engine
from red_support import play, extend, variant
from test_engine_red import OPS


def checkpoint(game):
    return game.snapshot(), game.input_log(), game.events()


def test_partial_bank_undo_restores_exact_prefix(pack_root):
    game = play(pack_root, OPS + '\ngm dice 1')
    before = checkpoint(game)
    extend(game, 'B move 3\nexpect pending_dice 1\nexpect dice_remaining 0\nundo')
    assert checkpoint(game) == before
    extend(game, 'B move 3\nroll 1\nexpect para_read 101\nundo')
    assert checkpoint(game) == before


def test_gm_partial_and_excess(pack_root):
    game = play(pack_root, OPS + '\nB move 3\ngm dice 1\nexpect pending_dice 1\n'
                '! roll 1 2\ngm dice 1 7\nexpect dice_remaining 1\nexpect para_read 101')
    records = game.input_log()
    assert records[-1]['group'] == records[-2]['group'] == records[-3]['group']
    assert [d['value'] for r in records[-3:] for d in r['draws']] == [1, 1]
    assert all(d['purpose'] for r in records for d in r['draws'])
    extend(game, 'undo\nexpect at B A4\nexpect dice_remaining 0')


def test_resume_suspended_and_continue(pack_root, tmp_path):
    game = play(pack_root, OPS + '\ngm dice 1\nB move 3')
    path = tmp_path / 'suspended game.jsonl'
    assert game.dispatch(f'save "{path}"')
    clone = Engine(pack_root)
    assert clone.dispatch(f'resume "{path}"')
    assert checkpoint(clone) == checkpoint(game)
    for session in (game, clone):
        extend(session, 'roll 1\nexpect para_read 101')
    assert checkpoint(clone) == checkpoint(game)
    for session in (game, clone):
        extend(session, 'undo\nexpect at B A4\nexpect dice_remaining 1')
    assert checkpoint(clone) == checkpoint(game)


def test_rng_priority_and_undo(pack_root):
    game = play(pack_root, OPS + '\ndice rng 42\ngm dice 1')
    before = checkpoint(game)
    extend(game, 'B move 3')
    result = checkpoint(game)
    draws = game.input_log()[-1]['draws']
    assert [d['source'] for d in draws] == ['forced', 'rng']
    assert [d['value'] for d in draws] == [1, 1]
    extend(game, 'undo')
    assert checkpoint(game) == before
    extend(game, 'B move 3')
    assert checkpoint(game) == result


def test_unseeded_rng_is_materialized(pack_root, tmp_path):
    game = play(pack_root, OPS + '\ndice rng')
    assert len(game.input_log()[-1]['command'].split()) == 3
    path = tmp_path / 'seed.jsonl'
    assert game.dispatch(f'save {path}')
    copy = Engine(pack_root)
    assert copy.dispatch(f'resume {path}')
    assert checkpoint(copy) == checkpoint(game)


@pytest.mark.parametrize('command', ['gm dice 1 10', 'gm dice -1', 'gm dice', 'roll 1',
                                      'dice rng nonsense', 'dice manual 1', 'A move 6 6',
                                      'A enter A4', 'squad load', 'load ridge_farm'])
def test_rejected_command_is_atomic(pack_root, command):
    game = play(pack_root, OPS + '\ngm dice 4 5')
    before = checkpoint(game)
    assert not game.dispatch(command)
    assert checkpoint(game) == before


def test_resume_tampered_draw_is_atomic(pack_root, tmp_path):
    game = play(pack_root, OPS + '\ngm dice 1 1\nB move 3')
    path = tmp_path / 'bad.jsonl'
    assert game.dispatch(f'save {path}')
    lines = [json.loads(line) for line in path.read_text().splitlines()]
    lines[-1]['draws'][0]['value'] = 9
    path.write_text('\n'.join(json.dumps(line) for line in lines) + '\n')
    before = checkpoint(game)
    assert not game.dispatch(f'resume {path}')
    assert checkpoint(game) == before


def test_changed_content_rejected_on_resume(pack_root, tmp_path):
    root = tmp_path / 'content'
    shutil.copytree(pack_root, root)
    game = play(root, OPS)
    path = tmp_path / 'session.jsonl'
    assert game.dispatch(f'save {path}')
    mission = root / 'ridge_farm' / 'mission.yaml'
    mission.write_text(mission.read_text().replace('Ridge Farm', 'Changed Farm'))
    clone = Engine(root)
    before = checkpoint(clone)
    assert not clone.dispatch(f'resume {path}')
    assert checkpoint(clone) == before
    # Existing immutable content remains usable.
    extend(game, 'A move 3\nexpect at A B3')


def test_detached_snapshots_and_journal(pack_root):
    game = play(pack_root, OPS + '\ngm dice 1 1\nB move 3')
    before = checkpoint(game)
    game.snapshot()['mode'] = 'corrupted'
    game.input_log()[-1]['draws'][0]['value'] = 9
    game.events().clear()
    game.player_view()['soldiers'].clear()
    assert checkpoint(game) == before


def test_unimplemented_effect_rolls_back(pack_root, tmp_path):
    root = variant(tmp_path, pack_root, 'paragraphs.yaml',
                   lambda data: data['mission'][103].update(effects='manual'))
    game = play(root, OPS)
    before = checkpoint(game)
    with pytest.raises(NotImplementedError):
        game.dispatch('A move 3 2 3')  # reaches unsupported manual paragraph 103
    assert checkpoint(game) == before


def test_partial_draw_is_part_of_privileged_snapshot(pack_root):
    first = play(pack_root, OPS + '\ngm dice 1\nB move 3')
    second = play(pack_root, OPS + '\ngm dice 2\nB move 3')
    assert first.player_view() == second.player_view()
    assert first.snapshot() != second.snapshot()
    assert first.snapshot()['dice']['partial'] == [1]
    extend(first, 'roll 1')
    assert first.snapshot()['dice']['partial'] == []


def test_multiple_requests_and_sources():
    from ambushkit.dice import DiceSource, NeedDice, Draw
    draws = []
    source = DiceSource(draws.append)

    def action():
        first = yield from source.roll(2, 'first')
        second = yield from source.roll(1, 'second')
        return first, second

    source.push([3])
    procedure = action()
    assert next(procedure) == NeedDice(1, 'first')
    assert source.snapshot()['partial'] == [3]
    source.push([4], manual=True)
    assert next(procedure) == NeedDice(1, 'second')
    assert source.snapshot()['partial'] == []
    source.push([5, 6])
    with pytest.raises(StopIteration) as done:
        next(procedure)
    assert done.value.value == ((3, 4), (5,))
    assert draws == [Draw(3, 'first', 'forced'), Draw(4, 'first', 'manual'), Draw(5, 'second', 'forced')]
    assert source.remaining == 1


@pytest.mark.parametrize('data', ['', 'not JSON', '{"format":"hex1-input-journal","format":"duplicate"}\n',
                                  '{"format":"hex1-input-journal","version":99}\n'])
def test_bad_journal_rejection(pack_root, tmp_path, data):
    game = play(pack_root, OPS)
    path = tmp_path / 'bad.jsonl'
    path.write_text(data)
    before = checkpoint(game)
    assert not game.dispatch(f'resume {path}')
    assert checkpoint(game) == before


def test_undo_standalone_inputs_and_empty_session(pack_root):
    game = Engine(pack_root)
    initial = checkpoint(game)
    assert not game.dispatch('undo')
    extend(game, 'gm dice 1 2\ndice rng 99\nundo\nexpect dice_remaining 2\nundo')
    assert checkpoint(game) == initial
    extend(game, 'load ridge_farm\nundo')
    assert checkpoint(game) == initial


def test_save_failure_and_permissions(pack_root, tmp_path):
    import os
    import stat
    game = play(pack_root, OPS)
    before = checkpoint(game)
    assert not game.dispatch(f'save {tmp_path / "missing" / "game.jsonl"}')
    path = tmp_path / 'game.jsonl'
    assert game.dispatch(f'save {path}')
    if os.name == 'posix':
        assert stat.S_IMODE(path.stat().st_mode) == 0o600
    assert checkpoint(game) == before


def test_script_cli(pack_root, tmp_path, capsys):
    from ambushkit.cli import main
    path = tmp_path / 'demo.txt'
    path.write_text(OPS + '\ngm dice 1\nB move 3\nexpect pending_dice 1\nroll 1\nexpect para_read 101\n')
    assert main(['script', str(path), '--pack-root', str(pack_root)]) == 0
    output = capsys.readouterr().out
    assert 'paragraph_read 101' in output
    assert '"mode": "operations"' in output
    assert 'Something glints' not in output


def test_multihex_tail_is_resumed_once_and_undo_restores(pack_root, tmp_path):
    game = play(pack_root, OPS + '\ngm dice 1')
    before = checkpoint(game)
    extend(game, 'B move 3 2\nexpect at B B4\nexpect pending_dice 1\nexpect not sighting 1')
    path = tmp_path / 'route.jsonl'
    assert game.dispatch(f'save {path}')
    clone = Engine(pack_root)
    assert clone.dispatch(f'resume {path}')
    for session in (game, clone):
        extend(session, 'roll 1\nexpect at B C4\nexpect sighting 1\nexpect log_count soldier_entered B C4 1')
    assert checkpoint(game) == checkpoint(clone)
    extend(clone, 'undo')
    assert checkpoint(clone) == before


def test_continuation_failure_does_not_commit_dice(pack_root, tmp_path):
    root = variant(tmp_path, pack_root, 'paragraphs.yaml',
                   lambda data: data['mission'][106].update(effects='manual'))
    game = play(root, OPS + '\ngm dice 0\nB move 3')
    before = checkpoint(game)
    with pytest.raises(NotImplementedError):
        game.dispatch('roll 9')  # sum 9 -> effectful paragraph 106
    assert checkpoint(game) == before
    extend(game, 'roll 2\nexpect para_read 101\nexpect event_marker B4')
    assert game.input_log()[-1]['draws'] == [{'value': 2, 'purpose': 'event_check', 'source': 'manual'}]


def test_manual_mode_switch_preserves_forced_bank(pack_root):
    game = play(pack_root, OPS + '\ndice rng 77\ngm dice 1\ndice manual\nB move 3\nexpect pending_dice 1')
    extend(game, '! dice rng 42\n! resume missing.jsonl\nroll 1\nexpect para_read 101')
    assert game.input_log()[-1]['draws'][0]['source'] == 'manual'
