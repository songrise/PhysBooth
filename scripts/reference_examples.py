"""Shared session settings for the published SDK comparisons. No Blender import."""
from textwrap import indent

PIANO = dict(scene="record_shop", initial_viewport="piano_corner",
             lighting_condition="night", actor="XBot", initial_placement="standing")
PORTRAIT = dict(scene="neon_convenience_store",
                actor="lexy_cardigan_oot_sleek_bob",
                equipment={"filters": ["white_mist"], "lights": [{"id": "key", "type": "area"}]})
STREET = dict(scene="hong_kong", lighting_condition="night", actor=None, motion_blur=True)

G9 = dict(actor=PORTRAIT["actor"], initial_placement="standing")
LANE = dict(scene="kyoto_pagoda_street", lighting_condition="day", **G9)
WINDOW = dict(scene="record_shop", lighting_condition="day", **G9)

# Keys match docs/examples/<group>/<action>.py and the corresponding JPG pairs.
COMPARISONS = {
    "checkpoints/save_state": (dict(scene="record_shop", lighting_condition="day", actor=None),
                               "From start · 20° left", "From start · 20° right"),
    "camera/dolly_zoom": (dict(scene="dumbo_bridge_view", **G9), "76 mm", "32 mm · moved closer"),
    "camera/rule_of_thirds": (LANE, "Centred", "Upper left"),
    "camera/place_spherical": (LANE, "Front · 0°", "Subject’s left · 35°"),
    "camera/camera_meter_spot": (WINDOW, "Matrix · whole frame", "Spot · face"),
    "camera/set_iso": (dict(scene="record_shop", lighting_condition="night", actor=None),
                       "ISO 100 · 1/4 s", "ISO 6400 · 1/250 s"),
    "lighting/control_light_group": (dict(scene="studio", **G9), "Three-point lighting", "Group rotated +45°"),
    "lighting/set_light_size": (dict(scene="studio", **G9), "15 cm source", "1.5 m source"),
    "lighting/set_reflector": (dict(scene="studio", **G9), "No reflector", "White reflector"),
    "lighting/set_black_flag": (dict(scene="studio", **G9), "Reflected fill", "Black flag"),
    "actor/set_pose": (dict(shot=("record_shop", "piano_recital"), lighting_condition="night",
                            initial_pose=None, initial_placement="standing"),
                       "Standing", "Playing the piano"),
    "camera/focus_uv": (dict(scene="record_shop", lighting_condition="day", actor=None),
                        "Headphones · 0.69 m", "Piano · 9.10 m"),
    "camera/set_ae_lock": (dict(scene="stained_glass_cathedral", actor=None),
                           "Window exposure locked", "Meter again"),
    "camera/set_nd_filter": (dict(scene="westminster_street", actor=None, motion_blur=True,
                                  equipment={"filters": ["nd"]}),
                             "No filter · 1/125 s", "5-stop ND · 1/4 s"),
    "camera/orbit": (LANE, "Starting view", "30° right"),
    "camera/set_aperture": (WINDOW, "f/1.4", "f/8"),
    "camera/camera_meter_human": (dict(scene="orsay_clock", **G9), "Matrix metering", "Meter the head"),
    "actor/set_subject_gaze_to_camera": (dict(scene="studio", **G9), "Initial gaze", "Gaze at camera"),
    "camera/set_exposure_motion": (dict(scene="boutique_street", lighting_condition="night", **G9),
                                   "Flash off", "Rear sync · 1/16"),
    "camera/set_camera_flash": (dict(STREET, **G9),
                                "Ambient only", "Fill flash · 1/32"),
    "lighting/set_light": (PIANO, "Ambient light", "35 W key light"),
    "camera/set_shutter_speed": (dict(scene="subway_platform", actor=None, motion_blur=True),
                                 "1/125 s · ISO 3200", "1/4 s · ISO 100"),
    "camera/set_diffusion_filter": (
        PORTRAIT, "Bare lens", "White mist · 1"),
    "camera/set_white_balance": (dict(scene="moroccan_riad", lighting_condition="night", actor=None), "3500 K", "7500 K"),
}


VIEWFINDER_KEY = "camera/viewfinder"


def session_options(key):
    if key == VIEWFINDER_KEY:
        return dict(LANE, actor="ariel_floral_pixie", width=1920, seed=42, device="gpu",
                    preview_preset="draft", final_preset="high", final_samples=160,
                    simulation={"noise": False, "handheld_blur": False})
    if key == PRESETS_KEY:
        return PRESET_OPTIONS
    scene, _, _ = COMPARISONS[key]
    close_up = key in {
        "lighting/control_light_group", "lighting/set_light_size",
        "lighting/set_reflector", "lighting/set_black_flag",
    }
    width = 1440 if close_up else 720
    if key.startswith("camera/"):
        width = 1600
    return dict(**scene, width=width, seed=42, device="gpu", preview_preset="draft",
                final_preset="high", final_samples=128 if width > 1000 else 96,
                simulation={"noise": key == "camera/set_iso", "handheld_blur": False})


def runnable(key, snippet):
    # Keep local asset identifiers out of the public copyable program.
    settings = session_options(key).copy()
    if settings.get("actor") == G9["actor"] or key == VIEWFINDER_KEY:
        settings["actor"] = "your_g9_actor"
    imports = "from physbooth import PhysBooth"
    start = "with PhysBooth("
    if "shot" in settings:
        scene, name = settings.pop("shot")
        imports += ", SceneCatalog"
        start = (f'shot = SceneCatalog().shot_presets("{scene}")["{name}"]\n'
                 "with PhysBooth.from_preset(shot,")
    options = "".join(f"    {k}={v!r},\n" for k, v in settings.items())
    saves = ('    portrait.image.save("portrait.jpg")' if key in (PRESETS_KEY, VIEWFINDER_KEY) else
             '    before.image.save("before.jpg")\n    after.image.save("after.jpg")')
    return (
        f"{imports}\n\n{start}\n{options}) as env:\n"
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
