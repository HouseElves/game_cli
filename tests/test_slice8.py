"""Exercise the actual human and machine adapters against the shared engine."""
import io
import json
from pathlib import Path

import pytest

from ambushkit.engine import Engine
from ambushkit.repl import run_repl, run_machine, CommandSession

ROOT = Path(__file__).resolve().parents[1] / 'content'


def test_repl_suspension_and_undo():
    """Present outstanding dice, resolve and undo through ordinary input."""
    out = io.StringIO()
    game = Engine(ROOT)
    run_repl(game, io.StringIO('load ridge_farm\nsquad load\nB enter A4\nB move 3\nroll 1 1\nundo\nquit\n'), out, prompt=False)
    assert 'event_check' in out.getvalue()
    assert 'Artillery rumbles' in out.getvalue()
    assert game.player_view()['soldiers']['B']['hex'] == 'A4'
    assert 'Undo' in out.getvalue()


def test_machine_one_response_per_line():
    """Malformed JSON and rejected commands do not terminate the stream."""
    commands = ['{', '[]', '{"command": 7}', '{"command":"load ridge_farm"}',
                '{"command":"squad load"}', '{"command":"B enter A4"}',
                '{"command":"B move 3"}', '{"command":"roll 12 1"}',
                '{"command":"roll 1 1"}', '{"command":"undo"}']
    out = io.StringIO()
    run_machine(Engine(ROOT), io.StringIO('\n'.join(commands)), out)
    results = [json.loads(line) for line in out.getvalue().splitlines()]
    assert len(results) == len(commands)
    assert [r['ok'] for r in results] == [False, False, False, True, True, True, True, False, True, True]
    assert results[6]['state']['pending']['count'] == 2
    assert results[7]['state'] == results[6]['state']
    assert results[8]['events'][-1]['type'] == 'event_marker'
    assert results[9]['reset_log'] is True
    assert results[9]['state']['soldiers']['B']['hex'] == 'A4'
    assert len(results[3]['board']['hexes']) == 36
    assert results[3]['briefing']['title'] == 'Ridge Farm'


@pytest.mark.parametrize('command', ['gm reveal on', 'gm dice 0', 'save /tmp/foo', 'resume /tmp/foo', 'load ../foo'])
def test_machine_privileged_commands_rejected(command):
    game = Engine(ROOT)
    session = CommandSession(game, machine=True)
    assert not session.execute(command)['ok']
    assert game.input_log() == []


def test_machine_never_uses_gm_projection():
    game = Engine(ROOT)
    for cmd in ['load ridge_farm', 'squad load', 'gm activate 7 E2 crouch', 'gm reveal on']:
        assert game.dispatch(cmd)
    session = CommandSession(game, machine=True)
    result = session.execute('status')
    assert result['ok']
    assert result['state']['enemies'] == []
    assert 'enemy_activated' not in json.dumps(result)
    assert 'rng_state' not in json.dumps(result)
    assert 'E2' not in result['output'] or result['output'] == ''


def test_repl_save_resume_and_bad_load(tmp_path):
    game = Engine(ROOT)
    path = tmp_path / 'my save.jsonl'
    text = f'load nonexistent\nload ridge_farm\nsquad load\nB enter A4\nsave "{path}"\nB move 3\nundo\nresume "{path}"\nquit\n'
    out = io.StringIO()
    run_repl(game, io.StringIO(text), out, prompt=False)
    assert path.is_file()
    assert game.player_view()['soldiers']['B']['hex'] == 'A4'
    assert 'Rejected' in out.getvalue()


def test_full_mission_through_machine():
    """Play A with ordinary manual dice commands instead of a privileged bank."""
    session = CommandSession(Engine(ROOT), machine=True)
    dice = iter([1, 1, 2, 1, 7, 4, 5, 3, 3, 3, 9, 8, 6, 9])
    for command in ('load ridge_farm', 'squad load', 'A enter A3', 'B enter A4',
                    'B move 3', 'B move 2', 'A move 3 2 3', 'B fire Q',
                    'A move 2', 'B stance prone', 'B done', 'A done', 'B done',
                    'A move 3', 'A exit'):
        result = session.execute(command)
        assert result['ok'], (command, result)
        while result['state']['pending']:
            count = result['state']['pending']['count']
            result = session.execute('roll ' + ' '.join(str(next(dice)) for _ in range(count)))
            assert result['ok'], result
    assert result['state']['victory']
    assert list(dice) == []
    assert not session.execute('undo')['state']['victory']


def test_actual_module_machine_process():
    """Check the real module entry point and stdout framing."""
    import os
    import subprocess
    import sys
    project = ROOT.parent
    run = subprocess.run([sys.executable, '-m', 'ambushkit', 'machine', '--pack-root', str(ROOT)],
                         cwd=project, env={**os.environ, 'PYTHONPATH': str(project / 'src')},
                         input='{"command":"load ridge_farm"}\n{"command":"squad load"}\n',
                         text=True, capture_output=True, check=True)
    results = [json.loads(line) for line in run.stdout.splitlines()]
    assert len(results) == 2 and all(row['ok'] for row in results)
    assert not run.stderr
