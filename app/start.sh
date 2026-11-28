#!/usr/bin/env bash
set -euo pipefail
cd -- "$(dirname -- "${BASH_SOURCE[0]}")"
if [[ ! -x .venv/bin/python ]]; then
  python3 -m venv .venv
fi
if ! .venv/bin/python -c 'import fastapi,uvicorn,pydantic' >/dev/null 2>&1; then
  .venv/bin/python -m pip install -r requirements.lock.txt
fi
if [[ "${1:-}" == "background" ]]; then
  exec .venv/bin/python manage_service.py start
fi
exec .venv/bin/python run.py
