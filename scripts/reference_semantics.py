"""Join reviewed parameter descriptions to live SDK signatures and action schemas."""
import json
from html import escape

from reference_catalog import ROOT, catalog


def unique_keys(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"Duplicate parameter metadata key: {key}")
        result[key] = value
    return result


def action_fields(schema, prefix=""):
    for name, spec in schema.get("properties", {}).items():
        path = prefix + name
        yield path, spec, name in schema.get("required", ())
        yield from action_fields(spec, path + ".")


def inputs(info):
    if "schema" in info:
        yield from action_fields(info["schema"])
    else:
        for name, arg in info.get("parameters", {}).items():
            yield name, arg, arg["default"] is None and not arg["kind"].startswith("VAR_")


def read_notes(source, entries):
    notes = json.loads((source / "semantics.json").read_text(encoding="utf-8"),
                       object_pairs_hook=unique_keys)
    if unknown := notes.keys() - entries.keys():
        raise ValueError(f"Unknown chapters in semantics.json: {sorted(unknown)}")
    # The canonical pose travels unchanged inside set_pose. Share descriptions,
    # but read required flags from JSON and constructor defaults from Python.
    pose = notes.setdefault("actor/set_pose", {})
    for name, note in notes.get("staging/smplx_pose", {}).items():
        path = "pose.smplx." + name
        if path in pose:
            raise ValueError(f"Describe {path} under staging/smplx_pose only")
        pose[path] = note

    for key, info in entries.items():
        fields = notes.get(key, {})
        expected = {path for path, _, _ in inputs(info)}
        if fields.keys() != expected:
            raise ValueError(f"{key}: review parameter notes for {sorted(fields.keys() ^ expected)}")
        aliases = info.get("aliases", {})
        for name, arg in info.get("parameters", {}).items():
            if not arg["kind"].startswith("VAR_") and aliases.get(name, name) not in expected:
                raise ValueError(f"{key}/{name}: missing action parameter mapping")
        for path, spec, required in inputs(info):
            note = fields[path]
            if (not isinstance(note, dict) or "description" not in note
                    or note.keys() - {"description", "constraints", "omitted", "type"}
                    or not all(isinstance(v, str) and v.strip() for v in note.values())):
                raise ValueError(f"{key}/{path}: invalid parameter notes")
            if not spec.get("type") and "type" not in note:
                raise ValueError(f"{key}/{path}: missing type for unannotated argument")
            if "omitted" in note and (required or path in info.get("parameters", {}) or path in aliases.values()):
                raise ValueError(f"{key}/{path}: use the SDK signature for required fields and defaults")
    return notes


def describe_type(spec, note):
    dimensions = ""
    while spec["type"] == "array":
        count = spec.get("minItems")
        size = str(count) if count is not None and count == spec.get("maxItems") else ""
        dimensions += f"[{size}]"
        spec = spec["items"]
    return (spec.get("type") or note["type"]) + dimensions


def limits(spec):
    if spec.get("enum"):
        yield "Allowed values are " + ", ".join(map(str, spec["enum"])) + "."
    while "items" in spec:
        spec = spec["items"]
    if "minimum" in spec and "maximum" in spec:
        yield f'Values range from {spec["minimum"]} to {spec["maximum"]} inclusive.'
    if "exclusiveMinimum" in spec:
        yield f'Values must exceed {spec["exclusiveMinimum"]}.'


def parameter_list(key, info, notes):
    """Render one searchable entry per input, with a link for each spelling."""
    aliases = {path: py for py, path in info.get("aliases", {}).items()}
    page = "ref-" + key.replace("/", "-").replace("_", "-")
    items = ['<dl class="spec-list">']
    for path, spec, required in inputs(info):
        name = aliases.get(path, path)
        py = info.get("parameters", {}).get(name, {})
        note = notes[path]
        prefix = {"VAR_KEYWORD": "**", "VAR_POSITIONAL": "*"}.get(py.get("kind"), "")
        label = f'<a href="#{page}/{name}">{prefix}{name}</a>'
        if name != path:
            label += f'<small id="{page}/{path}">JSON <a href="#{page}/{path}">{path}</a></small>'
        kind = py.get("type") or describe_type(spec, note)
        state = "required" if required else "optional"
        default = py.get("default")
        if default is not None:
            if len(default) > 40 and key == "staging/smplx_pose" and not default.strip("(), 0."):
                default = "all zeros"
            state = f'default <code>{escape(default)}</code>'
            if required:
                state = f"Python {state} · required in JSON"
        label += f'<small>{escape(kind)} · {state}</small>'
        if "omitted" in note:
            label += f'<small>If omitted · {escape(note["omitted"])}</small>'
        text = [note["description"], *limits(spec)]
        if "constraints" in note:
            text.append(note["constraints"])
        items.append(f'<div data-key="{name}"><dt>{label}</dt><dd><p>{escape(" ".join(text))}</p></dd></div>')
    return "".join(items) + "</dl>"


if __name__ == "__main__":
    entries = catalog()
    notes = read_notes(ROOT / "docs/reference", entries)
    actions = [path for key in notes if "schema" in entries[key] for path in notes[key]]
    nested = sum("." in path for path in actions)
    python = sum(len(fields) for key, fields in notes.items() if "schema" not in entries[key])
    print(f"Documented {len(actions) - nested} action parameters, {nested} nested fields and {python} Python arguments")
