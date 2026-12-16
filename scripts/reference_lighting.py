"""Generate an axonometric view of each portrait rig directly from SDK offsets."""
from math import atan2, cos, degrees, hypot, radians, sin
from decimal import Decimal, ROUND_HALF_UP
from html import escape

from physbooth._engine.utils.lighting_presets import PRESET_REGISTRY

NOTES = {
    "three_point": "A front key shapes the face. A weaker fill softens the shadows and a rear spot catches the hair.",
    "rembrandt": "Look for a patch of light below the eye on the shadow side. Its shape depends on the turn of the face.",
    "loop": "The key moves closer to the camera axis. Watch the shorter shadow beside the nose.",
    "split": "A single light from the side divides the face into light and shadow.",
    "broad": "The key lights the cheek turned toward the camera. Compare the width of the lit cheek with Short.",
    "short": "The key crosses to the far cheek. The wider cheek facing the camera falls into shadow.",
    "rim": "Two spots behind the subject trace the hair and shoulders. There is no front light in this rig.",
    "butterfly": "A high central key casts a shadow under the nose. The fill sits below head level.",
    "clamshell": "Two frontal panels share a footprint. The lower one is just above the head pivot and runs at half power.",
    "bottom": "A small light below the face casts upward shadows. Look at the nose and brow.",
}
RIG_SCALE = Decimal("0.85")
COLORS = ("#ffbc78", "#82cce8", "#ceb0fc")


# Fixed oblique view of the SDK's shoulder frame. The head is the origin.
# Use the same scale for all rigs, including the floor grid and drop lines.
AZIMUTH, ELEVATION = radians(-27), radians(17)
HEAD = (200, 211)
PX_PER_METRE = 88
FLOOR = -1.0


def project(x, y, z):
    across = cos(AZIMUTH)*x + sin(AZIMUTH)*y
    away = -sin(AZIMUTH)*x + cos(AZIMUTH)*y
    return (round(HEAD[0] + PX_PER_METRE * across, 1),
            round(HEAD[1] - PX_PER_METRE * (sin(ELEVATION)*away + cos(ELEVATION)*z), 1))


def symbols():
    # Shared SVG artwork, inlined once. Camera and bust are orientation cues.
    grid = []
    for n in range(-9, 10):
        for start, end in [((n/2, -5), (n/2, 5)), ((-5, n/2), (5, n/2))]:
            x, y = project(*start, FLOOR)
            u, v = project(*end, FLOOR)
            grid.append(f'M{x} {y}L{u} {v}')
    return f"""<svg class="rig-symbols" aria-hidden="true" width="0" height="0"><defs>
    <radialGradient id="rig-fade" gradientUnits="userSpaceOnUse" cx="200" cy="287" r="255" gradientTransform="translate(0 132) scale(1 .54)">
      <stop stop-color="#54676d"/><stop offset="1" stop-color="#54676d" stop-opacity="0"/>
    </radialGradient>
    <linearGradient id="rig-stone">
      <stop stop-color="#62767e"/><stop offset=".38" stop-color="#a8bbc1"/><stop offset="1" stop-color="#f4f1e6"/>
    </linearGradient>
    <g id="rig-grid">
      <path d="{''.join(grid)}" stroke="url(#rig-fade)" stroke-width="1"/>
    </g>
    <g id="rig-bust">
      <ellipse cy="84" rx="31" ry="9" fill="#080e11" opacity=".7"/>
      <ellipse cy="83" rx="17" ry="5" fill="#37474e" stroke="#758891"/>
      <path d="M-4 44v39q4 2 8 0V44Z" fill="url(#rig-stone)"/>
      <g transform="scale(.83 .78)">
      <path d="M-9 9v10c0 5-18 4-21 16l-1 8q26 25 60 5l-1-9c-1-10-18-11-18-16V9Z" fill="url(#rig-stone)"/>
      <path d="M-20 30L7 39L22 33L8 42Z" fill="#e4efec" opacity=".5"/>
      </g>
      <path d="M-8 10L10 15V25L-8 17Z" fill="#44565c" opacity=".55"/>
      <path d="M-12 9C-24-14-9-23 3-22Q18-21 17-5L20 2L17 3L15 13Q13 18 5 15L-5 10Z" fill="url(#rig-stone)"/>
      <path d="M5-5L15-6L11-1Z M9 6L16 6L14 8Z M-4 5L-8-3Q-7-7-3-3Z" fill="#647880"/>

    </g>
    <g id="rig-camera" stroke="#ddec79" stroke-width="1.3">
      <path d="M-26-10L-9-20L7-14L-10-3Z" fill="#404e39"/>
      <path d="M-26-10V1L-9 9V-3Z" fill="#303c31"/>
      <path d="M-17-5L-8-11L11-3L0 5Z" fill="#202a24"/>
      <path d="M-17-5V13L0 20V3Z" fill="#475437"/>
      <path d="M0 3L19-9V8L0 20Z" fill="#202a24"/>
      <path d="M-17-5L1-17L19-9L0 3Z" fill="#65734b"/>
      <path d="M4 5L15-2V6L4 13Z" fill="#9aac66"/>
    </g>
    <g id="rig-area" stroke="currentColor" stroke-width="1.25">
      <path d="M-14-6H-6L7-18V18L-6 6H-14Z" fill="#243035"/>
      <path d="M-6-6L7-18V18L-6 6Z" fill="currentColor" opacity=".25"/>
      <path d="M-6-6V6M-6 0H3"/>
      <path d="M7-18L15-12V12L7 18Z" fill="currentColor"/>
    </g>
    <g id="rig-spot" stroke="currentColor" stroke-width="1.4">
      <path d="M-16-7H1L10-12V12L1 7H-16Z" fill="#253039"/>
      <path d="M-10-6V6M-6-6V6M1-7V7"/>
      <ellipse cx="10" rx="4" ry="12" fill="currentColor"/>
    </g>
    </defs></svg>"""


