#!/bin/sh
# Starts Spark Auto. The first run makes a private .venv folder and adds the one optional package, pypdf, so PDF manuals can be read.
# If that can't be done (no internet, say), it starts anyway. Everything but PDF reading works without it.
cd "$(dirname "$0")" || exit 1
if ! command -v python3 >/dev/null 2>&1; then
  echo "Python 3 is needed: https://www.python.org/downloads/"
  exit 1
fi
if [ ! -x .venv/bin/python ]; then
  echo "First start: setting up..."
  python3 -m venv .venv >/dev/null 2>&1 || echo "Couldn't make a .venv folder. Using your normal Python."
fi
PY=python3
if [ -x .venv/bin/python ]; then
  PY=.venv/bin/python
  $PY -c "import pypdf" 2>/dev/null || $PY -m pip install -q --disable-pip-version-check -r requirements.txt >/dev/null 2>&1 || echo "Couldn't add pypdf. PDF manuals won't be read this time; text files will."
fi
exec $PY server.py "$@"
