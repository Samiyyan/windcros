#!/usr/bin/env bash
# Run Windcros from source (Linux/macOS).
set -euo pipefail
cd "$(dirname "$0")"
python3 -m pip install -r requirements.txt
python3 src/main.py "$@"
