#!/usr/bin/env bash
# Run against fixtures only. Never start a device or the workstation services.
set -euo pipefail
cd "$(dirname "$0")/.."
if [[ -z "${ARX_PYTHON:-}" && -x "$PWD/.venv-dev/bin/python" ]]; then
    export ARX_PYTHON="$PWD/.venv-dev/bin/python"
fi
export ARX_PYTHON="${ARX_PYTHON:-$PWD/.venv/bin/python}"
if [[ ! -x "$ARX_PYTHON" ]]; then echo "Install the software environment in docs/maintenance.md or set ARX_PYTHON." >&2; exit 2; fi
export PYTHONPATH=".:tests:${ARX5_SDK_DIR:-$PWD/../ARX5_beta}:${PYTHONPATH:-}" PYTHONDONTWRITEBYTECODE=1
"$ARX_PYTHON" -m unittest test_release_contract test_physical_session test_workcell test_arx_calibration test_arx_payload test_arx_station_setup test_emergency_stop test_studio_meta test_arx_startup_reads test_studio_manual_control
"$ARX_PYTHON" -m unittest discover -s studio/tests -p 'test_*.py'
node --test studio/tests/*.test.mjs
if ! node -e 'require("playwright-core")' >/dev/null 2>&1; then echo "Install Playwright and Chromium as described in docs/maintenance.md, then set NODE_PATH." >&2; exit 2; fi
node studio/tests/production-browser.cjs
