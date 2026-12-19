"""Run the curated docs examples and save their SDK captures as web JPEGs."""
import argparse
from pathlib import Path
import runpy

from PIL import Image
import sys

from website_path import SITE
from reference_examples import COMPARISONS, PRESETS_KEY, VIEWFINDER_KEY, preset_snippet, session_options

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from physbooth import PhysBooth, SceneCatalog
from physbooth._engine.utils.lighting_presets import PRESET_REGISTRY


def save_capture(image, path):
    path.parent.mkdir(parents=True, exist_ok=True)
    large = image.width > 1000
    image.save(path, quality=94 if large else 91, optimize=True)
    if large:
        thumb = image.copy()
        thumb.thumbnail((720 if path.parent.name == "camera" else 600, 750), Image.Resampling.LANCZOS)
        thumb.save(path.with_name(path.stem + "-small.jpg"), quality=90, optimize=True)


def render_presets(env, output):
    source = (ROOT / f"docs/examples/{PRESETS_KEY}.py").read_text()
    setup, action = source.split("# Preset\n")
    scope = {"env": env}
    exec(setup, scope)
    for name in PRESET_REGISTRY:
        print("Lighting preset", name, flush=True)
        exec(preset_snippet(action, name), scope)
        save_capture(scope["portrait"].image, output / PRESETS_KEY / f"{name}.jpg")


def render(key, output):
    print("Rendering", key, flush=True)
    settings = session_options(key)
    if "shot" in settings:
        scene, name = settings.pop("shot")
        shot = SceneCatalog().shot_presets(scene)[name]
        session = PhysBooth.from_preset(shot, **settings)
    else:
        session = PhysBooth(**settings)
    with session as env:
        env.reset()
        if key == PRESETS_KEY:
            return render_presets(env, output)
        frames = runpy.run_path(str(ROOT / f"docs/examples/{key}.py"), init_globals={"env": env})
    if key == VIEWFINDER_KEY:
        captures = [(key, frames["portrait"])]
    else:
        before, after = frames["before"], frames["after"]
        if before.image.size != after.image.size or before.image.tobytes() == after.image.tobytes():
            raise ValueError(f"Check the two images for {key}")
        captures = [(f"{key}-before", before), (f"{key}-after", after)]
    for name, frame in captures:
        path = output / f"{name}.jpg"
        save_capture(frame.image, path)
        print(path.name, frame.image.size, {k: frame.camera.get(k) for k in
              ("focal_length_mm", "f_stop", "iso", "shutter_seconds", "white_balance",
               "nd_stops", "flash", "diffusion_filter", "focus_mode", "focus_distance", "ael_active", "focal_length_exposure_mm")}, flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("chapters", nargs="*", help="Group/action keys. Omit to render all.")
    parser.add_argument("--output", type=Path, default=SITE / "assets/reference")
    args = parser.parse_args()
    keys = [*COMPARISONS, PRESETS_KEY, VIEWFINDER_KEY]
    unknown = set(args.chapters) - set(keys)
    if unknown:
        parser.error(f"Unknown comparisons: {sorted(unknown)}")
    for key in args.chapters or keys:
        render(key, args.output)
