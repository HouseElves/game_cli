"""Verify the supplied fixture and executable scaffold baseline."""

from hashlib import sha256
from pathlib import Path

import pytest
import yaml

from ambushkit import __version__
from ambushkit.cli import main

ROOT = Path(__file__).resolve().parents[1]


def test_fixture_manifest() -> None:
    """Check original fixtures against their imported digests and inventory."""
    manifest = ROOT / "tests/fixtures.sha256"
    entries = dict(line.split(maxsplit=1)[::-1] for line in manifest.read_text().splitlines())
    actual = {path.relative_to(ROOT).as_posix() for path in (ROOT / "tests/fixtures").iterdir() if path.is_file()}
    assert set(entries) == actual
    assert len(entries) == 4
    for name, digest in entries.items():
        assert sha256((ROOT / name).read_bytes()).hexdigest() == digest


@pytest.mark.parametrize("name", ["enemies", "map", "mission", "paragraphs", "squad", "tables"])
def test_synthetic_yaml_parses(name: str) -> None:
    """Verify that each synthetic mission YAML is syntactically readable."""
    with (ROOT / "content/ridge_farm" / f"{name}.yaml").open(encoding="utf-8") as source:
        assert yaml.safe_load(source) is not None


def test_cli_help(capsys: pytest.CaptureFixture[str]) -> None:
    """Advertise the implemented interactive and machine command modes."""
    assert main([]) == 0
    output = capsys.readouterr().out
    assert "play, machine, validate, map or script" in output


def test_cli_version(capsys: pytest.CaptureFixture[str]) -> None:
    """Expose the package version."""
    with pytest.raises(SystemExit) as error:
        main(["--version"])
    assert error.value.code == 0
    assert capsys.readouterr().out.strip() == f"ambushkit {__version__}"


def test_cli_rejects_unknown_command(capsys: pytest.CaptureFixture[str]) -> None:
    """Reject unimplemented commands instead of claiming success."""
    with pytest.raises(SystemExit) as error:
        main(["move", "A", "1"])
    assert error.value.code == 2
    assert "unrecognized arguments" in capsys.readouterr().err
