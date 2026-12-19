"""Render reviewed SDK pages and optional local drafts with the same reader."""
import ast
import json
import re
from hashlib import sha256
from html import escape

from markdown import markdown
from PIL import Image

from reference_catalog import GROUPS, ROOT, catalog, pb
from reference_examples import COMPARISONS, PRESETS_KEY, preset_snippet, runnable
from reference_lighting import comparison_plot, explorer
from reference_semantics import parameter_list, read_notes
from scaffold_reference import SOURCE, check
from website_path import SITE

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
        if info["title"] == "SMPLXPose":
            return (code("SMPLXPose()") + '<details class="signature"><summary>Full constructor signature</summary>'
                    + code(info["signature"]) + '</details>')
        return code(info["signature"])
    return (f'<p>Send <code>{info["title"]}</code> through the action interface. '
            'There is no dedicated Python shortcut.</p>'
            + code('env.planner.apply([{"action": "' + info["title"] + '", "params": params}])'))


def schema_details(schema):
    return ('<details class="signature"><summary>Base JSON schema</summary>'
            + code(json.dumps(schema, indent=2), "json") + "</details>")


def parameters(key, info, notes):
    parts = []
    if info.get("choices"):
        parts.append(table(["Member", "Value"], info["choices"].items()))
    if notes:
        parts.append(parameter_list(key, info, notes))
    elif "schema" in info:
        parts.append("<p>This action takes no parameters.</p>")
    if "schema" in info:
        parts.append(schema_details(info["schema"]))
    return "\n".join(parts)


def permissions(info):
    args = ", ".join(f"<code>{p}</code>" for p in info["requires"])
    parts = [f"Required controls include {args}." if args else "Check the current task for availability."]
    if info["needs_actor"]:
        if info["title"] == "apply_pose_preset":
            parts.append("Choose a rig with an installed pose for this scene. The pose can place a deferred actor.")
        elif info["title"] == "set_pose":
            parts.append("Choose a rig. The first placement requires <code>actor.placement</code>.")
        else:
            parts.append('This action requires a <a href="#ref-session/initial_placement">placed actor</a>.')
    if info["devices"]:
        parts.append("Compatible equipment includes " + ", ".join(info["devices"]) + ".")
    parts.append("After reset, use <code>env.planner.action_schemas()</code> for current restrictions.")
    return "<p>" + " ".join(parts) + "</p>"


def returns(info):
    parts = []
    if info.get("returns"):
        parts.append(f'<p>Return annotation <code>{escape(info["returns"])}</code></p>')
    extra = [(k, v) for k, v in info.get("fields", {}).items() if k not in info.get("parameters", {})]
    if extra:
        parts.append(table(["Data field", "Annotation"], extra))
    for name in info.get("properties", []):
        if name == "viewfinder":
            parts.append("<p><code>viewfinder</code> returns a display copy with camera information when the policy permits it.</p>")
        else:
            parts.append(f"<p>Property <code>{name}</code></p>")
    return "\n".join(parts)


def asset_url(file):
    return f"{file}?v={sha256((SITE / file).read_bytes()).hexdigest()[:10]}"


def comparison_image(file, description):
    small = file.replace(".jpg", "-small.jpg")
    full = asset_url(file)
    src = f'src="{full}"'
    if (SITE / small).is_file():
        thumb = asset_url(small)
        src = f'src="{thumb}" data-full="{full}"'
        if file.startswith("assets/reference/camera/"):
            with Image.open(SITE / file) as image, Image.open(SITE / small) as preview:
                src += (f' width="{image.width}" height="{image.height}"'
                        f' srcset="{thumb} {preview.width}w, {full} {image.width}w"'
                        ' sizes="auto, (max-width: 1100px) 94vw, 42vw"')
    return f'<img {src} alt="{escape(description)}" loading="lazy">'


def full_example(key, text):
    program = runnable(key, text)
    ast.parse(program)
    setup = ""
    if "your_g9_actor" in program:
        setup = ('<p>Replace <code>your_g9_actor</code> with the name of your local Genesis 9 file '
                 'without <code>.blend</code>. See <a href="#ref-session/actor">actor setup</a>.</p>')
    return ('<details class="try-code"><summary>Run this example in Python</summary>'
            + setup + code(program) + '</details>')


def preset_program(source, name):
    snippet = preset_snippet(source, name)
    return code(snippet.split("# Preset\n")[1]), full_example(PRESETS_KEY, snippet)


