#!/usr/bin/env bash
# Install the ARX control environment without opening cameras or CAN devices.
set -euo pipefail
cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.."
case "${1:-}" in
    --station) shift; exec python3.12 -m scripts.setup-arx-station "$@" ;;
    -h|--help) echo '基础安装: bash scripts/setup-arx.sh  |  Station: bash scripts/setup-arx.sh --station [--software-only | --api-only] [--help]'; exit 0 ;;
    "") ;;
    *) echo "未知参数: $1" >&2; exit 2 ;;
esac
if [[ -n "${ARX5_SDK_DIR:-}" && "$ARX5_SDK_DIR" != /* ]]; then
    echo 'ARX5_SDK_DIR must be absolute' >&2
    exit 2
fi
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

lock=config/dependencies/arx-sdk-lock.json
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
git -C "$sdk" diff --quiet HEAD -- || { echo "Modified ARX SDK checkout" >&2; exit 1; }
model_args=(--sdk-root "$sdk")
if [[ -n "${ARX_MODEL_ROOT:-}" ]]; then model_args+=(--model-root "$ARX_MODEL_ROOT"); fi
PYTHONPATH=. "$py" -B tools/prepare_arx_models.py "${model_args[@]}"
PYTHONPATH="$sdk" "$py" -c 'from bimanual import SingleArm; from bimanual.core.kinematics import Kinematics; import pyorbbecsdk, cv2; from robol2l_deploy import web'
bash scripts/start-studio.sh --help >/dev/null
echo '安装检查通过。运行 bash scripts/start-studio.sh 打开控制台。'
