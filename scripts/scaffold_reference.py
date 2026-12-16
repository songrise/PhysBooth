"""Create missing reference drafts and refresh the inspectable SDK snapshot."""
import argparse
import json
from collections import Counter

from reference_catalog import GROUPS, ROOT, catalog

SOURCE = ROOT / "docs/reference"


def snapshot(entries):
    return json.dumps(entries, indent=2, ensure_ascii=False, sort_keys=True) + "\n"


def scaffold(source, entries):
    templates = {name: (ROOT / f"docs/templates/{name}.md").read_text(encoding="utf-8")
                 for name in ("action", "api")}
    created = 0
    for key, info in entries.items():
        path = source / f"{key}.md"
        if path.exists():
            continue
        path.parent.mkdir(parents=True, exist_ok=True)
        template = templates["action" if "schema" in info else "api"]
        with path.open("x", encoding="utf-8") as out:
            out.write(template.replace("{{key}}", key))
        created += 1

    data = snapshot(entries)
    path = source / "contracts.json"
    if not path.exists() or path.read_text(encoding="utf-8") != data:
        path.write_text(data, encoding="utf-8")
    return created


def check(source, entries):
    files = {str(p.relative_to(source).with_suffix("")) for p in source.glob("*/*.md")}
    if files != set(entries):
        raise ValueError(f"Missing chapters {sorted(entries.keys() - files)}, "
                         f"orphaned chapters {sorted(files - entries.keys())}")
    path = source / "contracts.json"
    if not path.exists() or path.read_text(encoding="utf-8") != snapshot(entries):
        raise ValueError("SDK contracts changed. Run scaffold_reference.py and review contracts.json.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="Check coverage and SDK drift without writing")
    args = parser.parse_args()
    entries = catalog()
    if not args.check:
        print(f"Created {scaffold(SOURCE, entries)} drafts. Existing Markdown preserved.")
    check(SOURCE, entries)
    counts = Counter(key.split("/")[0] for key in entries)
    print(" · ".join(f"{group} {counts[group]}" for group in GROUPS))


if __name__ == "__main__":
    main()
