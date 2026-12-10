#!/bin/bash
set -e
cd "$(dirname "$0")"
if [ ! -f .venv/bin/python ]; then python3 -m venv .venv; fi
.venv/bin/python launch_studio.py --cad "$@"
