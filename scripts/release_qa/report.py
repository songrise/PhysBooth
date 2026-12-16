"""Rebuild the release gate and inspectable contact sheets without Blender."""

import json
from collections import Counter

from PIL import Image, ImageDraw, ImageFont, ImageOps

from .cases import cases, expected_profiles
from .checks import inspect_case
from .runner import write

COLORS = {
    "pass": "#147056",
    "review": "#9f5700",
    "fail": "#b93232",
    "pending": "#5a6671",
}


def sheet(out, kind, rows, prefix):
    actions = kind == "actions"
    names = (
        ["reset", "step1", "step2", "step3", "step4", "shoot"] if actions else ["shoot"]
    )
    columns = len(names) if actions else min(4, len(rows))
    w, h = (238, 165) if actions else (318, 226)
    canvas = Image.new(
        "RGB",
        (columns * w, ((len(rows) * len(names) + columns - 1) // columns) * h),
        "#f3f6f8",
    )
    draw = ImageDraw.Draw(canvas)
    try:
        font = ImageFont.truetype("DejaVuSans.ttf", 13)
    except OSError:
        font = ImageFont.load_default()
    for i, row in enumerate(rows):
        for j, frame in enumerate(names):
            index = i * len(names) + j
            x, y = index % columns * w, index // columns * h
            status = row["status"]
            path = out / row["name"] / (frame + ".jpg")
            height = h - (32 if actions else 50)
            draw.rectangle((x + 3, y + 3, x + w - 3, y + height + 3), fill="#18222b")
            try:
                with Image.open(path) as im:
                    thumb = ImageOps.contain(im, (w - 6, height))
                    canvas.paste(
                        thumb,
                        (
                            x + (w - thumb.width) // 2,
                            y + 3 + (height - thumb.height) // 2,
                        ),
                    )
            except (OSError, ValueError):
                draw.text(
                    (x + 10, y + height // 2),
                    (row["errors"] or ["No capture"])[0][:36],
                    font=font,
                    fill="white",
                )
            tag = status.upper() + (" *" if row.get("framing") else "")
            title = (
                row["scene"] + " / " + frame if actions else row["name"] + "   " + tag
            )
            draw.text((x + 6, y + height + 6), title, font=font, fill=COLORS[status])
            if not actions:
                draw.text(
                    (x + 6, y + height + 24),
                    row["body"] + " / " + row["lens"],
                    font=font,
                    fill="#354257",
                )
    canvas.save(out / (prefix + kind + ".jpg"), quality=92, subsampling=0)


def profile_errors(out):
    try:
        recorded = json.loads((out / "profiles.json").read_text())
        expected = expected_profiles()
        if len(recorded) != len(expected):
            return ["Incomplete profile grid"]
        errors = []
        for item in recorded:
            pair = item["body"], item["lens"]
            allowed = expected.pop(pair)
            if (
                item["expected"] is not allowed
                or item["accepted"] is not allowed
                or item["valid"] is not True
            ):
                errors.append("/".join(pair))
        return errors
    except (ValueError, OSError, KeyError, TypeError) as e:
        return [f"Invalid profiles.json: {e}"]


def report(out, jobs, scene_stats=None):
    rows = [inspect_case(out / job.name, job) for job in jobs]
    full = {j.name for j in jobs} == {j.name for j in cases()}
    prefix = "" if full else "selection-"
    totals = Counter(r["status"] for r in rows)
    issues = profile_errors(out)
    gate = (
        "FAIL"
        if issues or totals["fail"] or totals["pending"]
        else "REVIEW"
        if totals["review"]
        else "PASS"
    )
    if scene_stats and (scene_stats["gate"] == "FAIL" or gate == "PASS"):
        gate = scene_stats["gate"]
    summary = dict(
        scene_audit=scene_stats,
        gate=gate,
        scope="full" if full else "selection",
        selected=len(rows),
        executed=sum(r["executed"] for r in rows),
        captures=sum(r["captures"] for r in rows),
        actions=sum(r["actions"] for r in rows),
        counts={k: totals[k] for k in COLORS},
        profile_errors=issues,
    )
    md = [
        f"# PhysBooth release QA · {summary['scope']} · {gate}",
        "",
        f"{summary['executed']} of {len(rows)} selected sessions completed. Recorded {summary['captures']} images and {summary['actions']} action receipts.",
        "",
        "[Profile grid](profiles.json) · "
        + (", ".join(issues) if issues else "matches expected compatibility"),
        "",
        "An asterisk marks an additional framing note. A foreground object can hide part of the actor even when the head and chest are visible.",
        "",
        "A review calls for visual inspection. Foot distances use one ray per sole. Head and chest probes check two sightlines only. Neither check measures balance or aesthetic quality.",
        "",
    ]
    if scene_stats:
        md.extend(
            [
                f"[Scene audit]({scene_stats['path']}) · {scene_stats['gate']} · {scene_stats['scenes']} scenes",
                "",
            ]
        )
    for kind in ("baseline", "matrix", "actions"):
        group = [r for r in rows if r["kind"] == kind]
        if not group:
            continue
        sheet(out, kind, group, prefix)
        md.extend(
            [
                f"## [{kind.title()}]({prefix}{kind}.jpg)",
                "",
                "| Case | Kit | Seed | Result | Findings |",
                "|---|---|---:|---|---|",
            ]
        )
        for r in group:
            name = r["name"]
            notes = (
                " / ".join(
                    r["errors"]
                    + r["warnings"]
                    + ["* " + note for note in r.get("framing", [])]
                )
                .replace("|", "&#124;")
                .replace("\n", " ")
            )
            link = (
                f"[{name}]({name}/result.json)"
                if (out / name / "result.json").exists()
                else name
            )
            md.append(
                f"| {link} | {r['body']} / {r['lens']} | {r['seed']} | {r['status']} | {notes} |"
            )
        md.append("")
    write(out / (prefix + "report.json"), dict(summary=summary, cases=rows))
    (out / (prefix + "REPORT.md")).write_text("\n".join(md))
    print(json.dumps(summary), out / (prefix + "REPORT.md"))
    return 1 if gate == "FAIL" else 2 if gate == "REVIEW" else 0
