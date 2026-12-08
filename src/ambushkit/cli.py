"""Expose the scaffold's command-line entry point."""

import argparse
import sys
from pathlib import Path
from collections.abc import Sequence

from ambushkit import __version__
from ambushkit.content import load_pack
from ambushkit.view import render_board
from ambushkit.script import run_script
from ambushkit.engine import Engine
from ambushkit.repl import run_repl, run_machine


def main(argv: Sequence[str] | None = None) -> int:
    """Expose static diagnostics and the deterministic script runner."""
    parser = argparse.ArgumentParser(
        prog="ambushkit",
        description="Programmed-solitaire game engine (interactive CLI, scripts and machine protocol).",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    # Preserve the existing unrecognized-command diagnostic for gameplay verbs.
    parser.add_argument('command', nargs='?', metavar='COMMAND', help='play, machine, validate, map or script')
    parser.add_argument('pack', nargs='?', type=Path, metavar='PACK')
    parser.add_argument('--pack-root', type=Path, default=Path('content'), help='content root for script mode')
    args, unknown = parser.parse_known_args(argv)
    if unknown or (args.command is not None and args.command not in ('validate', 'map', 'script', 'play', 'machine')):
        parser.error('unrecognized arguments: ' + ' '.join(str(x) for x in (args.command, args.pack, *unknown) if x is not None))
    if args.command is None:
        parser.print_help()
        return 0
    if args.command in ('play', 'machine'):
        if args.pack is not None:
            parser.error('Use load inside the session; PACK is not accepted')
        engine = Engine(args.pack_root)
        if args.command == 'play':
            run_repl(engine, sys.stdin, sys.stdout, prompt=sys.stdin.isatty())
        else:
            run_machine(engine, sys.stdin, sys.stdout)
        return 0
    if args.pack is None:
        parser.error('PACK is required')
    if args.command == 'script':
        try:
            engine = run_script(args.pack, args.pack_root)
        except (OSError, ValueError, AssertionError, NotImplementedError) as exc:
            print(str(exc), file=sys.stderr)
            return 2
        print(engine.query('log'))
        print(engine.query('status'))
        return 0
    try:
        pack = load_pack(args.pack)
    except ValueError as exc:
        print(str(exc), file=sys.stderr)
        return 2
    if args.command == 'map':
        print(render_board(pack.board))
    else:
        print(f'Valid content pack: {pack.mission["id"]} ({len(pack.board.hexes)} hexes)')
    return 0
