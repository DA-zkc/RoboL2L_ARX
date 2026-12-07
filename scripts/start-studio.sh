#!/usr/bin/env bash
set -euo pipefail
project="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$project"
export ROBOL2L_ARX_ONLY=1
export ROBOL2L_ARX_STUDIO=1 ROBOL2L_MANUAL_CONSOLE=1
if [[ -x "$project/.franka-player/tools/node/node_modules/.bin/node" ]]; then
    export PATH="$project/.franka-player/tools/node/node_modules/.bin:$PATH"
fi
export LD_LIBRARY_PATH="$project/vendor/realsense/lib:$project/vendor/orbbec/lib${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
exec "$project/.venv/bin/python" -m robol2l_deploy.launcher "$@"
