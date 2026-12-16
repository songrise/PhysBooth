"""Render reviewed SDK pages and optional local drafts with the same reader."""
import ast
import json
import re
from html import escape

from markdown import markdown

from reference_catalog import GROUPS, ROOT, catalog, pb
from scaffold_reference import SOURCE, check

SITE = ROOT / "website"
SLOTS = re.compile(r"^\{\{(\w+)\}\}$", re.M)


def md(text):
    return markdown(text, extensions=["tables", "fenced_code"])


def table(columns, rows):
    head = "".join(f'<th scope="col">{c}</th>' for c in columns)
    body = "".join(
        "<tr>" + "".join(f"<td>{escape(str(c))}</td>" for c in row) + "</tr>"
        for row in rows
    )
    return f"<table><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table>"


def code(text, kind="python"):
    return f'<pre class="{kind}"><code>{escape(text)}</code></pre>'


def signature(info):
    if "signature" in info:
        return code(info["signature"])
    return (f'<p>Send <code>{info["title"]}</code> through the action interface. '
            'There is no dedicated Python shortcut.</p>'
            + code('env.planner.apply([{"action": "' + info["title"] + '", "params": params}])'))


def constraints(spec):
    return " · ".join(f"{name}={json.dumps(value)}" for name, value in spec.items()
                      if name not in {"type", "properties", "description", "items", "additionalProperties"}) or "—"


def parameters(info):
    parts = []
    if info.get("choices"):
        parts.append(table(["Member", "Value"], info["choices"].items()))
    if info.get("parameters"):
        rows = []
        for name, p in info["parameters"].items():
            prefix = {"VAR_KEYWORD": "**", "VAR_POSITIONAL": "*"}.get(p["kind"], "")
            default = p["default"] if p["default"] is not None else ("—" if prefix else "Required")
            rows.append([prefix + name, p["type"] or "—", default])
        parts.append(table(["Python argument", "Annotation", "Default"], rows))
    for python, wire in info.get("aliases", {}).items():
        parts.append(f"<p>Python <code>{python}</code> maps to <code>{wire}</code> in the action.</p>")
    if "schema" in info:
        schema = info["schema"]
        rows = [(k, p.get("type", "—"), "Yes" if k in schema.get("required", []) else "No", constraints(p))
                for k, p in schema["properties"].items()]
        if rows:
            parts.append(table(["JSON parameter", "Type", "Required", "Schema limits"], rows))
        else:
            parts.append("<p>This action takes no parameters.</p>")
        parts.append('<details class="signature"><summary>Base JSON schema</summary>'
                     + code(json.dumps(schema, indent=2), "json") + "</details>")
    return "\n".join(parts)


def permissions(info):
    args = ", ".join(f"<code>{p}</code>" for p in info["requires"])
    parts = [f"Required controls include {args}." if args else "Check the current task for availability."]
    if info["needs_actor"]:
        parts.append("An actor must be present.")
    if info["devices"]:
        parts.append("Compatible equipment includes " + ", ".join(info["devices"]) + ".")
    parts.append("After reset, use <code>env.planner.action_schemas()</code> for current restrictions.")
    return "<p>" + " ".join(parts) + "</p>"


def returns(info):
    parts = []
    if info.get("returns"):
        parts.append(f'<p>Return annotation <code>{escape(info["returns"])}</code></p>')
    if info.get("fields"):
        parts.append(table(["Data field", "Annotation"], info["fields"].items()))
    for name in info.get("properties", []):
        parts.append(f"<p>Property <code>{name}</code></p>")
    return "\n".join(parts)


def asset(key, slot, draft):
    if slot == "example":
        path = ROOT / f"docs/examples/{key}.py"
        if path.is_file():
            text = path.read_text(encoding="utf-8").strip()
            if not ast.parse(text, filename=str(path)).body:
                raise ValueError(f"Empty example {path}")
            return code(text)
    else:
        base = f"assets/reference/{key}"
        images = [(base + ".svg", "Diagram")] if slot == "diagram" else [
            (base + "-before.jpg", "Before"), (base + "-after.jpg", "After")]
        if all((SITE / path).is_file() for path, _ in images):
            if slot == "diagram":
                return (f'<figure class="ref-diagram"><img loading="lazy" src="{images[0][0]}" '
                        f'alt="{key.split("/")[-1]} diagram"></figure>')
            figures = "".join(f'<figure><img src="{path}" alt="{key.split("/")[-1]} {label}" '
                              f'loading="lazy"><figcaption>{label}</figcaption></figure>'
                              for path, label in images)
            return '<div class="doc-pair">' + figures + "</div>"
    if draft:
        return f"<p><em>Draft · {slot} pending</em></p>"
    raise ValueError(f"{key}: missing {slot} asset. Supply it or remove the optional media slot.")


def chapter(key, info, source):
    group, slug = key.split("/")
    heading, guide = GROUPS[group]
    text = (source / f"{key}.md").read_text(encoding="utf-8")
    status = re.match(r"<!-- status: (draft|ready) -->\n", text)
    if not status or text.count("<!-- status:") != 1:
        raise ValueError(f"{key}: expected one draft or ready status")
    draft = status[1] == "draft"
    if not draft and re.search(r"\bTODO\b", text):
        raise ValueError(f"{key}: ready chapter still contains TODOs")
    slots = SLOTS.findall(text)
    required = {"signature", "parameters", "example", "returns", "related"}
    if "schema" in info:
        required.add("permissions")
    unknown = set(slots) - required - {"diagram", "comparison"}
    if unknown or required - set(slots) or len(slots) != len(set(slots)) or "{{" in SLOTS.sub("", text):
        raise ValueError(f"{key}: check duplicate, missing or unknown slots {required ^ set(slots)}")
    text = re.sub(r"<!-- TODO: (.*?) -->", r"*Draft · \1*", text)
    parts = [
        f'<section id="ref-{group}-{slug.replace("_", "-")}" class="page sdk-ref" data-nav="ref-session" '
        f'data-ref-group="{heading}" data-guide="{guide}" data-version="{pb.__version__}" hidden>',
        f'<h1>{escape(info["title"])}</h1>',
    ]
    if draft:
        parts.append("<p><strong>Draft preview</strong> · Unpublished</p>")
    blocks = {"signature": signature, "parameters": parameters, "permissions": permissions, "returns": returns}
    for i, block in enumerate(SLOTS.split(text)):
        if i % 2 == 0:
            parts.append(md(block.strip()))
        elif block == "related":
            if "schema" in info:
                parts.append(f'<p><a href="#api/{slug}">View {slug} in the action catalog →</a></p>')
            else:
                parts.append(f'<p><a href="#{guide}">Read the related guide →</a></p>')
        elif block in blocks:
            parts.append(blocks[block](info))
        else:
            parts.append(asset(key, block, draft))
    parts.append("</section>")
    return draft, "\n".join(parts)


def chapters(source=SOURCE):
    entries = catalog()
    check(source, entries)
    return {key: chapter(key, entries[key], source)
            for group in GROUPS for key in sorted(entries) if key.startswith(group + "/")}
