"""Opt-in paid validation. Keep the language planner outside PhysBooth."""

import argparse
import json
from pathlib import Path
from time import monotonic

from PIL import Image, ImageDraw, ImageFont

from physbooth import PhysBooth, Recorder, Rokoko, SMPLXPose, replay
from physbooth.archive import read_recording
from physbooth.staging import OpenAIProposal, SMPLestX, Staging

LANGUAGE_MODEL = "gpt-6.2-sol"
IMAGE_MODEL = "gpt-image-2.5-flare"
EFFORT = "medium"
DEFAULT_INTENT = (
    "A playful studio portrait of a dancer who just spotted a friend across the room."
)
DIRECTION = (
    "Write one concise English posing direction for a single fully clothed adult woman "
    "standing in a plain studio. Translate the user's mood into a distinctive, natural "
    "full-body pose. Keep both feet planted near the floor mark, both hands visible, "
    "one hand raised clear of her face. Face the camera with a slight body turn. "
    "No props, no camera directions. Return the pose alone in under 55 words."
)


def plan(intent, direction=DIRECTION):
    from openai import OpenAI

    start = monotonic()
    with OpenAI(
        base_url="https://api.openai.com/v1", max_retries=0, timeout=150
    ) as client:
        response = client.responses.create(
            model=LANGUAGE_MODEL,
            reasoning={"effort": EFFORT},
            instructions=direction,
            input=intent,
            store=False,
        )
    if response.status != "completed" or not response.output_text.strip():
        raise RuntimeError("Language model returned no complete instruction")
    return dict(
        intent=intent,
        instruction=response.output_text.strip(),
        model=LANGUAGE_MODEL,
        returned_model=response.model,
        reasoning_effort=EFFORT,
        request_id=getattr(response, "_request_id", None),
        duration_ms=(monotonic() - start) * 1000,
        usage=response.usage.model_dump() if response.usage else None,
    )


def save(path, data):
    path.write_text(json.dumps(data, indent=2, allow_nan=False) + "\n")


def check_recording(source, instruction):
    manifest, ops, skipped = read_recording(source)
    events = [
        json.loads(line) for line in (source / "events.jsonl").read_text().splitlines()
    ]
    stages = [e for e in events if e["event"] == "staging.completed"]
    if skipped or len(stages) != 1 or any("code" in e for e in events):
        raise RuntimeError("Expected exactly one successful stage and no failures")
    stage = stages[0]
    folder = source / "diagnostics" / "staging" / f"{stage['seq']:06d}"
    request = json.loads((folder / "request.json").read_text())
    if (
        request["instruction"] != instruction
        or stage["proposal_model"] != IMAGE_MODEL
        or len(stage.get("proposal_request_ids", [])) != 2
        or stage.get("http_status") != 200
    ):
        raise RuntimeError("Incomplete proposal or lifting evidence")
    views = json.loads((folder / "views.json").read_text())
    if (
        len(views) != 2
        or views[0]["camera"]["extrinsics"] == views[1]["camera"]["extrinsics"]
    ):
        raise RuntimeError("Expected two distinct calibrated cameras")
    for i, view in enumerate(views):
        intr = view["camera"]["intrinsics"]
        for kind in ("view", "proposal"):
            with Image.open(folder / f"{kind}_{i}.png") as image:
                if image.size != (intr["image_width"], intr["image_height"]):
                    raise RuntimeError("Staging image and calibration disagree")
                image.verify()
    stats = json.loads((source / "summary.json").read_text())["profiling"]["calls"]
    if stats.get("actor.realize") != 1 or (
        manifest["config"]["retargeter"] == "rokoko"
        and stats.get("actor.retargeting") != 1
    ):
        raise RuntimeError("Actor realization or retargeting missing")
    pose = json.loads((folder / "pose.json").read_text())
    SMPLXPose(**pose)
    applied = [op for op in ops if op["op"] == "apply"]
    if (
        len(applied) != 1
        or applied[0]["seq"] != stage["apply_seq"]
        or applied[0]["actions"][0]["params"]["pose"]["smplx"] != pose
    ):
        raise RuntimeError("Recovered pose differs from the committed action")
    if ops[-1]["op"] != "shoot" or ops[-1]["usage"]["steps"] != 1:
        raise RuntimeError("Expected one action and a final capture")
    return stage


