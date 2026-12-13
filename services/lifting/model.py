"""Single-person SMPLest-X inference for calibrated PhysBooth proposals."""

import logging
import os
from pathlib import Path
import sys
import numpy as np

ROOT = Path(__file__).resolve().parents[2]
UPSTREAM = ROOT / "third_party" / "SMPLest-X"
WEIGHTS = (
    Path(os.environ.get("PHYSBOOTH_LIFTING_WEIGHTS", ROOT / "assets/weights"))
    .expanduser()
    .resolve()
)
DEFAULT_CHECKPOINT = WEIGHTS / "smplest_x_h/smplest_x_h.pth.tar"
DEFAULT_CONFIG = DEFAULT_CHECKPOINT.parent / "config_base.py"
DEFAULT_DETECTOR = WEIGHTS / "yolov8x.pt"
DEFAULT_HUMAN_MODELS = WEIGHTS
LOG = logging.getLogger(__name__)


def asset_paths(
    checkpoint=DEFAULT_CHECKPOINT,
    config=DEFAULT_CONFIG,
    detector=DEFAULT_DETECTOR,
    human_model_path=DEFAULT_HUMAN_MODELS,
):
    """Preflight only local assets. Inference must never download implicitly."""
    human = Path(human_model_path).expanduser().resolve()
    paths = dict(
        upstream=UPSTREAM / "models/SMPLest_X.py",
        checkpoint=Path(checkpoint).expanduser().resolve(),
        config=Path(config).expanduser().resolve(),
        detector=Path(detector).expanduser().resolve(),
    )
    for filename in (
        "SMPLX_NEUTRAL.npz",
        "SMPLX_MALE.npz",
        "SMPLX_FEMALE.npz",
        "SMPLX_to_J14.pkl",
        "MANO_SMPLX_vertex_ids.pkl",
        "SMPL-X__FLAME_vertex_ids.npy",
    ):
        paths["smplx/" + filename] = human / "smplx" / filename
    return paths


def require_assets(**kwargs):
    missing = [
        str(path) for path in asset_paths(**kwargs).values() if not path.is_file()
    ]
    if missing:
        raise FileNotFoundError(
            "Missing local SMPLest-X assets (no automatic download):\n"
            + "\n".join(missing)
        )


def _array(value):
    if hasattr(value, "detach"):
        value = value.detach().cpu().numpy()
    return np.asarray(value)


def parameters_from_output(output):
    """Convert a single upstream prediction to axis-angle pose and camera parameters."""
    shapes = {
        "global_orient": ("smplx_root_pose", (1, 3)),
        "body_pose": ("smplx_body_pose", (21, 3)),
        "left_hand_pose": ("smplx_lhand_pose", (15, 3)),
        "right_hand_pose": ("smplx_rhand_pose", (15, 3)),
        "jaw_pose": ("smplx_jaw_pose", (1, 3)),
        "betas": ("smplx_shape", (1, 10)),
        "expression": ("smplx_expr", (1, 10)),
        "transl": ("cam_trans", (1, 3)),
    }
    result = {}
    for field, (key, shape) in shapes.items():
        try:
            result[field] = _array(output[key]).reshape(shape).copy()
        except (KeyError, ValueError) as exc:
            raise ValueError(
                f"SMPLest-X output {key!r} must describe one person with shape {shape}"
            ) from exc
        if not np.isfinite(result[field]).all():
            raise ValueError(f"SMPLest-X output {key!r} contains nonfinite values")
    # These are the current SMPLer-X exporter defaults, including their dtype.
    result["leye_pose"] = np.zeros((1, 3))
    result["reye_pose"] = np.zeros((1, 3))
    return result


def virtual_camera(model_config, bbox):
    """Crop-local virtual intrinsics expressed in original image pixels."""
    focal = [
        model_config.focal[0] / model_config.input_body_shape[1] * bbox[2],
        model_config.focal[1] / model_config.input_body_shape[0] * bbox[3],
    ]
    center = [
        model_config.princpt[0] / model_config.input_body_shape[1] * bbox[2] + bbox[0],
        model_config.princpt[1] / model_config.input_body_shape[0] * bbox[3] + bbox[1],
    ]
    return [float(x) for x in focal], [float(x) for x in center]


