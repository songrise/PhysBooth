"""Blender worker. Open an input read-only and write a separate, uncompressed file."""

from pathlib import Path
import ast
import hashlib
import json
import re
import sys

import bpy
from idprop.types import IDPropertyGroup

sys.path.insert(0, str(Path(__file__).parent))
import media_header

LOCAL = re.compile(r"(?i)(?:/(?:root|home|Users|workspace|Volumes|mnt|tmp|var/tmp|private/var)/|(?<![a-z])[a-z]:[\\/]|//\.\./|autodl-tmp)")
CREDIT = re.compile(r"licen[cs]e|credit|copyright|attribution|provenance|sources?\b|sources?_|asset.base.id|CC[ -]?(?:0|BY)|download.info|manifest\.json|reference[s]?\.txt", re.I)
DEV = re.compile(r"archived .*camera|revision|audit|verification|validation|review|variation|inventory|original cabin route|^v\d+_|construction|rework|changes|reconstruct|^README_V|_report\.json", re.I)
PATH = re.compile(r"(?i)(?:(?<![a-z])[a-z]:[\\/]|/(?:root|home|Users|workspace|Volumes|mnt|tmp|var/tmp|private/var)/|//\.\./)[^\n\r\"'<>]*")


def clean_string(value):
    if not LOCAL.search(value):
        return value
    if value.lstrip().startswith(("{", "[")):
        def redact(obj):
            if isinstance(obj, str):
                return PATH.sub("[local file]", obj)
            if isinstance(obj, dict):
                return {k: redact(v) for k, v in obj.items()}
            if isinstance(obj, list):
                return [redact(v) for v in obj]
            return obj
        try:
            return json.dumps(redact(json.loads(value)), ensure_ascii=False, indent=2)
        except ValueError:
            pass
    return PATH.sub("[local file]", value)


def is_script(name, body):
    if name.lower().endswith(".py"):
        return True
    try:
        tree = ast.parse(body)
    except (SyntaxError, ValueError):
        return False
    return any(isinstance(n, (ast.Import, ast.ImportFrom, ast.Call, ast.ClassDef, ast.FunctionDef))
               for n in ast.walk(tree))


def clean_texts(report):
    for text in list(bpy.data.texts):
        name = text.name
        body = text.as_string()
        linked = bpy.data.user_map(subset={text})[text]
        code = text.use_module or is_script(name, body)
        if code and linked:
            raise ValueError(f"Review executable text referenced by a scene data-block: {name}")
        if code or (not linked and DEV.search(name) and not CREDIT.search(name)):
            report["scripts" if code else "notes"].append(name)
            bpy.data.texts.remove(text)
            continue
        if text.filepath:
            text.filepath = ""
        cleaned = clean_string(body)
        if cleaned != body:
            text.from_string(cleaned)
        text.use_fake_user = True
        report["texts"][name] = hashlib.sha256(cleaned.encode()).hexdigest()


def clean_props(block):
    for key, value in list(block.items()):
        if isinstance(value, IDPropertyGroup):
            clean_props(value)
        elif isinstance(value, list):
            for row in value:
                if isinstance(row, IDPropertyGroup):
                    clean_props(row)
        elif isinstance(value, str) and LOCAL.search(value):
            block[key] = clean_string(value)


def ids():
    for prop in bpy.data.bl_rna.properties:
        if prop.type == 'COLLECTION':
            yield from getattr(bpy.data, prop.identifier)


def clean_paths(scene):
    scene.render.filepath = "//renders/"
    for block in ids():
        clean_props(block)
        tree = getattr(block, "node_tree", None)
        if tree:
            clean_props(tree)
        for node in getattr(tree or block, "nodes", ()):
            clean_props(node)
            if node.type == 'OUTPUT_FILE':
                node.mute = True
                node.base_path = "//renders/"
                for j, slot in enumerate(node.file_slots):
                    if LOCAL.search(slot.path):
                        slot.path = f"pass_{j}"
    for obj in scene.objects:
        for mod in obj.modifiers:
            if mod.type == "NODES" and mod.bake_directory:
                if mod.bake_target == "DISK" and mod.bakes:
                    raise ValueError(f"Review geometry nodes bake: {obj.name}")
                mod.bake_directory = ""
            pc = getattr(mod, "point_cache", None) or getattr(
                getattr(mod, "particle_system", None), "point_cache", None
            )
            if pc:
                if pc.use_external or pc.use_disk_cache:
                    raise ValueError(f"External simulation cache: {obj.name}")
                if pc.filepath:
                    pc.filepath = ""
    for kind in ("images", "fonts", "sounds", "volumes", "movieclips", "cache_files", "libraries"):
        for item in getattr(bpy.data, kind):
            if kind == "images" and item.source in ("GENERATED", "VIEWER"):
                if LOCAL.search(item.filepath):
                    item.filepath_raw = ""
                continue
            if item.filepath == "<builtin>":
                continue
            parts = list(getattr(item, "packed_files", ()))
            if not (parts or getattr(item, "packed_file", None)):
                raise ValueError(f"Unpacked dependency: {kind}/{item.name}")
            ext = Path(item.filepath).suffix.lower()
            if not re.fullmatch(r"\.[a-z0-9]{1,8}", ext):
                ext = ".bin"
            token = hashlib.sha256(item.name.encode()).hexdigest()[:16]
            tiled = kind == "images" and item.source == "TILED"
            path = f"//packed/{kind}/{token}" + (".<UDIM>" if tiled else "") + ext
            if kind == "images":
                item.filepath_raw = path
                for part in parts:
                    part.filepath = path.replace("<UDIM>", str(part.tile_number))
            else:
                item.filepath = path


