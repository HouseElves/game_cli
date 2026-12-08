"""Test helpers; never substitute for the production script runner."""
from pathlib import Path
import shutil
import pytest
import yaml
from ambushkit.engine import Engine
from ambushkit.script import assert_expectation

ROOT = Path(__file__).resolve().parents[1]


def red(goal):
    """Mark only the explicit not-implemented sentinel as expected."""
    def decorate(test):
        return pytest.mark.goal(goal)(pytest.mark.xfail(strict=True, raises=NotImplementedError,
                                                         reason=f'{goal}: implementation pending')(test))
    return decorate


def fixture_yaml(name):
    return yaml.safe_load((ROOT / 'tests/fixtures' / name).read_text(encoding='utf-8'))


def play(pack_root, commands):
    """Drive isolated scenarios via real dispatch; verify rejection atomicity."""
    engine = Engine(pack_root)
    extend(engine, commands)
    return engine


def extend(engine, commands):
    for line in commands.strip().splitlines():
        line = line.strip()
        if not line:
            continue
        if line.startswith('expect '):
            assert_expectation(engine, line[7:])
        elif line.startswith('! '):
            before = engine.snapshot(), engine.input_log(), engine.events()
            assert engine.dispatch(line[2:]) is False, line
            assert (engine.snapshot(), engine.input_log(), engine.events()) == before, line
        else:
            assert engine.dispatch(line) is True, line


def variant(tmp_path, pack_root, filename, edit):
    """Copy synthetic content and change only a temporary pack."""
    target = tmp_path / 'ridge_farm'
    shutil.copytree(pack_root / 'ridge_farm', target)
    path = target / filename
    data = yaml.safe_load(path.read_text(encoding='utf-8'))
    edit(data)
    path.write_text(yaml.safe_dump(data), encoding='utf-8')
    return tmp_path
