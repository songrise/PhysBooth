"""Reference scene set, body–lens matrix and seeded action sequences."""

import random
from dataclasses import dataclass
from itertools import product

from physbooth import Equipment
from physbooth.optics import LENSES, PHONE_LENS, RX_LENS
from physbooth.protocol import validate

SCENES = """afterhours_bar american_classroom amusement_park attic_art_studio bakery_cafe
bamboo_grove rainy_bedroom beforeshutter_arena corner_bookstore boutique_street
brutalist_hall cable_car chinese_street school_corridor lakeside_cabin
garden_gate modern_gym hachiko_shibuya hong_kong kyoto_pagoda_street
metro_concourse minimalist_lounge pisa_tower_square rainy_alley record_shop
renaissance_gallery curved_staircase tokyo_church tree_walk victorian_parlor
violet_car westminster_street dutch_windmills yearbook_studio
alpine_village aquarium_gallery clay_tennis_club cloud_gate
dover_white_cliffs dumbo_bridge_view eiffel_tower mediterranean_beach
mirror_gallery moroccan_riad neon_convenience_store orsay_clock
stained_glass_cathedral subway_platform vintage_natatorium vintage_theatre""".split()
F, A, S = "sony_a7", "sony_a6000", "apple_iphone_11"
# Keep a representative indoor/outdoor mix, including the two prior 24 mm regressions.
MATRIX = {
    "generic_zoom": ("brutalist_hall", "brutalist_hall"),
    "ultrawide_16_35_f28": ("american_classroom", "cable_car"),
    "standard_24_70_f28": ("cable_car", "american_classroom"),
    "prime_24_f14": ("amusement_park", "record_shop"),
    "prime_35_f18": ("afterhours_bar", "curved_staircase"),
    "prime_50_f14": ("yearbook_studio", "modern_gym"),
    "prime_85_f14": ("brutalist_hall", "yearbook_studio"),
    "macro_100_f28": ("renaissance_gallery", "brutalist_hall"),
    "prime_135_f18": ("curved_staircase", "renaissance_gallery"),
    "telephoto_70_200_f28": ("modern_gym", "afterhours_bar"),
}
RF_MATRIX = {
    "rf_15_35_f28": ("moroccan_riad", "orsay_clock"),
    "rf_24_70_f28": ("brutalist_hall", "american_classroom"),
    "rf_70_200_f28": ("eiffel_tower", "dumbo_bridge_view"),
    "rf_50_f12": ("afterhours_bar", "yearbook_studio"),
    "rf_85_f12": ("yearbook_studio", "brutalist_hall"),
    "rf_28_70_f2": ("subway_platform", "neon_convenience_store"),
    "generic_zoom": MATRIX["generic_zoom"],
    "macro_100_f28": MATRIX["macro_100_f28"],
}
GF_MATRIX = {
    "gf_23_f4": "orsay_clock",
    "gf_55_f17": "moroccan_riad",
    "gf_80_f17": "yearbook_studio",
    "gf_110_f2": "brutalist_hall",
}
RX_BODY = "sony_rx100_vii"
GF_BODY = "fuji_gfx100s_ii"
RF_BODIES = ("canon_r5", "canon_r7")
INTERCHANGEABLE = (F, A, *RF_BODIES, GF_BODY)
ORACLE_MATRIX = {
    **{lens: scenes[0] for lens, scenes in {**MATRIX, **RF_MATRIX}.items()},
    **GF_MATRIX,
    "oracle": "brutalist_hall",
}
SEQUENCES = [
    ("american_classroom", F, "standard_24_70_f28"),
    ("brutalist_hall", S, PHONE_LENS),
    ("record_shop", A, "prime_24_f14"),
    ("modern_gym", F, "generic_zoom"),
    ("afterhours_bar", A, "ultrawide_16_35_f28"),
    ("curved_staircase", S, PHONE_LENS),
]


@dataclass(frozen=True)
class Case:
    name: str
    scene: str
    body: str
    lens: str
    seed: int
    kind: str

    def kit(self):
        if self.kind == "actions":
            return Equipment(
                camera=self.body,
                lens=self.lens,
                filters="all",
                lights=[dict(id="key", type="area")],
            )
        return Equipment(camera=self.body, lens=self.lens)


def cases(group="all", seed=617):
    out = {}

    def base(s):
        out["base_" + s] = Case("base_" + s, s, F, "generic_zoom", seed, "baseline")

    if group in ("all", "baseline"):
        for s in SCENES:
            base(s)
    if group in ("all", "matrix"):
        base("brutalist_hall")  # shared control for the generic full-frame lens
        pairs = [
            (s, b, lens)
            for lens, sc in MATRIX.items()
            for b, s in zip((F, A), sc)
            if (b, lens) != (F, "generic_zoom")
        ]
        pairs.extend(
            (s, S, PHONE_LENS)
            for s in ("yearbook_studio", "record_shop", "american_classroom")
        )
        pairs.extend((s, b, lens) for lens, scenes in RF_MATRIX.items()
                     for b, s in zip(RF_BODIES, scenes, strict=True))
        pairs.extend((scene, GF_BODY, lens) for lens, scene in GF_MATRIX.items())
        pairs.append(("dumbo_bridge_view", RX_BODY, RX_LENS))
        pairs.extend(("brutalist_hall", body, "oracle") for body in INTERCHANGEABLE)
        pairs.extend((scene, "oracle", lens) for lens, scene in ORACLE_MATRIX.items())
        for i, (s, b, lens) in enumerate(pairs, 1):
            n = f"mix_{i:02}_{s}"
            out[n] = Case(n, s, b, lens, seed, "matrix")
    if group in ("all", "actions"):
        for i, (s, b, lens) in enumerate(SEQUENCES, 1):
            n = f"seq_{i:02}_{s}"
            out[n] = Case(n, s, b, lens, seed + i, "actions")
    return list(out.values())


