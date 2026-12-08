"""Line-oriented terminal and JSON adapters. All game commands use Engine.dispatch."""
import json
import shlex
from typing import TextIO

from ambushkit.engine import Engine

HELP = '''Commands (decimal dice 0–9):
  load <pack> | squad load | briefing | map | status | look <L> | log [n]
  rules fire stub|standin|ranged | dice manual | dice rng [seed]
  <L> enter <hex> | <L> move <direction> [direction ...]
  <L> stance stand|crouch|prone | <L> fire <target> [aimed|snap] [weapon]
  <L> clear_jam [weapon] | <L> done | <L> exit
  roll <die> [die ...] | undo | save <file> | resume <file>
  help | quit
Directions: 1 N, 2 NE, 3 SE, 4 S, 5 SW, 6 NW.
Local GM escape commands: see SPEC.md §8.3. GM reveal can disclose spoilers.
'''


def _narrate(event: dict) -> str:
    return ' '.join([event['type'], *map(str, event['args']), *([event['text']] if 'text' in event else [])])


class CommandSession:
    """Translate one command into a versioned response; no independent game state."""

    def __init__(self, engine: Engine, *, machine: bool = False) -> None:
        self.engine = engine
        self.machine = machine

    def _response(self, *, ok: bool, error: str | None = None, output: str = '',
                  events: list | None = None, reset: bool = False) -> dict:
        return {'protocol': 1, 'ok': ok, 'error': error, 'output': output,
                'state': self.engine.player_view(), 'board': self.engine.public_board(),
                'briefing': self.engine.briefing(), 'events': events or [], 'reset_log': reset}

    def execute(self, command: str) -> dict:
        """Execute one input, report public event additions or a replacement log."""
        try:
            parts = shlex.split(command)
            if not parts:
                return self._response(ok=False, error='Empty command')
            if self.machine and parts[0] in ('gm', 'save', 'resume'):
                return self._response(ok=False, error='Privileged command unavailable in machine mode')
            if parts == ['help']:
                return self._response(ok=True, output=HELP)
            if parts == ['briefing']:
                briefing = self.engine.briefing()
                return self._response(ok=True, output='\n'.join(briefing.values()) if briefing else 'No mission loaded.')
            if parts[0] in ('status', 'map', 'look', 'log'):
                return self._response(ok=True, output=self.engine.query(command, allow_reveal=not self.machine))
            before = self.engine.public_events()
            if not self.engine.dispatch(command):
                state = self.engine.player_view()
                reason = 'Command rejected'
                if state['pending']:
                    reason += '; awaiting dice'
                elif state['eligible']:
                    reason += '; eligible: ' + ', '.join(state['eligible'])
                return self._response(ok=False, error=reason)
            after = self.engine.public_events()
            reset = parts[0] in ('undo', 'resume') or after[:len(before)] != before
            output = {'undo': 'Undo complete.', 'resume': 'Game resumed.', 'save': 'Game saved.'}.get(parts[0], '')
            if parts[0] == 'load' and self.engine.briefing():
                output = '\n'.join(self.engine.briefing().values())
            return self._response(ok=True, output=output, events=after if reset else after[len(before):], reset=reset)
        except NotImplementedError:
            return self._response(ok=False, error='Feature not implemented')
        except (ValueError, OSError, RecursionError):
            # Exceptions may include hidden paragraph identifiers, paths or content.
            return self._response(ok=False, error='Invalid command or content; use validate for pack diagnostics')


def run_repl(engine: Engine, source: TextIO, output: TextIO, *, prompt: bool = True) -> None:
    """Run an interactive or redirected terminal session until EOF or quit."""
    session = CommandSession(engine)
    print('Hex 1 — type help for commands.', file=output)
    while True:
        if prompt:
            print('hex1> ', end='', file=output, flush=True)
        try:
            line = source.readline()
        except KeyboardInterrupt:
            print('\nSession interrupted; no automatic save.', file=output)
            return
        if not line or line.strip() in ('quit', 'exit'):
            return
        if not line.strip():
            continue
        result = session.execute(line)
        if not result['ok']:
            print('Rejected: ' + result['error'], file=output)
        else:
            if result['output']:
                print(result['output'], file=output)
            if result['reset_log']:
                print('--- Reconstructed log ---', file=output)
            for event in result['events']:
                print(_narrate(event), file=output)
        state = result['state']
        if state['pending']:
            pending = state['pending']
            print(f"Roll {pending['count']} decimal dice ({pending['purpose']}): roll <values>", file=output)
        elif state['eligible']:
            print('Eligible: ' + ', '.join(state['eligible']), file=output)
        if state['victory'] or state['defeat']:
            print('Victory!' if state['victory'] else 'Defeat.', file=output)
        output.flush()


def run_machine(engine: Engine, source: TextIO, output: TextIO) -> None:
    """Read one JSON command object and emit one JSON response per input line."""
    session = CommandSession(engine, machine=True)
    for line in source:
        try:
            request = json.loads(line)
            if not isinstance(request, dict) or set(request) != {'command'} or not isinstance(request['command'], str):
                raise ValueError('Invalid request')
            response = session.execute(request['command'])
        except (ValueError, RecursionError):
            response = session._response(ok=False, error='Expected JSON object with one string command field')
        print(json.dumps(response, ensure_ascii=True, allow_nan=False), file=output, flush=True)
