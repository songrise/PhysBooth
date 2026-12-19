"""Build a partial or complete local QA report. Never renders or calls providers."""

import argparse
from collections import Counter
import json
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont, ImageOps

from .interactions import jobs
from .interaction_checks import inspect
from .runner import write


def grid(root, kind, rows, prefix=""):
    series = ["staged", "lit", "motion", "shoot"] if kind == "g9" else ["shoot"]
    cols = 4 if kind != "interaction" else 5
    w, h = (380, 282) if kind == "g9" else (325, 239)
    canvas = Image.new(
        "RGB", (cols * w, ((len(rows) * len(series) + cols - 1) // cols) * h), "#101820"
    )
    draw = ImageDraw.Draw(canvas)
    try:
        font = ImageFont.truetype("DejaVuSans.ttf", 14)
    except OSError:
        font = ImageFont.load_default()
    for i, row in enumerate(rows):
        for j, name in enumerate(series):
            k = i * len(series) + j
            x, y = k % cols * w, k // cols * h
            frame = root / "cases" / row["name"] / (name + ".jpg")
            if frame.is_file():
                try:
                    with Image.open(frame) as photo:
                        thumb = ImageOps.contain(photo, (w - 6, h - 46))
                        canvas.paste(
                            thumb,
                            (
                                x + (w - thumb.width) // 2,
                                y + (h - 46 - thumb.height) // 2,
                            ),
                        )
                except OSError:
                    pass
            text = row["scene"].replace("_", " ").title()
            if kind == "g9":
                text += " / " + name
            detail = " / ".join(
                v for v in (row["view"], row["light"], row["status"]) if v
            )
            draw.text((x + 7, y + h - 43), text, font=font, fill="#f5f7f9")
            draw.text(
                (x + 7, y + h - 24),
                detail,
                font=font,
                fill={"pass": "#7fdacd", "fail": "#ff958a", "review": "#fdc865"}.get(
                    row["status"], "#a3b0bf"
                ),
            )
    canvas.save(root / (prefix + kind + ".jpg"), quality=90)


def totals(rows):
    count = Counter(row["status"] for row in rows)
    return {k: count[k] for k in ("pass", "review", "fail", "running", "pending")}


def extras(root):
    out = {}
    for name, path in (
        ("audit", "audit/scene_audit/report.json"),
        ("matrix", "matrix/selection-report.json"),
        ("actions", "actions/selection-report.json"),
    ):
        p = root / path
        if p.exists():
            out[name] = json.loads(p.read_text())["summary"]
    for name in ("mixed", "inverse", "atomicity", "atomicity64_full"):
        p = root / name / "result.json"
        if p.exists():
            r = json.loads(p.read_text())
            out[name] = {
                k: r[k]
                for k in (
                    "status",
                    "failed",
                    "batches",
                    "steps",
                    "transaction_pass",
                    "max_abs_meter_delta",
                )
                if k in r
            }
    for name in ("live", "g9-replay"):
        p = root / name / ("verification.json" if name == "live" else "replay.json")
        if p.exists():
            r = json.loads(p.read_text())
            out[name] = dict(
                metadata_match=r["metadata_match"],
                pixel_exact=r["pixel_exact"],
                captures=len(r["captures"]),
            )
    return out


def report(root, prefix=""):
    rows = [inspect(job, root / "cases") for job in jobs()]
    counts = totals(rows)
    modules = extras(root)
    peaks = {}
    for r in rows:
        for k, v in r.get("peaks", {}).items():
            if k not in peaks or peaks[k]["value"] < v:
                peaks[k] = dict(value=v, name=r["name"])
    result = dict(counts=counts, modules=modules, peaks=peaks, cases=rows)
    lines = [
        "# PhysBooth · 50-scene interaction QA",
        "",
        "Each job runs once per scene, viewport and lighting choice. G9 sessions are additional. Review flags require visual or geometric inspection. Counts below exclude other test groups.",
        "",
        "| Group | Pass | Review | Fail | Running* | Pending | Captures |",
        "|---|---:|---:|---:|---:|---:|---:|",
    ]
    for kind in ("interaction", "view", "g9"):
        group = [r for r in rows if r["kind"] == kind]
        grid(root, kind, group, prefix)
        lines.append(
            f"| [{kind}]({prefix}{kind}.jpg) | "
            + " | ".join(map(str, totals(group).values()))
            + f" | {sum(r['captures'] for r in group)} |"
        )
    lines += [
        "",
        "*Running means that the most recent attempt has no terminal record. Confirm the driver is alive before resuming.",
        "",
        "## Companion checks",
        "",
        "Missing modules have no completed report in this directory. Live staging is opt-in.",
        "",
    ]
    for name, summary in modules.items():
        lines.append(f"- {name} · " + json.dumps(summary.get("counts", summary)))
    if (root / "NOTES.md").is_file():
        lines.append("[Investigation notes](NOTES.md)")
    if (root / "checks").is_file():
        lines += [
            "",
            f"[Command exit codes](checks) · [Scene audit](audit/scene_audit/REPORT.md) · [Recorded metrics]({prefix}report.json)",
        ]
    lines += ["", "## Per-session resource peaks", ""]
    for key, peak in sorted(peaks.items()):
        lines.append(f"- {key} · {peak['value']} · {peak['name']}")
    lines += [
        "",
        "## Cases and evidence",
        "",
        "P0 marks potential state corruption. P1 marks a broken contract, failed job or missing evidence. P2 marks a heuristic requiring inspection. See actual.jsonl for ray samples and the recorded camera matrices.",
        "",
        "| Test | Status | Seconds | Findings |",
        "|---|---|---:|---|",
    ]
    for r in rows:
        path = "cases/" + r["name"] + "/result.json"
        label = f"[{r['name']}]({path})" if (root / path).exists() else r["name"]
        findings = {}
        for issue in r["issues"]:
            findings.setdefault(issue["priority"] + " " + issue["message"], []).append(
                issue["step"]
            )
        notes = "<br>".join(
            f"{k} ({', '.join(steps)})" for k, steps in findings.items()
        ).replace("|", "&#124;")
        lines.append(f"| {label} | {r['status']} | {r.get('seconds', '')} | {notes} |")
    write(root / (prefix + "report.json"), result)
    (root / (prefix + "REPORT.md")).write_text("\n".join(lines) + "\n")
    return counts


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument(
        "--snapshot",
        action="store_true",
        help="Write a separate audit of the evidence during a sweep",
    )
    args = parser.parse_args()
    counts = report(args.root, "snapshot-" if args.snapshot else "")
    print(counts)
    return (
        1
        if counts["fail"]
        else 2
        if counts["running"] or counts["pending"]
        else 3
        if counts["review"]
        else 0
    )


if __name__ == "__main__":
    raise SystemExit(main())
