#!/usr/bin/env bash
# Select the station backend before starting an experiment. Motion is opt-in.
set -euo pipefail
project="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
backend="${1:-}"
case "$backend" in
    arx_x5_2023_dual)
        station="${ROBOL2L_ARX_STATION:-$project/.robol2l/workcell/active.json}"
        export PYTHONPATH="${ARX5_SDK_DIR:-$project/../ARX5_beta}${PYTHONPATH:+:$PYTHONPATH}"
        ;;
    *) echo 'Usage: scripts/start-hardware.sh {arx_x5_2023_dual} [server options]'; exit 0 ;;
esac
shift
cd "$project"
export LD_LIBRARY_PATH="$project/vendor/realsense/lib:$project/vendor/orbbec/lib${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
exec "$project/.venv/bin/python" -m experiment_player.server \
    --hardware-station "$station" --robot-backend "$backend" \
    --data-dir "$project/.robol2l/workbench-$backend" --port 8767 "$@"
