"""Build the planner index from the same SDK contracts as the action chapters."""
from html import escape

from reference_catalog import action_contracts
from physbooth.permissions import LIGHT_FIELDS

# Only the reading order and short photography descriptions are editorial.
SECTIONS = {
    "Movement": {
        "pan": "Turn left or right in place.",
        "tilt": "Aim the camera up or down.",
        "roll": "Rotate the frame around the lens axis.",
        "truck": "Slide the camera sideways.",
        "dolly": "Move forward or backward without zooming.",
        "pedestal": "Raise or lower the camera.",
        "zoom": "Change focal length from a fixed viewpoint.",
        "dolly_zoom": "Move and zoom together to keep the subject the same size.",
        "orbit": "Move around a body landmark while holding its framing.",
        "place_spherical": "Position the camera around a pivot using distance and angles.",
    },
    "Composition": {
        "look_at_body_part": "Aim to place a body landmark at a chosen image point.",
        "rule_of_thirds": "Frame a landmark at a thirds grid intersection.",
    },
    "Focus": {
        "set_auto_focus": "Switch between continuous tracking and manual focus.",
        "set_focus_distance": "Hold focus at a fixed distance.",
        "focus_uv": "Focus once on a point in the frame.",
    },
    "Exposure": {
        "set_camera_mode": "Choose which exposure settings the camera controls.",
        "set_aperture": "Change the f-number to control light and depth of field.",
        "set_shutter_speed": "Set the exposure time to freeze or blur movement.",
        "set_iso": "Set the sensor readout gain.",
        "adjust_exposure_compensation": "Bias automatic exposure in stops.",
        "set_camera_flash": "Control flash power, curtain sync or TTL metering.",
        "set_exposure_motion": "Zoom or rotate the camera while the shutter is open.",
    },
    "Metering": {
        "set_ae_lock": "Hold or release the automatic exposure reading.",
        "camera_meter_spot": "Meter a small area and lock the exposure.",
        "camera_meter_matrix": "Meter the whole frame and lock the exposure.",
        "camera_meter_human": "Measure light on a body landmark and optionally adjust exposure.",
        "camera_meter_uv": "Measure light at an image point and optionally adjust or lock exposure.",
    },
    "Filters and color": {
        "set_nd_filter": "Reduce incoming light with a neutral density filter.",
        "set_diffusion_filter": "Soften bright highlights with lens diffusion.",
        "set_white_balance": "Set a color temperature or use automatic white balance.",
    },
    "Subject": {
        "set_pose": "Place, turn or pose the subject.",
        "apply_pose_preset": "Place the actor in a saved pose and optionally replace the props.",
        "set_props": "Replace or clear the props attached to the actor or scene.",
        "set_subject_gaze_to_camera": "Direct the eyes toward the lens. Requires Genesis 9 (G9).",
    },
    "Portable lights and modifiers": {
        "apply_lighting_preset": "Arrange a lighting setup around the subject.",
        "control_light_group": "Adjust the deployed lights together.",
        "set_light": "Add a light or edit an existing one by ID.",
        "set_reflector": "Bounce light onto the subject with a reflector.",
        "set_black_flag": "Block unwanted light with a black flag.",
        "remove_lighting_device": "Remove a deployed light or modifier by ID.",
    },
}


def permissions(info):
    """Separate mandatory action gates from field and state restrictions."""
    name = info["title"]
    required = info["requires"]
    fields = info["schema"]["properties"]

    def links(keys):
        return " ".join(f'<a href="#ref-task/{k}">{k}</a>' for k in keys)

    parts = [links(required)] if required else []
    if name in ("camera_meter_uv", "camera_meter_human"):
        parts += ['<a href="#ref-task/observation-policy">Metering readout</a>',
                  '<small>To adjust exposure</small>', links(["exposure.metering"])]
    elif name in ("set_camera_flash", "set_exposure_motion", "set_pose"):
        if name == "set_exposure_motion":
            keys = ["motion." + k.split("_")[0] for k in fields if k != "enabled"]
        elif name == "set_camera_flash":
            keys = ["flash.power", "flash.sync", "flash.ttl"]
        else:
            keys = ["actor.placement", "actor.pose", "actor.hands", "actor.gaze"]
        parts += ["<small>By parameter</small>", links(keys)]
    elif name in ("set_light", "set_reflector", "set_black_flag", "control_light_group"):
        keys = ["lighting." + k for k, params in LIGHT_FIELDS.items()
                if fields.keys() & set(params.split()) and "lighting." + k not in required]
        parts += ["<small>By parameter</small>", links(keys)]
        if name != "control_light_group":
            parts.append("<small>New devices need deployment and placement.</small>")
    if not parts:
        raise ValueError(f"Review conditional permissions for {name}")
    return " ".join(parts)


def action_space(published):
    entries = {info["title"]: (key, info) for key, info in action_contracts()}
    names = [name for group in SECTIONS.values() for name in group]
    if len(set(names)) != len(names) or set(names) != entries.keys():
        raise ValueError("Review Action space sections against the SDK actions")
    bodies = []
    for heading, actions in SECTIONS.items():
        domain, = {entries[name][0].split("/")[0].title() for name in actions}
        rows = []
        for name, summary in actions.items():
            key, info = entries[name]
            if key not in published:
                continue
            page = "ref-" + key.replace("/", "-").replace("_", "-")
            params = " ".join(
                f'<a href="#{page}/{field}">{field}</a>' for field in info["schema"]["properties"]
            ) or '<span aria-label="No parameters">—</span>'
            rows.append(
                f'<tr id="api/{name}"><th scope="row"><a href="#{page}">{name}</a></th>'
                f'<td class="args">{params}</td><td>{escape(summary)}</td>'
                f'<td class="permissions">{permissions(info)}</td></tr>'
            )
        if rows:
            bodies.append(f'<tbody data-domain="{domain}"><tr><th scope="rowgroup" colspan="4">'
                          f'{domain} · {heading}</th></tr>\n' + "\n".join(rows) + "</tbody>")
    return """<section id="api" data-nav="ref-session" hidden class="page">
<h1>Action space</h1>
<p>Browse the planner’s JSON actions and their <a href="#ref-task/permission-fields">task permissions</a>.
After reset, check <a href="#ref-observation-action-schemas"><code>env.planner.action_schemas()</code></a>
for the actions and fields available with the current task, scene, actor and equipment.</p>
<div class="action-tools">
<div class="segments" role="group" aria-label="Filter by action group">
<button aria-pressed="true">All</button><button aria-pressed="false">Camera</button>
<button aria-pressed="false">Actor</button><button aria-pressed="false">Lighting</button>
</div>
<input id="action-find" type="search" placeholder="Search actions, parameters or permissions" aria-label="Search actions, parameters or permissions">
<span id="action-count" role="status"></span>
</div>
<table id="action-list" aria-label="Planner actions">
<thead><tr><th scope="col">Action</th><th scope="col">Parameters</th><th scope="col">Description</th><th scope="col">Required permissions</th></tr></thead>
""" + "\n".join(bodies) + """
</table>
<p id="no-actions" hidden>No matching actions. <button>Clear filters</button></p>
</section>"""
