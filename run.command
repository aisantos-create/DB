#!/bin/zsh
set -e
cd "$(dirname "$0")"
if [[ ! -x .venv/bin/python ]]; then
  echo "Run the setup steps in README.md first."
  exit 1
fi
echo "Opening FORM at http://127.0.0.1:8000"
if /usr/bin/curl -fsS http://127.0.0.1:8000/api/health >/dev/null 2>&1; then
  open http://127.0.0.1:8000
  exit 0
fi
.venv/bin/python scripts/open_when_ready.py &
exec .venv/bin/python server.py
