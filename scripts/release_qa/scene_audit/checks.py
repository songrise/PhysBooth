"""Checks shared by the Blender probe and host-side fixtures."""

import re
from fnmatch import fnmatchcase

ROOTS = {"Architecture", "Furniture", "Props", "Cameras", "Collision", "PB_Lighting"}
ROLES = {
    "PB_Collider_": "collision_only",
    "PB_NoCollide_": "nonphysical",
    "PB_BlockSupport_": "blocked",
}


def check_object(name, role, blocks, add):
    for prefix, expected in ROLES.items():
        if name.lower().startswith(prefix.lower()):
            if not name.startswith(prefix):
                add("naming.case", name)
            actual = "blocked" if blocks and role == "nonphysical" else role
            if actual != expected:
                add(
                    "collision.prefix",
                    f"{name} expected {expected}, got {actual}",
                    "error",
                )
    if role == "solid" and re.search(
        r"lightblock|skydome|tyndall|^reference(?:[_. -]|$)|(?:^|[_. -])(?:ctrl|controller)(?:[_. -]|$)",
        name,
        re.I,
    ):
        add("collision.helper", name)


def rule_inventory(rules, names, add):
    """Match case-sensitive Blender source names, including instance generators."""
    summary = []
    names = sorted(names)
    for rule in rules:
        pattern = rule.get("exclude_pattern") or rule.get("pattern")
        if not pattern or not rule.get("enabled", True):
            continue
        hits = [n for n in names if fnmatchcase(n, pattern)]
        summary.append(dict(rule=rule, count=len(hits), examples=hits[:6]))
        if not hits:
            add("collision.unmatched", pattern)
        if "exclude_pattern" in rule:
            # Detect substring collisions such as *herb* on weatherboard.
            token = pattern.strip("*")
            if pattern == f"*{token}*" and token.isalpha():
                embedded = [
                    n
                    for n in hits
                    if re.search("[a-z]" + re.escape(token) + "[a-z]", n)
                ]
                if embedded:
                    add(
                        "collision.substring",
                        f"{pattern} also matches {embedded[0]} ({len(embedded)} embedded)",
                    )
    return summary


def status(issues):
    if any(item["severity"] == "error" for item in issues.values()):
        return "fail"
    return (
        "review"
        if any(item["severity"] == "review" for item in issues.values())
        else "pass"
    )
