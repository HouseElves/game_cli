"""Versioned journal serialization and canonical loaded-content identity."""
from collections.abc import Mapping
from dataclasses import fields, is_dataclass
from hashlib import sha256
import json
import os
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import Any

HEADER = {'format': 'hex1-input-journal', 'version': 1, 'rules_revision': 'slice7-v1'}


def canonical_json(value: Any) -> str:
    """Serialize without accepting non-finite floats."""
    return json.dumps(value, sort_keys=True, separators=(',', ':'), ensure_ascii=True, allow_nan=False)


def _canonical(value: Any) -> Any:
    if is_dataclass(value):
        return [type(value).__name__, [[field.name, _canonical(getattr(value, field.name))] for field in fields(value)]]
    if isinstance(value, Mapping):
        # Preserve scalar key types; sort independently of YAML mapping insertion order.
        pairs = [[_canonical(key), _canonical(item)] for key, item in value.items()]
        return ['mapping', sorted(pairs, key=lambda pair: canonical_json(pair[0]))]
    if isinstance(value, tuple):
        return ['tuple', [_canonical(item) for item in value]]
    return [type(value).__name__, value]


def content_identity(pack: Any) -> str:
    """Hash the actual immutable content consumed by the engine."""
    return sha256(canonical_json(_canonical(pack)).encode('ascii')).hexdigest()


def write_journal(path: Path, records: list[dict]) -> None:
    """Write privately to a sibling temp file and replace atomically."""
    temporary = None
    try:
        with NamedTemporaryFile(mode='w', encoding='utf-8', newline='\n', dir=path.parent, delete=False) as stream:
            temporary = Path(stream.name)
            for item in (HEADER, *records):
                stream.write(canonical_json(item) + '\n')
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def _unique(pairs: list[tuple[str, Any]]) -> dict:
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError('Duplicate journal key')
        result[key] = value
    return result


def read_journal(path: Path) -> list[dict]:
    """Read journal records; structural/semantic verification occurs during replay."""
    with path.open(encoding='utf-8') as stream:
        lines = [json.loads(line, object_pairs_hook=_unique) for line in stream]
    if not lines or canonical_json(lines[0]) != canonical_json(HEADER):
        raise ValueError('Incompatible journal format or rules revision')
    records = lines[1:]
    for record in records:
        if (not isinstance(record, dict) or not {'command', 'group', 'draws'} <= record.keys()
                or not isinstance(record['command'], str)):
            raise ValueError('Invalid journal record')
    return records
