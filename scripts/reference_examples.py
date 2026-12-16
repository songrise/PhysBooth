"""Shared session settings for the published SDK comparisons. No Blender import."""
from textwrap import indent

PIANO = dict(scene="record_shop", initial_viewport="piano_corner",
             lighting_condition="night", actor="XBot", initial_placement="standing")
PORTRAIT = dict(scene="amusement_park", lighting_condition="night",
                actor="lexy_cardigan_oot_sleek_bob",
                equipment={"filters": ["white_mist"], "lights": [{"id": "key", "type": "area"}]})
STREET = dict(scene="hong_kong", lighting_condition="night", actor=None, motion_blur=True)
CLASSROOM = dict(scene="american_classroom", lighting_condition="day", actor=None)

G9 = dict(actor=PORTRAIT["actor"], initial_placement="standing")
WINDOW = dict(scene="record_shop", lighting_condition="day", **G9)

# Keys match docs/examples/<group>/<action>.py and the corresponding JPG pairs.
COMPARISONS = {
    "lighting/set_light_size": (dict(scene="studio", **G9), "15 cm source", "1.5 m source"),
    "lighting/set_reflector": (dict(scene="studio", **G9), "No reflector", "White reflector"),
    "lighting/set_black_flag": (dict(scene="studio", **G9), "Reflected fill", "Black flag"),
    "actor/set_pose": (PIANO, "Standing", "Playing the piano"),
    "camera/focus_uv": (dict(scene="record_shop", lighting_condition="day", actor=None),
                        "Headphones · 0.69 m", "Piano · 9.10 m"),
    "camera/set_ae_lock": (CLASSROOM, "Window exposure locked", "Meter again"),
    "camera/set_nd_filter": (dict(STREET, lighting_condition="day", equipment={"filters": ["nd"]}),
                             "Clear lens · 6.8 ms", "5-stop ND · 242 ms"),
    "camera/orbit": (dict(scene="japanese", lighting_condition="day", **G9), "Starting view", "30° right"),
    "camera/set_aperture": (WINDOW, "f/1.4", "f/8"),
    "camera/camera_meter_human": (WINDOW, "Matrix metering", "Meter the head"),
    "actor/set_subject_gaze_to_camera": (dict(scene="studio", **G9), "Initial gaze", "Gaze at camera"),
    "camera/set_camera_flash": (dict(scene="hong_kong", lighting_condition="night", **G9),
                                "Ambient only", "Flash · 1/16"),
    "lighting/set_light": (PIANO, "Ambient light", "35 W key light"),
    "camera/set_shutter_speed": (STREET, "1/125 s · ISO 3200", "1/4 s · ISO 100"),
    "camera/set_diffusion_filter": (
        PORTRAIT, "Bare lens", "White mist · 1"),
    "camera/set_white_balance": (CLASSROOM, "3500 K", "7500 K"),
}


def session_options(key):
    if key == PRESETS_KEY:
        return PRESET_OPTIONS
    scene, _, _ = COMPARISONS[key]
    close_up = key in {"lighting/set_light_size", "lighting/set_reflector", "lighting/set_black_flag"}
    return dict(**scene, width=1440 if close_up else 720, seed=42, device="gpu", preview_preset="draft",
                final_preset="high", final_samples=128 if close_up else 96,
                simulation={"noise": False, "handheld_blur": False})


def runnable(key, snippet):
    # Keep local asset identifiers out of the public copyable program.
    settings = session_options(key).copy()
    if settings.get("actor") == G9["actor"]:
        settings["actor"] = "your_g9_actor"
    options = "".join(f"    {k}={v!r},\n" for k, v in settings.items())
    saves = ('    portrait.image.save("portrait.jpg")' if key == PRESETS_KEY else
             '    before.image.save("before.jpg")\n    after.image.save("after.jpg")')
    return (
        "from physbooth import PhysBooth\n\n"
        f"with PhysBooth(\n{options}) as env:\n"
        "    env.reset()\n" + indent(snippet, "    ") +
        "\n" + saves
    )


PRESETS_KEY = "lighting/apply_lighting_preset"
PRESET_OPTIONS = dict(scene="amusement_park", lighting_condition="night", actor=G9["actor"],
                      width=1440, device="gpu", seed=42, preview_preset="draft",
                      final_preset="high", final_samples=128,
                      simulation={"noise": False, "handheld_blur": False})


def preset_snippet(source, name):
    """Keep the displayed action and offline render on the same settings."""
    return source.replace('"three_point"', f'"{name}"')
