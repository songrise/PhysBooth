import argparse
import os
import shutil
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from physbooth import SceneCatalog

from .cases import SCENES, cases, profiles
from .runner import fingerprint, launcher, run, write
from .scene_audit import runner as audit
from .scene_audit.report import summary as scene_summary


def main():
    p = argparse.ArgumentParser(
        description="Run local PhysBooth checks or rebuild reports from saved evidence."
    )
    p.add_argument(
        "--output",
        type=Path,
        help="Dedicated QA directory (required except for --list)",
    )
    p.add_argument(
        "--group",
        choices=["scene_audit", "baseline", "matrix", "actions", "all"],
        default="all",
    )
    p.add_argument("--scene", action="append", help="Limit to these release scene IDs")
    p.add_argument("--case", action="append", help="Limit to specific case IDs")
    p.add_argument("--seed", type=int, default=617)
    p.add_argument("--workers", type=int, choices=[1, 2], default=1)
    p.add_argument("--device", choices=["cpu", "gpu"], default="gpu")
    p.add_argument("--width", type=int, default=384)
    p.add_argument("--resume", action="store_true")
    p.add_argument("--report-only", action="store_true")
    p.add_argument("--list", action="store_true")
    args = p.parse_args()
    scenes = (
        [s for s in SCENES if not args.scene or s in args.scene]
        if args.group in ("scene_audit", "all") and not args.case
        else []
    )
    jobs = [
        j
        for j in cases(args.group, args.seed)
        if (not args.scene or j.scene in args.scene)
        and (not args.case or j.name in args.case)
    ]
    selected_scenes = {j.scene for j in jobs} | set(scenes)
    if (
        set(args.case or []) - {j.name for j in jobs}
        or set(args.scene or []) - selected_scenes
    ):
        p.error("At least one case or scene did not match. Check --list.")
    if not jobs and not scenes:
        p.error("No matching QA cases")
    if args.list:
        for name in scenes:
            print("scene_audit", name)
        for j in jobs:
            print(j.name, j.body, j.lens, j.seed)
        return 0
    if not args.output:
        p.error("Specify --output")
    out = args.output.resolve()
    if args.report_only and (args.resume or not out.is_dir()):
        p.error("--report-only needs an existing directory and cannot use --resume")
    if not args.report_only and out.exists() and any(out.iterdir()) and not args.resume:
        p.error("Use an empty QA directory or --resume")
    if (
        (args.resume or args.report_only)
        and out.exists()
        and any(out.iterdir())
        and not (out / "profiles.json").is_file()
        and not (out / "scene_audit").is_dir()
    ):
        p.error("Expected a QA directory with profiles.json or scene_audit/")
    if not args.report_only:
        out.mkdir(parents=True, exist_ok=True)
        binary = shutil.which(os.environ.get("PHYSBOOTH_BLENDER", "blender"))
        if not binary:
            p.error("Set PHYSBOOTH_BLENDER")
        if scenes:
            audit.run(out, scenes, binary, args.workers, args.resume)
    scene_stats = scene_summary(out, scenes) if scenes else None
    if not jobs:
        return {"PASS": 0, "REVIEW": 2, "FAIL": 1}[scene_stats["gate"]]
    if not args.report_only:
        try:
            import numpy  # noqa: F401
        except ImportError:
            p.error("Install numpy for image checks")
        if args.width < 1 or args.seed < 0:
            p.error("Expected positive width and non-negative seed")
        opts = dict(
            width=args.width,
            threads=6,
            device=args.device,
            assets=str(SceneCatalog().assets.resolve()),
            sdk=fingerprint(),
            blender=str(Path(binary).resolve()),
        )
        write(out / "profiles.json", profiles())
        with tempfile.TemporaryDirectory(dir=out) as tmp:
            wrapper = Path(tmp) / "blender"
            launcher(wrapper, binary)
            with ThreadPoolExecutor(args.workers) as threads:
                list(
                    threads.map(lambda j: run(j, out, opts, wrapper, args.resume), jobs)
                )
    from .report import report

    return report(out, jobs, scene_stats)


if __name__ == "__main__":
    raise SystemExit(main())
