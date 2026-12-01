#!/bin/bash
cd "$(dirname "$0")"
if ! command -v python3 >/dev/null 2>&1; then
  echo "Python 3 is not installed. Get it from https://www.python.org/downloads/"
  read -p "Press Enter to close..."
  exit 1
fi
python3 -m pip install -r requirements.txt --quiet --disable-pip-version-check 2>/dev/null \
  || python3 -m pip install -r requirements.txt --quiet --disable-pip-version-check --break-system-packages
python3 steam_market_helper.py || { echo; read -p "Something went wrong. Press Enter to close..."; }
