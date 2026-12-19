#!/usr/bin/env bash
# Prepare only the optional native service. Never fetch checkpoints or change the host SDK.
set -euo pipefail
cd "$(dirname "$0")/.."
export PYTHONDONTWRITEBYTECODE=1 YOLO_OFFLINE=true
unset PYTHONPATH PYTHONHOME
source_dir=third_party/SMPLest-X
revision=fdebd887a317f9004b435c57812d1a8936295360
if [[ -e .git && -f .gitmodules ]]; then
    git submodule update --init -- "$source_dir"
elif [[ ! -e "$source_dir" ]]; then
    # An extracted release kit has no parent Git repository or submodule index.
    git clone --no-checkout https://github.com/MotrixLab/SMPLest-X.git "$source_dir"
    git -C "$source_dir" checkout --detach "$revision"
fi
if [[ ! -e "$source_dir/.git" || "$(git -C "$source_dir" rev-parse HEAD)" != "$revision" ]]; then
    echo "Expected SMPLest-X $revision at $source_dir. Check the existing installation." >&2
    exit 1
fi
if [[ "${1:-}" == --source-only ]]; then
    exit 0
fi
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
