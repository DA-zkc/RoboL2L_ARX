#!/usr/bin/env bash
# Install the ARX control environment without opening cameras or CAN devices.
set -euo pipefail
cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.."
case "${1:-}" in
    --station) shift; exec python3.12 scripts/setup-arx-station.py "$@" ;;
    -h|--help) echo '基础安装: bash scripts/setup-arx.sh  |  双臂实机向导: bash scripts/setup-arx.sh --station [--help]'; exit 0 ;;
    "") ;;
    *) echo "未知参数: $1" >&2; exit 2 ;;
esac
python3.12 -c 'import platform, sys; sys.exit(0 if (platform.system(), platform.machine()) == ("Linux", "x86_64") else "ARX SDK requires Linux x86_64")'
if [[ ! -x .venv/bin/python ]]; then
    python3.12 -m venv --without-pip .venv
fi
py=.venv/bin/python
"$py" -c 'import sys; sys.exit(0 if sys.version_info[:2] == (3, 12) else ".venv must use Python 3.12")'
if ! "$py" -m pip --version >/dev/null 2>&1; then
    if "$py" -c 'import ensurepip' 2>/dev/null; then
        "$py" -m ensurepip --upgrade
    else
        pip --python "$py" install pip
    fi
fi
"$py" -m pip install -e '.[arx]'
"$py" -m pip check

lock=config/arx-sdk-lock.json
readarray -t locked < <("$py" -c 'import json, sys; d=json.load(open(sys.argv[1])); print(d["repository"]); print(d["commit"]); print(d["install_directory"])' "$lock")
sdk=${ARX5_SDK_DIR:-${locked[2]}}
if [[ ! -e "$sdk" ]]; then
    git clone --no-checkout -- "${locked[0]}" "$sdk"
    git -C "$sdk" checkout --detach "${locked[1]}"
fi
if [[ "$(git -C "$sdk" rev-parse HEAD)" != "${locked[1]}" ]]; then
    echo "Set ARX5_SDK_DIR to a checkout of ${locked[1]}." >&2
    exit 1
fi
PYTHONPATH="$sdk" "$py" -c 'from bimanual import SingleArm; from bimanual.core.kinematics import Kinematics; import pyorbbecsdk, cv2; from robol2l_deploy import web'
bash scripts/start-studio.sh --help >/dev/null
echo '安装检查通过。运行 bash scripts/start-studio.sh 打开控制台。'
