"""Summarize saved scene evidence independently of the render suite."""

import json
from collections import Counter

from ..cases import SCENES
from ..runner import write
from .runner import failed, read


def summary(out, names):
    dst = out / "scene_audit"
    rows = []
    for name in names:
        try:
            row = read(dst / (name + ".json"), name)
        except (ValueError, KeyError, TypeError, OSError, AttributeError) as exc:
            row = failed(name, "evidence.invalid", str(exc))
        rows.append(row)
    counts = Counter(r["status"] for r in rows)
    gate = "FAIL" if counts["fail"] else "REVIEW" if counts["review"] else "PASS"
    prefix = "" if set(names) == set(SCENES) else "selection-"
    stats = dict(
        gate=gate,
        scenes=len(rows),
        viewports=sum(len(r.get("cameras", [])) for r in rows),
        paired_scenes=sum(len(r.get("lighting", [])) == 2 for r in rows),
        counts={k: counts[k] for k in ("pass", "review", "fail")},
        path=f"scene_audit/{prefix}REPORT.md",
    )
    md = [
        f"# PhysBooth · scene audit · {gate}",
        "",
        f"{len(rows)} scenes · {stats['viewports']} declared views · {stats['paired_scenes']} tested day/night pairs",
        "",
        f"{counts['pass']} passed · {counts['review']} for review · {counts['fail']} failed",
        "",
        "Each scene links to its probe data. Errors block release. Review items require inspection. Informational entries do not affect the gate.",
        "",
        "This audit uses the saved frame and authored optics. It does not render, score visual quality, or test every animation frame.",
        "",
        "| Scene | Result | Views | Variants | Findings |",
        "|---|---|---:|---|---|",
    ]
    records = []
    for r in rows:
        name = r["scene"]
        findings = ", ".join(
            f"{code} ({i['count']})"
            for code, i in sorted(r["issues"].items())
            if i["severity"] != "info"
        )
        conditions = ", ".join(t["condition"] for t in r.get("lighting", []))
        link = f"[{name}]({name}.json)" if (dst / (name + ".json")).is_file() else name
        md.append(
            f"| {link} | {r['status']} | {len(r.get('cameras', []))} | {conditions} | {findings} |"
        )
        records.append(dict(scene=name, status=r["status"], issues=r["issues"]))
    md.extend(["", "## Findings", ""])
    for severity in ("error", "review", "info"):
        for r in records:
            for code, item in sorted(r["issues"].items()):
                if item["severity"] == severity:
                    detail = ", ".join(
                        str(x).replace("\n", " ").replace("*", r"\*")
                        for x in item["examples"]
                    )
                    md.append(
                        f"- **{r['scene']}** · {severity} · `{code}` × {item['count']} — {detail}"
                    )
    dst.mkdir(exist_ok=True)
    write(dst / (prefix + "report.json"), dict(summary=stats, cases=records))
    (out / stats["path"]).write_text("\n".join(md) + "\n")
    print(json.dumps(stats), out / stats["path"])
    return stats
