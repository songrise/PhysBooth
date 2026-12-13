"""Optional host-side natural language staging. Imports no model at startup."""

from dataclasses import dataclass, field, replace
from io import BytesIO
import base64
import json
import math
import os
import re
from urllib.parse import urlsplit
from pathlib import Path
import tarfile
from typing import Protocol
from uuid import uuid4

from PIL import Image, ImageDraw
from .pose import SMPLXPose, vector
from .protocol import validate_timeout
from .profiling import StageTrace, active_stage, span


class ProposalProvider(Protocol):
    def generate(
        self,
        *,
        instruction: str,
        image: Image.Image,
        target_uv: tuple | None,
        reference: Image.Image | None,
    ) -> Image.Image: ...


class LiftingProvider(Protocol):
    def lift(self, *, images: list[Image.Image], cameras: dict) -> SMPLXPose: ...


@dataclass(frozen=True)
class StageResult:
    applied: bool
    views: int


@dataclass(frozen=True)
class Staging:
    proposal: ProposalProvider
    lifting: LiftingProvider
    views: int = 2

    def __post_init__(self):
        if type(self.views) is not int or not 1 <= self.views <= 3:
            raise ValueError("Use one to three staging views")
        if not callable(getattr(self.proposal, "generate", None)) or not callable(
            getattr(self.lifting, "lift", None)
        ):
            raise TypeError(
                "Staging requires a proposal generator and a lifting provider"
            )

    def _session(self):
        # Each environment releases its own lease, even if they share a configuration.
        if isinstance(self.lifting, SMPLestX) and self.lifting.endpoint is None:
            return replace(self, lifting=replace(self.lifting))
        return self

    def _close(self):
        if isinstance(self.lifting, SMPLestX) and self.lifting.endpoint is None:
            self.lifting.close()

    def _execute(self, env, instruction, target_uv, support="auto"):
        if not isinstance(instruction, str) or not instruction.strip():
            raise ValueError("Expected a nonempty staging instruction")
        if target_uv is not None:
            target_uv = vector(target_uv, 2)
            if any(x < 0 or x > 1 for x in target_uv):
                raise ValueError("Expected normalized target_uv")
        events = env._events
        env._seq += 1
        trace = StageTrace(env._seq, events.profiling)
        info = dict(
            seq=trace.seq,
            support=support,
            views=self.views,
            lifting=type(self.lifting).__name__,
            proposal=type(self.proposal).__name__,
            state_before=events.state,
        )
        if isinstance(self.proposal, OpenAIProposal):
            info.update(
                proposal_model=self.proposal.model,
                proposal_quality=self.proposal.quality,
            )
        if isinstance(self.lifting, SMPLestX):
            info["mode"] = "external" if self.lifting.endpoint else "managed"
        events.emit("staging.started", **info)
        events.stage = trace
        diagnostic = None
        failure = None
        try:
            with trace.collect():
                folder = Path(env._temp.name)
                if env._stage_diagnostics:
                    diagnostic = folder / "staging" / f"{trace.seq:06d}"
                    diagnostic.mkdir(parents=True)
                    (diagnostic / "request.json").write_text(
                        json.dumps(
                            dict(
                                instruction=instruction,
                                support=support,
                                target_uv=target_uv,
                                views=self.views,
                                proposal=type(self.proposal).__name__,
                                lifting=type(self.lifting).__name__,
                            )
                        )
                    )
                for name, provider in (
                    ("lifting", self.lifting),
                    ("proposal", self.proposal),
                ):
                    check = getattr(provider, "preflight", None)
                    if check is not None:
                        with trace.phase(name + ".preflight"):
                            check()
                return self._run(env, instruction, target_uv, diagnostic, trace, support)
        except BaseException as exc:
            events.error = True
            failure = dict(
                phase=trace.failed_phase or "staging",
                error=type(exc).__name__,
                code="STAGING_FAILED",
                fatal=trace.fatal,
                child_error=trace.fatal or "apply_seq" in trace.details,
            )
            if diagnostic is not None and diagnostic.is_dir():
                (diagnostic / "failure.json").write_text(json.dumps(failure))
            raise
        finally:
            events.stage = None
            info.update(trace.details)
            if trace.enabled:
                info["profile"] = trace.profile()
            events.emit(
                "staging.failed" if failure else "staging.completed",
                duration_ms=trace.ms,
                state_after=events.state,
                **info,
                **(failure or {}),
            )
            if trace.fatal:
                env.close()

    def _run(self, env, instruction, target_uv, diagnostic, trace, support):
        with trace.phase("staging.render_views"):
            views = env._call("staging_views", views=self.views, target_uv=target_uv)
        if diagnostic is not None:
            (diagnostic / "views.json").write_text(json.dumps(views))
        images = []
        cameras = {}
        for i, view in enumerate(views):
            with Image.open(Path(env._temp.name) / f"stage_{i}.png") as source:
                image = source.convert("RGB")
            if diagnostic is not None and env._stage_images:
                image.save(diagnostic / f"view_{i}.png")
            with trace.phase("proposal.generate"), trace.phase(f"proposal.view_{i}"):
                result = self.proposal.generate(
                    instruction=instruction,
                    image=image,
                    target_uv=view["marker"],
                    reference=images[0].copy() if images else None,
                )
                if not isinstance(result, Image.Image) or result.size != image.size:
                    raise ValueError(
                        "Proposal must preserve calibrated image dimensions"
                    )
                images.append(result.convert("RGB"))
            if diagnostic is not None and env._stage_images:
                images[-1].save(diagnostic / f"proposal_{i}.png")
            cameras[f"view_{i}"] = view["camera"]
        with trace.phase("lifting.request"):
            pose = self.lifting.lift(images=images, cameras=cameras)
            if not isinstance(pose, SMPLXPose):
                raise TypeError("Lifting must return SMPLXPose")
        payload = {"smplx": pose.to_dict()}
        if target_uv is not None:
            payload["target_uv"] = target_uv
        if diagnostic is not None:
            (diagnostic / "pose.json").write_text(json.dumps(pose.to_dict()))
        with trace.phase("staging.apply"):
            env.actor.set_pose(payload, support=support)
        return StageResult(True, len(images))


