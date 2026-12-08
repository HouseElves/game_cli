# Hex 1 — tactical game engine

A local, data-driven programmed-solitaire game engine in development. 

## Setup

```bash
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -e '.[test]'
./scripts/checkin.sh
ambushkit --help
ambushkit --version
ambushkit validate content/ridge_farm
ambushkit map content/ridge_farm
```