def projection(lights, *, rotation=0):
    cx, cy = HEAD
    camera_x, camera_y = project(0, -3.92, 0)
    positions = []
    output = ['<svg viewBox="0 0 400 350" role="img">',
              '<use href="#rig-grid"/>',
              '<path d="M17 20H61M17 16V24M61 16V24" stroke="#a5b7bf" stroke-width="1"/>'
              '<text x="17" y="40" fill="#a5b7bf" font-size="13">0.5 m grid</text>',
              f'<path d="M{cx} {cy}L{camera_x} {camera_y}" stroke="#ddec79" stroke-dasharray="3 5" opacity=".55"/>']
    fixtures = []
    a = radians(rotation)
    for i, lamp in enumerate(lights):
        x, y, z = (value * float(RIG_SCALE) for value in lamp["offset"])
        # Preset offsets use +Y behind the actor. Group azimuth advances
        # from the front (-Y) towards the rig's right (+X).
        x, y = x * cos(a) - y * sin(a), x * sin(a) + y * cos(a)
        role = lamp["name_suffix"].replace("_", " ").title()
        lateral = f"{abs(x):.2f} m to the subject’s {'right' if x > 0 else 'left'}" if x else "centred"
        depth = f"{abs(y):.2f} m {'behind' if y > 0 else 'in front'}" if y else "level with the shoulders"
        positions.append(f"{i+1}. {role}, {lateral}, {depth}.")
        u, v = project(x, y, z)
        _, base = project(x, y, FLOOR)
        angle = degrees(atan2(cy-v, cx-u))
        distance = hypot(cy-v, cx-u)
        # Keep short projected paths visible, particularly the lower clamshell panel.
        icon_scale = min(1, distance / 49)
        shape = lamp["light_type"].lower()
        color = COLORS[i]
        output.append(
            f'<g stroke="{color}" stroke-width="1.2">'
            f'<path d="M{u} {v}V{base}" stroke-dasharray="3 4" opacity=".65"/>'
            f'<ellipse cx="{u}" cy="{base}" rx="7" ry="2.8" fill="{color}" fill-opacity=".25"/></g>'
            f'<g transform="translate({u} {v}) rotate({angle:.1f})">'
            f'<path d="M8 -7L{distance:.1f} -15V15L8 7Z" fill="{color}" opacity=".15"/>'
            f'<path d="M10 0H{distance:.1f}" stroke="{color}" stroke-width="1.3" opacity=".8"/></g>')
        label_x = u + (29 if u > cx or (v < 54 and u < 132) else -29)
        fixtures.append(
            f'<g><title>{escape(positions[-1])}</title>'
            f'<use href="#rig-{shape}" transform="translate({u} {v}) rotate({angle:.1f}) scale({icon_scale:.2f})" color="{color}"/>'
            f'<circle cx="{label_x}" cy="{v}" r="11" fill="{color}"/>'
            f'<text x="{label_x}" y="{v+4:.1f}" fill="#101618" text-anchor="middle" font-size="13" font-weight="700">{i+1}</text></g>')
    output.insert(1, f'<title>Light positions. {escape(" ".join(positions))}</title>')
    output.extend([f'<use href="#rig-bust" x="{cx}" y="{cy}"/>',
                   f'<use href="#rig-camera" x="{camera_x}" y="{camera_y}"/>',
                   f'<text x="{camera_x}" y="{camera_y+37:.1f}" text-anchor="middle" fill="#ddec79" font-size="13">Camera</text>',
                   *fixtures, '</svg>'])
    return "".join(output)