def write_preview(out, folder):
    """Arrange unaltered captures and calibrated inputs for visual inspection."""
    labels = [
        ("01   Main camera", folder / "view_0.png"),
        ("02   Main proposal", folder / "proposal_0.png"),
        ("03   Initial view", out / "initial.jpg"),
        ("04   Auxiliary camera", folder / "view_1.png"),
        ("05   Auxiliary proposal", folder / "proposal_1.png"),
        ("06   Rendered portrait", out / "portrait.jpg"),
    ]
    sheet = Image.new("RGB", (1596, 828), "#101721")
    draw = ImageDraw.Draw(sheet)
    try:
        font = ImageFont.truetype("DejaVuSans-Bold.ttf", 21)
    except OSError:
        font = ImageFont.load_default()
    for index, (label, path) in enumerate(labels):
        x, y = 12 + 528 * (index % 3), 12 + 408 * (index // 3)
        draw.text(
            (x + 3, y + 8),
            label,
            font=font,
            fill="#86e1d8" if index == 5 else "#edf2f7",
        )
        with Image.open(path) as picture:
            sheet.paste(
                picture.convert("RGB").resize((516, 344), Image.Resampling.LANCZOS),
                (x, y + 46),
            )
    sheet.save(out / "comparison.jpg", quality=94, subsampling=0)


def run(out, *, intent, actor, device, endpoint, riad=False):
    scene = "moroccan_riad" if riad else "studio"
    direction = DIRECTION
    if riad:
        direction = direction.replace(
            "in a plain studio", "on the dry courtyard tiles beside the riad pool"
        )
    out.mkdir(parents=True, mode=0o700, exist_ok=False)
    proposal = OpenAIProposal(model=IMAGE_MODEL, quality="medium")
    proposal.preflight()
    with SMPLestX(endpoint=endpoint) as lifting:
        pipeline = Staging(proposal=proposal, lifting=lifting, views=2)
        with PhysBooth(
            scene,
            lighting_condition="day" if riad else None,
            actor=actor,
            retargeter=Rokoko() if actor != "smplx" else None,
            task="staging_only",
            staging=pipeline,
            device=device,
            width=864,
            preview_preset="draft",
            samples=12,
            final_samples=64,
            seed=21,
            timeout=600,
        ) as host:
            rec = host.attach(
                Recorder(out / "source", images="all", diagnostics=True, profiling=True)
            )
            initial = host.reset()
            initial.image.save(out / "initial.jpg", quality=94)
            print(scene, "ready", flush=True)
            # Verify the local service before spending on the language request.
            lifting.preflight()
            print("Lifting ready", flush=True)
            brief = plan(intent, direction)
            save(out / "brief.json", brief)
            print("Language instruction received", flush=True)
            controller = host.planner
            result = controller.actor.stage(
                brief["instruction"],
                target_uv=(0.4, 0.1) if riad else (0.5, 0.095),
                support="standing" if riad else "auto",
            )
            if not result.applied or result.views != 2:
                raise RuntimeError("Expected a two-view staged actor")
            print("Pose applied", flush=True)
            staged = controller.observe()
            staged.viewfinder.save(out / "viewfinder.jpg", quality=95)
            photo = controller.shoot()
            photo.image.save(out / "portrait.jpg", quality=96)
        if rec.error:
            raise rec.error
    stage = check_recording(rec.path, brief["instruction"])
    write_preview(out, rec.path / "diagnostics" / "staging" / f"{stage['seq']:06d}")
    print("Checking offline replay", flush=True)
    report = replay(rec.path, out / "replay")
    if not report["metadata_match"] or len(report["captures"]) != 3:
        raise RuntimeError("Replay mismatch. Inspect replay/replay.json")
    save(
        out / "verification.json",
        dict(
            stage=stage,
            metadata_match=True,
            pixel_exact=report["pixel_exact"],
            captures=report["captures"],
        ),
    )
    print("Verified", out, flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output_dir", type=Path)
    parser.add_argument("--intent")
    parser.add_argument(
        "--riad",
        action="store_true",
        help="Use the daylight courtyard and dry poolside marker",
    )
    parser.add_argument(
        "--actor", default="smplx", help="smplx or the stem of a native Genesis 9 asset"
    )
    parser.add_argument("--device", choices=("gpu", "cpu"), default="gpu")
    parser.add_argument("--endpoint", help="Optional trusted external lifting service")
    parser.add_argument(
        "--live",
        action="store_true",
        help="Send one language and two image requests to OpenAI",
    )
    args = parser.parse_args()
    if args.intent is None:
        args.intent = (
            "A graceful travel portrait beside the courtyard pool, enjoying a quiet moment in the morning light."
            if args.riad
            else DEFAULT_INTENT
        )
    if not args.live or not args.intent.strip():
        parser.error("Supply --live and a nonempty intent for this paid example")
    try:
        run(
            args.output_dir,
            intent=args.intent,
            actor=args.actor,
            device=args.device,
            endpoint=args.endpoint,
            riad=args.riad,
        )
    except Exception as exc:
        # Avoid dumping provider responses, multipart inputs or credentials.
        if type(exc).__module__.startswith("openai"):
            raise SystemExit(
                f"{type(exc).__name__} HTTP {getattr(exc, 'status_code', None)} code={getattr(exc, 'code', None)} param={getattr(exc, 'param', None)}"
            ) from None
        raise


if __name__ == "__main__":
    main()