class SmplestXEngine:
    """Load the official model once. The service serializes access to this engine."""

    def __init__(
        self,
        checkpoint=DEFAULT_CHECKPOINT,
        config=DEFAULT_CONFIG,
        detector=DEFAULT_DETECTOR,
        human_model_path=DEFAULT_HUMAN_MODELS,
        device="cuda:0",
    ):
        require_assets(
            checkpoint=checkpoint,
            config=config,
            detector=detector,
            human_model_path=human_model_path,
        )
        # Disable Ultralytics' import-time connectivity probe and analytics.
        os.environ["YOLO_OFFLINE"] = "true"
        sys.path.insert(0, str(UPSTREAM))
        import torch
        from main.config import Config
        from human_models.human_models import SMPLX
        from models.SMPLest_X import get_model
        from ultralytics import YOLO
        from utils.data_utils import process_bbox, generate_patch_image

        if device not in ("cuda", "cuda:0"):
            raise ValueError(
                "Upstream SMPLest-X currently requires cuda:0; use CUDA_VISIBLE_DEVICES to select a GPU"
            )
        if not torch.cuda.is_available():
            raise RuntimeError("SMPLest-X requires a CUDA device")
        self.device = device
        self.cfg = Config.load_config(str(Path(config).resolve()))
        self.cfg.model.human_model_path = str(Path(human_model_path).resolve())
        self.cfg.model.pretrained_model_path = str(Path(checkpoint).resolve())
        SMPLX(self.cfg.model.human_model_path)  # Initialize upstream singleton
        model = get_model(self.cfg, "test")
        # Official trusted checkpoint, matching upstream's loading/renaming rules.
        import inspect

        load_kwargs = {"map_location": "cpu"}
        if "weights_only" in inspect.signature(torch.load).parameters:
            load_kwargs["weights_only"] = False
        state = torch.load(self.cfg.model.pretrained_model_path, **load_kwargs)[
            "network"
        ]
        state = {
            key.removeprefix("module.")
            .replace("backbone", "encoder")
            .replace("body_rotation_net", "body_regressor")
            .replace("hand_rotation_net", "hand_regressor"): value
            for key, value in state.items()
        }
        incompatible = model.load_state_dict(state, strict=False)
        self.load_report = {
            "missing_keys": list(incompatible.missing_keys),
            "unexpected_keys": list(incompatible.unexpected_keys),
        }
        bad = [
            key
            for key in incompatible.missing_keys + incompatible.unexpected_keys
            if key.startswith(("encoder.", "decoder."))
        ]
        if bad:
            raise RuntimeError(
                "Checkpoint does not match learned model weights: " + repr(bad)
            )
        LOG.info("Loaded SMPLest-X weights")
        del state
        self.model = model.to(device).eval()
        self.detector = YOLO(str(Path(detector).resolve()))
        self._process_bbox = process_bbox
        self._generate_patch_image = generate_patch_image

    def detect(self, rgb):
        # Ultralytics ndarray inputs are BGR, while the model uses RGB.
        return (
            self.detector.predict(
                np.ascontiguousarray(rgb[:, :, ::-1]),
                device=self.device,
                classes=0,
                conf=self.cfg.inference.detection.conf,
                save=False,
                verbose=False,
            )[0]
            .boxes.xyxy.detach()
            .cpu()
            .numpy()
        )

    def infer(self, rgb, bbox_xywh):
        import torch

        bbox = self._process_bbox(
            bbox=bbox_xywh,
            img_width=rgb.shape[1],
            img_height=rgb.shape[0],
            input_img_shape=self.cfg.model.input_img_shape,
            ratio=getattr(self.cfg.data, "bbox_ratio", 1.25),
        )
        if bbox is None:
            raise ValueError("Person bounding box could not be cropped")
        patch, _, _ = self._generate_patch_image(
            cvimg=rgb.astype(np.float32),
            bbox=bbox,
            scale=1.0,
            rot=0.0,
            do_flip=False,
            out_shape=self.cfg.model.input_img_shape,
        )
        tensor = (
            torch.from_numpy(np.ascontiguousarray(patch.transpose(2, 0, 1))).float()
            / 255
        )
        with torch.no_grad():
            output = self.model({"img": tensor.to(self.device)[None]}, {}, {}, "test")
        return output, np.asarray(bbox)

    def predict(self, rgb, *, profile):
        with profile.measure("detection"):
            boxes = np.asarray(self.detect(rgb), dtype=float).reshape(-1, 4)
            bbox = self._select(boxes)
        with profile.measure("inference"):
            prediction, crop = self.infer(rgb, bbox)
            params = parameters_from_output(prediction)
        focal, center = virtual_camera(self.cfg.model, crop)
        return {k: v.tolist() for k, v in params.items()}, dict(
            focal=focal, princpt=center
        )

    @staticmethod
    def _select(boxes):
        if not len(boxes):
            raise ValueError("No person detected")
        x, y, x2, y2 = max(boxes, key=lambda b: abs((b[2] - b[0]) * (b[3] - b[1])))
        if x2 - x < 50 or y2 - y < 150:
            raise ValueError("Detected person is too small for recovery")
        return np.array([x, y, x2 - x, y2 - y])