def spherical_view(azimuth, radius=2.8, elevation=5):
    """Project the example's two requested positions around the chest."""
    def position(angle):
        a, e = radians(angle), radians(elevation)
        # Positive camera azimuth moves towards the actor's left (-X).
        return project(-radius * cos(e) * sin(a), -radius * cos(e) * cos(a),
                       radius * sin(e) - .3)

    cx, cy = project(0, 0, -.3)
    arc = " ".join(f"{x},{y}" for x, y in map(position, range(36)))
    x, y = position(azimuth)
    other_x, other_y = position(35 - azimuth)
    return f"""<svg viewBox="67 142 326 196" role="img">
    <title>Camera at {azimuth}° azimuth, {elevation}° above the chest, {radius} m away</title>
    <use href="#rig-grid"/>
    <use href="#rig-bust" x="{HEAD[0]}" y="{HEAD[1]}"/>
    <polyline points="{arc}" fill="none" stroke="#b4c5ca" stroke-dasharray="4 4"/>
    <circle cx="{other_x}" cy="{other_y}" r="5" fill="#161d20" stroke="#b4c5ca"/>
    <path d="M{x} {y}L{cx} {cy}" stroke="#ddec79" stroke-dasharray="4 3"/>
    <circle cx="{cx}" cy="{cy}" r="4" fill="#ddec79"/>
    <use href="#rig-camera" x="{x}" y="{y}"/>
    <text x="{x}" y="{y+38:.1f}" font-size="15" text-anchor="middle" fill="#ddec79">{azimuth}°</text>
    </svg>"""


def comparison_plot(key, side):
    if key == "lighting/control_light_group":
        lamps = PRESET_REGISTRY["three_point"]["lights"]
        plot = projection(lamps, rotation=0 if side == "before" else 45)
    elif key == "camera/place_spherical":
        plot = spherical_view(0 if side == "before" else 35)
    else:
        return ""
    return f'<div class="rig-plot">{plot}</div>'


def explorer(source, asset_url, program):
    buttons, panels = [], []
    for name, note in NOTES.items():
        title = name.replace("_", " ").title()
        lights = PRESET_REGISTRY[name]["lights"]
        buttons.append(f'<button type="button" aria-pressed="{str(not panels).lower()}">{title}</button>')
        base = f"assets/reference/lighting/apply_lighting_preset/{name}"
        items = []
        for i, lamp in enumerate(lights):
            role = lamp["name_suffix"].replace("_", " ").title()
            height = (Decimal(str(lamp["offset"][2])) * RIG_SCALE).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
            power = lamp["energy_scale"] * 100
            items.append(f'<li style="--lamp:{COLORS[i]}"><b>{i+1}</b>{role}'
                         f'<span>{lamp["light_type"].lower()} · {power:g} W · {height:+.2f} m</span></li>')
        opening, full = program(source, name)
        panels.append(
            f'<div class="rig-panel"{" hidden" if panels else ""}>{opening}'
            '<div class="rig-layout"><figure class="rig-portrait">'
            f'<img loading="lazy" width="600" height="750" src="{asset_url(base+"-small.jpg")}" '
            f'data-full="{asset_url(base+".jpg")}" alt="Portrait under {title} lighting">'
            f'<figcaption>{title} · 145 mm</figcaption></figure>'
            '<div class="rig-plot">'
            f'{projection(lights)}'
            f'<ol>{"".join(items)}</ol></div></div><p>{escape(note)}</p>{full}</div>')
    return ('<div class="rig-demo"><div role="group" aria-label="Lighting preset" class="rig-options">'
            + "".join(buttons) + '</div>' + "".join(panels) + '</div>')