def _png(image):
    data = BytesIO()
    image.save(data, format="PNG")
    return data.getvalue()


@dataclass(frozen=True)
class OpenAIProposal:
    model: str = "gpt-image-2.5-sunburst"
    quality: str = "medium"

    def preflight(self):
        if not os.getenv("OPENAI_API_KEY"):
            raise RuntimeError("Set OPENAI_API_KEY to use OpenAIProposal")
        import openai

        if not hasattr(openai, "OpenAI"):
            raise RuntimeError("Install physbooth[staging]")

    def generate(self, *, instruction, image, target_uv, reference):
        from openai import OpenAI

        files = []
        if reference is None:
            prompt = "Edit the first photograph. "
        else:
            files.append(("reference.png", _png(reference), "image/png"))
            prompt = (
                "Edit IMAGE 2, the empty scene. IMAGE 1 is ONLY a pose and identity reference "
                "from the original camera. The camera has moved around the person. "
                "Preserve the perspective, background features and exact framing of IMAGE 2. "
                "Show the same adult from this NEW viewpoint, keeping their body fixed in "
                "the scene. Do not copy IMAGE 1's background or rotate the person to face "
                "the new camera. Directions describe the pose as seen from the original camera. "
            )
        files.append(("scene.png", _png(image), "image/png"))
        prompt += (
            "Add exactly one realistic adult, fully visible. "
            "Keep camera, framing and scene unchanged. Staging instruction: "
            + instruction
        )
        if target_uv is not None:
            guide = image.copy()
            x, y = (
                target_uv[0] * (image.width - 1),
                (1 - target_uv[1]) * (image.height - 1),
            )
            r = max(4, min(image.size) // 50)
            ImageDraw.Draw(guide).ellipse(
                (x - r, y - r, x + r, y + r), outline="magenta", width=max(2, r // 4)
            )
            files.append(("guide.png", _png(guide), "image/png"))
            prompt += " The magenta ring on the guide marks the support point. Remove the ring."
        # Fit the nearest supported canvas without changing the calibration tensor.
        w, h = image.size
        if max(w, h) > 3 * min(w, h):
            raise ValueError("OpenAI proposal aspect ratio exceeds 3:1")
        divisor = math.gcd(w, h)
        unit_w, unit_h = w // divisor * 16, h // divisor * 16
        factor = round(math.sqrt(1048576 / (unit_w * unit_h)))
        if factor and 655360 <= unit_w * unit_h * factor**2 <= 2097152:
            size = f"{unit_w * factor}x{unit_h * factor}"
        else:
            scale = math.sqrt(1048576 / (w * h))
            size = "x".join(str(round(n * scale / 16) * 16) for n in (w, h))
        with OpenAI(
            base_url="https://api.openai.com/v1", max_retries=0, timeout=180
        ) as client:
            response = client.images.edit(
                model=self.model,
                image=files,
                prompt=prompt,
                n=1,
                quality=self.quality,
                size=size,
                output_format="png",
            )
        trace = active_stage.get()
        if trace:
            trace.details.setdefault("proposal_request_ids", []).append(
                getattr(response, "_request_id", None)
            )
        if not response.data or not response.data[0].b64_json:
            raise ValueError("Image generation returned no encoded proposal")
        with Image.open(
            BytesIO(base64.b64decode(response.data[0].b64_json, validate=True))
        ) as result:
            if result.size != tuple(map(int, size.split("x"))):
                raise ValueError("Unexpected image generation dimensions")
            return result.convert("RGB").resize((w, h), Image.Resampling.LANCZOS)


@dataclass(frozen=True)
class SMPLestX:
    """Omit endpoint to manage a native worker. An explicit endpoint is caller-owned."""

    endpoint: str | None = None
    timeout: float = 180
    device: str = field(default="cuda:0", kw_only=True)
    startup_timeout: float = field(default=180, kw_only=True)
    _lease: object = field(default=None, init=False, repr=False, compare=False)

    def __post_init__(self):
        validate_timeout(self.timeout)
        validate_timeout(self.startup_timeout)
        if self.endpoint is None:
            from ._lifting import Lease

            if not re.fullmatch(r"cuda:[0-9]+", self.device):
                raise ValueError(
                    "Managed SMPLest-X requires a CUDA device such as cuda:0"
                )
            object.__setattr__(self, "_lease", Lease(self.device, self.startup_timeout))
        else:
            url = urlsplit(self.endpoint)
            if (
                url.scheme not in ("http", "https")
                or not url.hostname
                or url.query
                or url.fragment
                or url.username is not None
            ):
                raise ValueError(
                    "Expected an HTTP(S) service base URL without credentials"
                )
            if self.device != "cuda:0":
                raise ValueError("An external service selects its own GPU")

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.close()

    def close(self):
        if self._lease is not None:
            self._lease.close()

    def _url(self):
        return self.endpoint.rstrip("/") if self.endpoint else self._lease.url()

    def _session(self):
        import requests

        client = requests.Session()
        if self.endpoint is None or urlsplit(self.endpoint).hostname in (
            "127.0.0.1",
            "localhost",
            "::1",
        ):
            client.trust_env = False
        return client

    def preflight(self):
        import scipy.spatial.transform  # noqa: F401 - validate before any paid proposal

        _hand_file()
        with self._session() as client:
            response = client.get(
                self._url() + "/health", timeout=5, allow_redirects=False
            )
        response.raise_for_status()
        if not response.json().get("models_loaded"):
            raise RuntimeError("SMPLest-X model is not loaded")

    def lift(self, *, images, cameras):
        if len(images) != len(cameras) or not images:
            raise ValueError("One calibrated camera per proposal is required")
        for image, cam in zip(images, cameras.values()):
            intr = cam["intrinsics"]
            if image.size != (intr["image_width"], intr["image_height"]):
                raise ValueError("Camera dimensions do not match proposal")
        with span("lifting.encode"):
            files = {
                name: (name + ".png", _png(image), "image/png")
                for name, image in zip(cameras, images)
            }
            files["calibration"] = (
                "camera_config.json",
                json.dumps({"cameras": cameras}),
                "application/json",
            )
        token = uuid4().hex
        trace = active_stage.get()
        if trace:
            trace.details["request_id"] = token
        with (
            self._session() as client,
            client.post(
                self._url() + "/process_batch",
                files=files,
                data=dict(
                    scene_name="physbooth",
                    exp_name=token,
                    step_id="step_0",
                    fix="true",
                    profile="1" if trace and trace.enabled else "0",
                ),
                timeout=self.timeout,
                allow_redirects=False,
                stream=True,
            ) as response,
        ):
            if trace:
                trace.details["http_status"] = response.status_code
                if "X-Metadata" in response.headers:
                    try:
                        trace.read_service(
                            json.loads(response.headers["X-Metadata"]), token
                        )
                    except ValueError:
                        pass  # HTTP failures may not carry usable timing metadata.
            if response.status_code == 400 and response.headers.get(
                "Content-Type", ""
            ).startswith("application/json"):
                raise ValueError(
                    f"SMPLest-X rejected proposals: {response.json().get('error')}"
                )
            response.raise_for_status()
            info = json.loads(response.headers["X-Metadata"])
            world = info["world_transform"]
            if (
                info["exp_name"] != token
                or not world["complete"]
                or world["num_frames"] != len(images)
                or info["lifting"]["total_persons_detected"] != len(images)
            ):
                raise ValueError("Incomplete or unmatched SMPLest-X result")
            if len(images) > 1 and (
                not world["fix_applied"] or set(world["scales"]) != set(cameras)
            ):
                raise ValueError("Missing multiview depth calibration")
            first = next(iter(cameras))
            with span("lifting.decode"):
                params, meta = _read_parameters(response.raw, first)
                scale = world["scales"].get(first, 1.0)
                return _world_pose(params, meta, cameras[first], scale)


def _read_parameters(stream, name):
    # Never extract the archive or deserialize server-provided pickle data.
    wanted = [f"{sub}/{name}_0.json" for sub in ("smplx", "meta")]
    found = {}
    with tarfile.open(fileobj=stream, mode="r|*") as archive:
        for member in archive:
            if member.name not in wanted:
                continue
            if not member.isfile() or member.size > 262144 or member.name in found:
                raise ValueError("Invalid lifting archive member")
            found[member.name] = json.load(archive.extractfile(member))
    if len(found) != 2:
        raise ValueError("Missing SMPLest-X parameters")
    return [found[key] for key in wanted]


def _hand_file():
    directory = os.getenv("PHYSBOOTH_SMPLX_DATA")
    if not directory:
        raise ValueError("Set PHYSBOOTH_SMPLX_DATA to trusted SMPL-X add-on data")
    path = Path(directory) / "smplx_handposes.npz"
    if not path.is_file():
        raise FileNotFoundError(
            "Set PHYSBOOTH_SMPLX_DATA to trusted SMPL-X add-on data"
        )
    return path


def _world_pose(p, meta, camera, scale):
    import numpy as np
    from scipy.spatial.transform import Rotation

    intr, extr = camera["intrinsics"], camera["extrinsics"]
    x, y, z = p["transl"][0]
    focal = meta["focal"][0]
    if min(z, focal, scale) <= 0:
        raise ValueError("Invalid subject depth")
    u, v = np.array(meta["princpt"]) + focal * np.array([x, y]) / z
    depth = z * intr["fx_px"] * scale / focal
    local = [
        (u - intr["cx_px"]) * depth / intr["fx_px"],
        (intr["cy_px"] - v) * depth / intr["fy_px"],
        -depth,
    ]
    cam = Rotation.from_euler("xyz", extr["rotation_euler_deg"], degrees=True)
    pelvis = cam.apply(local) + extr["location"]
    orientation = (
        cam
        * Rotation.from_euler("x", 180, degrees=True)
        * Rotation.from_rotvec(p["global_orient"][0])
    )
    upright = Rotation.from_euler("x", 90, degrees=True)
    # Only the locally installed, trusted add-on stores its relaxed hands as an object array.
    with np.load(_hand_file(), allow_pickle=True) as hands:
        left, right = hands["hand_poses"].item()["relaxed"]
    return SMPLXPose(
        body_pose=p["body_pose"],
        global_orient=(orientation * upright.inv()).as_rotvec(),
        translation=pelvis,
        left_hand_pose=np.reshape(left, (15, 3)) + p["left_hand_pose"],
        right_hand_pose=np.reshape(right, (15, 3)) + p["right_hand_pose"],
        jaw_pose=p["jaw_pose"][0],
        left_eye_pose=p["leye_pose"][0],
        right_eye_pose=p["reye_pose"][0],
        betas=p["betas"][0],
        expression=p["expression"][0],
    )