def fix_canvas(scene):
    old = bpy.data.images.get("Ground wet map_UDIM")
    if old is None:
        return
    new = bpy.data.images["Ground wet map_UDIM.1001.png"]
    paint = scene.tool_settings.image_paint
    if (paint.canvas != old or bpy.data.user_map(subset={old})[old] != {scene}
            or old.users != 1 or len(old.packed_files) != 1
            or {p.tile_number for p in new.packed_files} != set(range(1001, 1007))):
        raise ValueError("Unexpected Rainy Alley paint bindings")
    paint.canvas = new
    if old.users:
        raise ValueError("Still in use: old paint canvas")
    bpy.data.images.remove(old)


def digest(items):
    return hashlib.sha256(repr(sorted(items)).encode()).hexdigest()


def signature(s, edits=None):
    # Exclude the known broken editor-only canvas and paths. Hash all packed bytes.
    packed = []
    for image in bpy.data.images:
        if s.get("pb_scene_id") == "rainy_alley" and image.name == "Ground wet map_UDIM":
            continue
        for f in image.packed_files:
            data = f.packed_file.data
            header = data[:media_header.LIMIT]
            clean = media_header.cleaned(header)
            if clean != header:
                if edits is None:
                    raise ValueError(f"Source metadata remains in {image.name}")
                edits.append([image.name, f.tile_number])
            sha = hashlib.sha256(clean)
            sha.update(memoryview(data)[len(header):])
            packed.append((image.name, image.colorspace_settings.name, f.tile_number,
                           sha.hexdigest()))
    for font in bpy.data.fonts:
        if font.packed_file:
            packed.append((font.name, "font", 0, hashlib.sha256(font.packed_file.data).hexdigest()))
    return dict(
        scene=[s.name, s.camera.name, s.world.name if s.world else None, s.frame_current,
               s['pb_scene_id'], s['pb_scene_version'], s['pb_schema_version']],
        objects=digest((o.name, o.type, o.hide_render, o.data.name if o.data else "",
                        tuple(round(v, 5) for row in o.matrix_world for v in row)) for o in s.objects),
        meshes=digest((m.name, len(m.vertices), len(m.edges), len(m.polygons)) for m in bpy.data.meshes),
        materials=digest((m.name, len(m.node_tree.nodes) if m.node_tree else 0) for m in bpy.data.materials),
        cameras=digest((c.name, c.type, c.lens, c.sensor_width) for c in bpy.data.cameras),
        lights=digest((l.name, l.type, l.energy, tuple(l.color)) for l in bpy.data.lights),
        worlds=digest((w.name, tuple(w.color)) for w in bpy.data.worlds),
        collections=digest((c.name, c.hide_render, len(c.objects)) for c in bpy.data.collections),
        animation=digest((a.name, tuple(a.frame_range), len(a.layers)) for a in bpy.data.actions),
        packed_count=len(packed), packed_hash=digest(packed),
    )


def execute():
    mode, source, target, log = sys.argv[sys.argv.index("--")+1:]
    source, target, log = map(Path, (source, target, log))
    if 'FINISHED' not in bpy.ops.wm.open_mainfile(filepath=str(source), use_scripts=False, load_ui=False):
        raise RuntimeError("Cannot open scene")
    scene = bpy.context.scene
    if len(bpy.data.scenes) != 1 or scene["pb_scene_id"] != source.stem:
        raise ValueError("Invalid scene identity")
    if mode == "verify":
        report = json.loads(log.read_text())
        after = signature(scene)
        differences = [key for key in after if report["before"][key] != after[key]]
        if differences:
            raise ValueError(f"Changed content: {differences}")
        if {t.name: hashlib.sha256(t.as_string().encode()).hexdigest()
                for t in bpy.data.texts} != report["texts"]:
            raise ValueError("Text retention mismatch")
        for t in bpy.data.texts:
            if t.filepath or t.use_module or is_script(t.name, t.as_string()):
                raise ValueError(f"Unexpected text: {t.name}")
        if scene.node_tree and any(n.type == 'OUTPUT_FILE' and not n.mute for n in scene.node_tree.nodes):
            raise ValueError("Active output node")
        for i in bpy.data.images:
            if i.source in ('GENERATED', 'VIEWER'):
                continue
            if i.source == 'TILED' and {t.number for t in i.tiles} != {p.tile_number for p in i.packed_files}:
                raise ValueError(f"Incomplete tile set: {i.name}")
            if not i.packed_files or min(i.size) <= 0 or not i.has_data:
                raise ValueError(f"Unreadable image: {i.name}")
            i.buffers_free()
        bpy.ops.file.report_missing_files()
        print("VERIFIED", source.stem, flush=True)
        return
    if mode != 'sanitize' or target.exists() or source.resolve() == target.resolve():
        raise ValueError("Expected a fresh destination")
    edits = []
    report = dict(before=signature(scene, edits), media_edits=edits, texts={}, scripts=[], notes=[])
    if source.stem == 'rainy_alley':
        fix_canvas(scene)
    clean_texts(report)
    clean_paths(scene)
    # Blender drops unassigned materials on save. Keep the source palette
    # (including the spare glass shaders in School Corridor) in the copy.
    for material in bpy.data.materials:
        if material.users == 0:
            material.use_fake_user = True
    bpy.context.preferences.filepaths.save_version = 0
    bpy.context.preferences.filepaths.use_auto_save_temporary_files = False
    if 'FINISHED' not in bpy.ops.wm.save_as_mainfile(
        filepath=str(target), copy=True, compress=False, relative_remap=False, check_existing=False
    ):
        raise RuntimeError("Could not save release copy")
    log.write_text(json.dumps(report, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    execute()
