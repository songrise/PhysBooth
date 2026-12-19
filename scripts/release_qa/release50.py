"""Explicit release roster. The expansion assets stay in their own library."""

from physbooth import SceneCatalog

from .cases import SCENES

OFFICIAL = SCENES
PILOT = ["yearbook_studio", "moroccan_riad", "record_shop"]
G9 = [
    "yearbook_studio",
    "afterhours_bar",
    "attic_art_studio",
    "curved_staircase",
    "moroccan_riad",
    "vintage_natatorium",
    "mirror_gallery",
    "dumbo_bridge_view",
]


def combinations():
    """Fail early if a binding, file or required starting view is missing."""
    rows = []
    for name in OFFICIAL:
        catalog = SceneCatalog()
        info = catalog.validate(name)
        if not info.cameras_indexed:
            raise ValueError(f"Missing manifest for {name}")
        for view in info.initial_viewports:
            for light in info.lighting_conditions or [None]:
                rows.append(
                    (
                        name,
                        view,
                        light,
                        view == info.default_initial_viewport
                        and light == info.default_lighting,
                    )
                )
    if (
        len(set(OFFICIAL)),
        len({r[:2] for r in rows}),
        len(rows),
        sum(r[-1] for r in rows),
    ) != (50, 66, 82, 50):
        raise ValueError("Unexpected release roster, viewport or lighting coverage")
    return rows
