#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
sha256sum --check tests/fixtures.sha256
"${PYTHON:-python}" -m pytest "$@"
