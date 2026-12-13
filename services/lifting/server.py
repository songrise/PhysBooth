"""One model per worker. Only calibrated image batches and JSON pose data cross HTTP."""

import argparse
from io import BytesIO
import json
import logging
import os
from pathlib import Path
import re
import sys
import tarfile
import threading

from flask import Flask, jsonify, request, send_file
import numpy as np
from PIL import Image, UnidentifiedImageError
from werkzeug.serving import make_server

from .model import SmplestXEngine, require_assets
from .multiview import depth_scales
from .profiling import BatchProfile


def _calibration():
    data = request.files.get("calibration")
    if not data or len(request.files) > 4:
        raise ValueError("Expected camera calibration and one to three images")
    cameras = json.loads(data.read(65536))["cameras"]
    if not isinstance(cameras, dict) or not 1 <= len(cameras) <= 3:
        raise ValueError("Expected one to three cameras")
    if set(request.files) != set(cameras) | {"calibration"}:
        raise ValueError("Image names must match camera IDs")
    for name, camera in cameras.items():
        if (
            not re.fullmatch(r"[A-Za-z0-9_-][A-Za-z0-9_.-]{0,70}", name)
            or name == "calibration"
        ):
            raise ValueError("Invalid camera ID")
        intr, extr = camera["intrinsics"], camera["extrinsics"]
        optics = [intr[key] for key in ("fx_px", "fy_px", "cx_px", "cy_px")]
        if not np.isfinite(optics).all() or min(optics[:2]) <= 0:
            raise ValueError("Invalid camera intrinsics")
        for key in ("location", "rotation_euler_deg"):
            if np.shape(extr[key]) != (3,) or not np.isfinite(extr[key]).all():
                raise ValueError("Invalid camera extrinsics")
    return cameras


def _archive(predictions):
    stream = BytesIO()
    with tarfile.open(fileobj=stream, mode="w:gz") as archive:
        for name, pair in predictions.items():
            for directory, values in zip(("smplx", "meta"), pair):
                data = json.dumps(values, allow_nan=False).encode()
                entry = tarfile.TarInfo(f"{directory}/{name}_0.json")
                entry.size = len(data)
                archive.addfile(entry, BytesIO(data))
    stream.seek(0)
    return stream


def create_app(engine):
    app = Flask(__name__)
    app.config.update(MAX_CONTENT_LENGTH=64 * 1024 * 1024, MAX_FORM_PARTS=10)
    lock = threading.Lock()

    @app.get("/health")
    def health():
        return jsonify(backend="smplest-x", models_loaded=True)

    @app.post("/process_batch")
    def process():
        profile = BatchProfile(request.form.get("profile") == "1")
        metadata = {}
        try:
            token = request.form["exp_name"]
            if not re.fullmatch(r"[a-zA-Z0-9_-]{1,128}", token):
                raise ValueError("Invalid request ID")
            metadata["exp_name"] = token
            cameras = _calibration()
            with profile.measure("queue"):
                lock.acquire()
            try:
                with profile.memory(getattr(engine, "device", None)):
                    predictions = _predict(engine, cameras, profile)
            finally:
                lock.release()
            with profile.measure("multiview"):
                scales = depth_scales(cameras, predictions, profile=profile)
            response = send_file(
                _archive(predictions),
                mimetype="application/gzip",
                download_name="poses.tar.gz",
            )
            metadata.update(
                lifting=dict(total_persons_detected=len(predictions)),
                world_transform=dict(
                    complete=True,
                    num_frames=len(predictions),
                    fix_applied=bool(scales),
                    scales=scales,
                ),
            )
        except (
            KeyError,
            TypeError,
            ValueError,
            UnidentifiedImageError,
            Image.DecompressionBombError,
        ) as err:
            response = jsonify(error=str(err))
            response.status_code = 400
        except Exception:
            app.logger.exception("Lifting failed for %s", metadata.get("exp_name"))
            response = jsonify(error="Lifting failed")
            response.status_code = 500
        if profile.enabled:
            metadata["profile"] = profile.export()
        if profile.failed:
            metadata["failed_phase"] = profile.failed
        response.headers["X-Metadata"] = json.dumps(metadata)
        app.logger.info(
            "lifting %s HTTP %s phase=%s",
            metadata.get("exp_name"),
            response.status_code,
            profile.failed,
        )
        return response

    return app


def _predict(engine, cameras, profile):
    predictions = {}
    for name, cam in cameras.items():
        intr = cam["intrinsics"]
        with Image.open(request.files[name].stream, formats=("PNG", "JPEG")) as im:
            if (
                im.size != (intr["image_width"], intr["image_height"])
                or im.width * im.height > 24_000_000
            ):
                raise ValueError("Invalid calibrated image dimensions")
            rgb = np.asarray(im.convert("RGB"))
        predictions[name] = engine.predict(rgb, profile=profile)
    return predictions


def _watch_parent():
    # Managed workers inherit only the read end. Even an abrupt host exit sends EOF.
    sys.stdin.buffer.read(1)
    os._exit(0)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=6007)
    parser.add_argument("--check-assets", action="store_true")
    parser.add_argument("--ready-file", type=Path, help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.ready_file:
        threading.Thread(target=_watch_parent, daemon=True).start()
    require_assets()
    if args.check_assets:
        print("Found upstream SMPLest-X and local model files.")
        return
    logging.basicConfig(level=logging.INFO)
    with make_server(
        args.host, args.port, create_app(SmplestXEngine()), threaded=True
    ) as server:
        if args.ready_file:
            temporary = args.ready_file.with_suffix(".tmp")
            temporary.write_text(str(server.server_port))
            temporary.replace(args.ready_file)
        logging.info("SMPLest-X listening on %s:%s", args.host, server.server_port)
        server.serve_forever()


if __name__ == "__main__":
    main()