def expected_profiles():
    from physbooth.equipment import PROFILES
    choices = {F: MATRIX, A: MATRIX, S: (PHONE_LENS,), GF_BODY: GF_MATRIX, RX_BODY: (RX_LENS,),
               **dict.fromkeys(RF_BODIES, RF_MATRIX), "oracle": ORACLE_MATRIX}
    for body in INTERCHANGEABLE:
        choices[body] = (*choices[body], "oracle")
    return {(body, lens): lens in choices[body] for body, lens in product(PROFILES, LENSES)}


def profiles():
    from physbooth._engine.camera_sensor import capture_settings

    rows = []
    for (b, lens), expected in expected_profiles().items():
        try:
            k = Equipment(camera=b, lens=lens).resolve(b)
            cfg = capture_settings(k["settings"])
            valid = cfg["lens"]["profile"] == lens and "min_focus_m" not in str(
                k["camera"]
            )
            accepted = True
        except ValueError:
            valid = True
            accepted = False
        rows.append(
            dict(body=b, lens=lens, expected=expected, accepted=accepted, valid=valid)
        )
    return rows


def action(name, **params):
    return dict(action=name, params=params)


def batches(rec):
    """Shuffle compatible actions; keep mode, equipment and motion preconditions ordered."""
    r = random.Random(rec["seed"])
    choose = r.choice
    cap = rec["cap"]
    a = action
    start = [
        a("set_iso", iso=choose([200, 400, 800])),
        a("set_shutter_speed", speed=choose(["1/30", "1/60", "1/125"])),
        a("set_white_balance", kelvin=r.randrange(3600, 6900, 100)),
        a("set_focus_distance", distance_m=choose([0.05, 1.5, 2.8, 4.2])),
    ]
    if cap["adjustable_aperture"]:
        start.append(a("set_aperture", f_stop=choose([2.8, 4.0, 5.6])))
    r.shuffle(start)
    yield [a("set_camera_mode", mode="M"), *start]
    movement = [
        a("set_pose", pose={"yaw_deg": choose([-24, -12, 12, 24])}),
        a(choose(["truck", "dolly", "pedestal"]), distance=choose([0.06, -0.08, 0.12])),
        a("pan", degree=r.randint(1, 4), direction=choose(["left", "right"])),
    ]
    if cap["adjustable_focal_length"]:
        low, high = cap["focal_length_mm"]
        f = rec["frames"]["reset"]["camera"]["focal_length_mm"]
        target = round(max(low, min(high, f * choose([1.11, 0.92]))), 3)
        if abs(target - f) < 0.001:
            target = round(low + 0.6 * (high - low), 3)
        movement.append(a("zoom", focal_length=target))
    r.shuffle(movement)
    yield movement
    effects = [
        a("focus_uv", uv_point=[r.uniform(0.32, 0.68), r.uniform(0.4, 0.66)]),
        a("set_nd_filter", stops=r.randint(1, 3)),
        a(
            "set_diffusion_filter",
            kind=choose(["black_mist", "white_mist"]),
            strength=choose(["1/4", "1/8"]),
        ),
        a(
            "set_light",
            device_id="key",
            light_type="AREA",
            energy=r.randint(10, 45),
            distance=r.uniform(1.0, 1.6),
            azimuth=choose([-35, 25, 40]),
            elevation=25,
            size=0.4,
            color_temperature=r.randint(3500, 6400),
        ),
    ]
    r.shuffle(effects)
    yield effects
    flash = [
        a(
            "set_camera_flash",
            enabled=True,
            sync=choose(["front", "rear"]),
            ttl_enabled=bool(r.getrandbits(1)),
            output_level=choose(["1/32", "1/16"]),
        ),
        a("set_auto_focus", enabled=True),
        a("set_white_balance", mode="auto"),
        a("set_nd_filter", stops=0),
        a("set_diffusion_filter", kind="off"),
        a("remove_lighting_device", device_id="key"),
    ]
    motion = dict(enabled=True, roll_delta_deg=choose([-6, 3, 5]))
    if cap["adjustable_focal_length"] and rec["body"] != S:
        motion["zoom_delta_mm"] = 1 if target > low + 1 else -1
    flash.append(a("set_exposure_motion", **motion))
    r.shuffle(flash)
    yield flash


def exercise(env, rec, save, capture):
    p = env.planner
    rec["steps"] = []
    for idx, batch in enumerate(batches(rec), 1):
        validate(batch, p.action_schemas())
        entry = dict(actions=batch)
        rec["steps"].append(entry)
        save()
        obs = p.step(batch)
        entry.update(results=obs.results)
        capture(f"step{idx}", obs)
        if idx == 1:
            checkpoint = p.save_state()
    p.restore_state(checkpoint)
    p.release_state(checkpoint)
