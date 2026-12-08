"""Register goals and report expected failures by goal."""
from collections import Counter
from pathlib import Path
from copy import deepcopy
import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]


def pytest_configure(config):
    config.addinivalue_line('markers', 'goal(id): SPEC goal identifier')
    config._goal_ids = {}


def pytest_collection_modifyitems(config, items):
    for item in items:
        marker = item.get_closest_marker('goal')
        if marker:
            config._goal_ids[item.nodeid] = marker.args[0]


def pytest_terminal_summary(terminalreporter, config):
    counts = Counter(config._goal_ids.get(report.nodeid, 'unassigned')
                     for report in terminalreporter.stats.get('xfailed', []))
    if counts:
        terminalreporter.write_line('Expected failures by goal: ' + ', '.join(
            f'{key}={counts[key]}' for key in sorted(counts, key=lambda x: int(x[1:]) if x.startswith('G') else 99)))


@pytest.fixture(scope="session")
def pack_root():
    return ROOT / 'content'


@pytest.fixture(scope="session")
def _raw_pack(pack_root):
    return {path.stem: yaml.safe_load(path.read_text(encoding='utf-8'))
            for path in (pack_root / 'ridge_farm').glob('*.yaml')}


@pytest.fixture
def raw_pack(_raw_pack):
    return deepcopy(_raw_pack)


@pytest.fixture(scope="session")
def pack(pack_root):
    from ambushkit.content import load_pack
    return load_pack(pack_root / 'ridge_farm')
