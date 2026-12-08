"""Execute line-oriented scripts through the shared command dispatcher."""
from pathlib import Path
import shlex

from ambushkit.engine import Engine


def assert_expectation(engine: Engine, expression: str) -> None:
    """Assert the implemented subset of SPEC 8.4 without evaluating host code."""
    parts = shlex.split(expression)
    negate = bool(parts and parts[0] == 'not')
    if negate:
        parts.pop(0)
    if not parts:
        raise AssertionError('Empty expectation')
    verb, *args = parts
    state = engine.snapshot()
    events = engine.events()
    if verb == 'mode' and len(args) == 1:
        actual = state['mode'] == args[0]
    elif verb == 'condition' and len(args) == 1:
        actual = state['condition'] == int(args[0])
    elif verb in ('at', 'stance') and len(args) == 2:
        actual = state['soldiers'].get(args[0], {}).get('hex' if verb == 'at' else 'stance') == args[1]
    elif verb in ('sighting', 'para_read', 'event_marker') and len(args) == 1:
        key = {'sighting': 'sightings', 'para_read': 'read', 'event_marker': 'markers'}[verb]
        actual = (args[0] if verb == 'event_marker' else int(args[0])) in state[key]
    elif verb == 'para_skipped' and len(args) == 1:
        actual = any(event['type'] == 'paragraph_skipped' and event['args'] == [int(args[0])] for event in events)
    elif verb in ('dice_remaining', 'pending_dice') and len(args) == 1:
        count = len(state['dice']['bank']) if verb == 'dice_remaining' else (state['pending'] or {}).get('count', 0)
        actual = count == int(args[0])
    elif verb == 'log' and args:
        actual = any(event['type'] == args[0] and (len(args) == 1 or list(map(str, event['args'])) == args[1:])
                     for event in events)
    elif verb == 'log_count' and len(args) >= 2:
        actual = sum(event['type'] == args[0] and (len(args) == 2 or list(map(str, event['args'])) == args[1:-1])
                     for event in events) == int(args[-1])
    elif verb in ('round', 'vp') and len(args) == 1:
        actual = state[verb] == int(args[0])
    elif verb in ('aware', 'unaware') and len(args) == 1:
        actual = args[0] in state['soldiers'] and state['soldiers'][args[0]]['aware'] == (verb == 'aware')
    elif verb == 'advantage' and len(args) == 1:
        actual = state['advantage'] == args[0]
    elif verb == 'ar' and len(args) in (2, 3):
        actual = state['ar'].get(args[0]) == args[1:]
    elif verb == 'enemy' and len(args) >= 2:
        enemy = state['enemies'].get(args[0], {})
        rest = args[1:]
        actual = bool(enemy)
        if rest[0] in ('active', 'removed', 'exited', 'killed', 'incapacitated'):
            actual = actual and enemy['status'] == rest.pop(0)
        if rest:
            if len(rest) != 4 or rest[0] != 'at' or rest[2] != 'stance':
                raise AssertionError(f'Malformed enemy expectation: {expression}')
            actual = actual and enemy['hex'] == rest[1] and enemy['stance'] == rest[3]
    elif verb == 'para_read_this_round' and len(args) == 1:
        actual = int(args[0]) in state['round_read']
    elif verb == 'mp_spent' and len(args) == 2:
        actual = state['turns'].get(args[0], {}).get('spent') == int(args[1])
    elif verb == 'victory' and not args:
        actual = state['victory']
    elif verb == 'wounds' and len(args) == 2:
        actual = state['soldiers'].get(args[0], state['enemies'].get(args[0], {})).get('wounds') == int(args[1])
    elif verb == 'killed' and len(args) == 1:
        actual = state['soldiers'].get(args[0], state['enemies'].get(args[0], {})).get('status') == 'killed'
    else:
        raise AssertionError(f'Unknown or malformed expectation: {expression}')
    if actual == negate:
        raise AssertionError(f'Expectation failed: {expression}')


def run_script(path: Path, pack_root: Path) -> Engine:
    """Run a manual-mode script, checking rejection and assertion integrity."""
    engine = Engine(pack_root)
    for number, raw in enumerate(path.read_text(encoding='utf-8').splitlines(), 1):
        try:
            tokens = shlex.split(raw, comments=True)
            if not tokens:
                continue
            if tokens[0] == 'expect':
                assert_expectation(engine, shlex.join(tokens[1:]))
            elif tokens[0] == '!':
                before = engine.snapshot(), engine.input_log(), engine.events()
                assert not engine.dispatch(shlex.join(tokens[1:])), 'Expected rejection'
                assert (engine.snapshot(), engine.input_log(), engine.events()) == before, 'Rejected command mutated state'
            else:
                assert engine.dispatch(shlex.join(tokens)), 'Command rejected'
        except (AssertionError, ValueError) as exc:
            raise AssertionError(f'{path}: line {number}: {raw}\n{exc}\nLast events: {engine.events()[-10:]}') from exc
    return engine
