#!/usr/bin/env bash
# Run against fixtures only. Never start a device or the workstation services.
set -euo pipefail
cd "$(dirname "$0")/.."
export ARX_PYTHON="${ARX_PYTHON:-$PWD/.venv-dev/bin/python}"
if [[ ! -x "$ARX_PYTHON" ]]; then echo "Install the software environment in README.md or set ARX_PYTHON." >&2; exit 2; fi
export PYTHONPATH=".:tests" PYTHONDONTWRITEBYTECODE=1
"$ARX_PYTHON" -m unittest test_studio_meta test_arx_startup_reads test_studio_manual_control
"$ARX_PYTHON" -m unittest discover -s studio_preview/tests -p 'test_*.py'
node --test studio_preview/tests/*.test.mjs
if ! node -e 'require("playwright-core")' >/dev/null 2>&1; then echo "Install Playwright and Chromium as described in README.md, then set NODE_PATH." >&2; exit 2; fi
node studio_preview/tests/production-browser.cjs
