#!/usr/bin/env bash
# Prepare only the optional native service. Never fetch checkpoints or change the host SDK.
set -euo pipefail
cd "$(dirname "$0")/.."
export PYTHONDONTWRITEBYTECODE=1 YOLO_OFFLINE=true
unset PYTHONPATH PYTHONHOME
git submodule update --init -- third_party/SMPLest-X
prefix="$PWD/.lifting-env"
python="${PHYSBOOTH_LIFTING_PYTHON:-$prefix/bin/python}"
if [[ -z "${PHYSBOOTH_LIFTING_PYTHON:-}" ]]; then
    if [[ ! -e "$prefix" ]]; then
        conda create --yes --prefix "$prefix" python=3.9 pip
    fi
    if [[ -d "$prefix/conda-meta" ]]; then
        "$python" -m pip install -r services/lifting/requirements.txt
    else
        echo "Using existing non-Conda .lifting-env without modifying it."
    fi
fi
"$python" -c 'import torch, torchvision, smplx, scipy, flask, cv2, timm, einops, ultralytics'
"$python" -m services.lifting.server --check-assets
echo "Native lifting is configured. The model loads on the first managed staging request."