def assets(key):
    """Discover optional media without executing the example or importing Blender."""
    parts = {}
    short = ""
    path = ROOT / f"docs/examples/{key}.py"
    if path.is_file():
        text = path.read_text(encoding="utf-8").strip()
        if not ast.parse(text, filename=str(path)).body:
            raise ValueError(f"Empty example {path}")
        if "env.actor.look_at_camera()" in text and key != "actor/set_subject_gaze_to_camera":
            short = ('<p class="example-requirement"><strong>Example requires Genesis 9 (G9)</strong> '
                     'The setup calls <a href="#ref-actor-set-subject-gaze-to-camera">'
                     '<code>look_at_camera()</code></a> for eye contact.</p>')
        if key == PRESETS_KEY:
            return {"diagram": short + explorer(text, asset_url, preset_program)}
        if key in COMPARISONS:
            _, marker, excerpt = text.partition("# Compare\n")
            if marker:
                ast.parse(excerpt, filename=str(path))
                short += code(excerpt)
            parts["example"] = full_example(key, text)
        else:
            parts["example"] = code(text)

    base = f"assets/reference/{key}"
    action = key.split("/")[-1].replace("_", " ")
    if (SITE / (base + ".svg")).is_file():
        parts["diagram"] = (f'<figure class="ref-diagram"><img loading="lazy" src="{base}.svg" '
                            f'alt="{action} diagram"></figure>')
    pair = [f"{base}-{side}.jpg" for side in ("before", "after")]
    available = [(SITE / file).is_file() for file in pair]
    if key in COMPARISONS and ("example" not in parts or not all(available)):
        raise ValueError(f"{key}: registered comparison needs code and both images")
    if any(available):
        if not all(available):
            raise ValueError(f"{key}: incomplete comparison pair")
        labels = COMPARISONS[key][1:] if key in COMPARISONS else ("Before", "After")
        figures = "".join(
            f'<figure>{comparison_plot(key, side)}{comparison_image(file, action + " · " + label)}'
            f'<figcaption>{escape(label)}</figcaption></figure>'
            for side, file, label in zip(("before", "after"), pair, labels)
        )
        parts["comparison"] = short + f'<div class="doc-pair ref-pair">{figures}</div>'
    if key == "lighting/set_light":
        size = assets("lighting/set_light_size")
        parts["softness"] = size["comparison"] + size["example"]
    return parts


def optional_slots(text, media):
    # Explicit slots choose the position. Otherwise use the template's default order.
    if "example" not in media:
        text = re.sub(r"(?m)^## Example\n\s*(?=\{\{example\}\})", "", text)
    for slot in ("diagram", "example", "comparison"):
        tag = "{{" + slot + "}}"
        if slot not in media:
            text = text.replace(tag, "")
        elif tag not in text:
            marker = re.search(r"(?m)^(?:## (?:Results and side effects|Behavior)$|\{\{related\}\})", text)
            if marker:
                title = "## Example\n\n" if slot == "example" else ""
                text = text[:marker.start()] + title + tag + "\n\n" + text[marker.start():]
    return text


def chapter(key, info, source, notes):
    group, slug = key.split("/")
    heading, guide = GROUPS[group]
    if key in {"session/options", "session/shot_presets", "session/shot_preset", "session/from_preset"}:
        guide = "sdk-scenes"
    text = (source / f"{key}.md").read_text(encoding="utf-8")
    status = re.match(r"<!-- status: (draft|ready) -->\n", text)
    if not status or text.count("<!-- status:") != 1:
        raise ValueError(f"{key}: expected one draft or ready status")
    draft = status[1] == "draft"
    if not draft and re.search(r"\bTODO\b", text):
        raise ValueError(f"{key}: ready chapter still contains TODOs")
    slots = SLOTS.findall(text)
    required = {"signature", "parameters", "returns", "related"}
    if "schema" in info:
        required.add("permissions")
    if key == "lighting/set_light":
        required.add("softness")
    unknown = set(slots) - required - {"diagram", "comparison", "example"}
    if unknown or required - set(slots) or len(slots) != len(set(slots)) or "{{" in SLOTS.sub("", text):
        raise ValueError(f"{key}: check duplicate, missing or unknown slots {required ^ set(slots)}")
    media = assets(key)
    text = optional_slots(re.sub(r"<!-- TODO: (.*?) -->", "", text), media)
    parts = [
        f'<section id="ref-{group}-{slug.replace("_", "-")}" class="page sdk-ref" data-nav="ref-session" '
        f'data-ref-group="{heading}" data-guide="{guide}" data-version="{pb.__version__}" hidden>',
        f'<h1>{escape(info["title"])}</h1>',
    ]
    if draft:
        parts.append("<p><strong>Draft preview</strong> · Unpublished</p>")
    blocks = {"signature": signature, "permissions": permissions, "returns": returns}
    for i, block in enumerate(SLOTS.split(text)):
        if i % 2 == 0:
            parts.append(md(block.strip()))
        elif block == "related":
            if "schema" in info:
                parts.append(f'<p><a href="#api/{slug}">View {slug} in Action space →</a></p>')
            else:
                parts.append(f'<p><a href="#{guide}">Read the related guide →</a></p>')
        elif block == "parameters":
            parts.append(parameters(key, info, notes))
        elif block in blocks:
            parts.append(blocks[block](info))
        else:
            parts.append(media[block])
    parts.append("</section>")
    html = "\n".join(parts)
    if draft:
        html = re.sub(r"<h2>[^<]+</h2>\s*(?=<h2>|<p><a href=)", "", html)
    return draft, html


def chapters(source=SOURCE):
    entries = catalog()
    check(source, entries)
    notes = read_notes(source, entries)
    return {key: chapter(key, entries[key], source, notes.get(key))
            for group in GROUPS for key in sorted(entries) if key.startswith(group + "/")}
