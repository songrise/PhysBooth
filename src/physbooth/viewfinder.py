"""PhysBooth compact viewfinder, adapted from the original A3Pose display.

The six original icon paths are packaged as antialiased alpha masks. Only
public camera fields are read. Neither the RGB input nor its metadata changes.
"""

import math
import re
from functools import lru_cache
from pathlib import Path

from PIL import Image

from .optics import PHONE_LENS, phone_ratio
from .white_balance import NEUTRAL_K

_ANTIALIAS_SCALE = 4


@lru_cache(maxsize=64)
def _mask(name, size):
    with Image.open(Path(__file__).with_name("icons") / (name + ".png")) as icon:
        return icon.resize((size, size), Image.Resampling.LANCZOS)


def _paste_icon(canvas, name, x, y, size, color):
    x, y = round(x), round(y)
    canvas.paste(color, (x, y, x + size, y + size), _mask(name, size))


def _numeric(value):
    return (
        isinstance(value, (int, float))
        and not isinstance(value, bool)
        and math.isfinite(value)
    )


def shutter_label(seconds):
    if not _numeric(seconds) or seconds <= 0:
        return "—"
    if seconds <= 0.1:
        return f"1/{1 / seconds:.0f} s"
    return f"{seconds:.2g} s"


def _meter_method(state):
    if "metering_method" in state:
        return state["metering_method"]
    if state.get("ael_enabled") and state.get("camera_mode") != "M":
        return None  # Old configured defaults are not evidence of a locked meter.
    return {"center": "spot", "spot": "spot", "matrix": "matrix"}.get(
        state.get("auto_metering_mode")
    )


def readout_labels(state):
    """Format actual values, retaining unknown fields instead of defaults."""
    fstop, iso = state.get("f_stop"), state.get("iso")
    focal, ev = state.get("focal_length_mm"), state.get("exposure_compensation_ev")
    ael = state.get("ael_enabled")
    if state.get("camera_mode") == "M":
        ael = None
    focus = state.get("focus_mode")
    ev_label = f"{ev:+.1f}" if _numeric(ev) else "—"
    if ev_label in {"+0.0", "-0.0"}:
        ev_label = ""
    focus_label = focus if focus in {"AF-C", "MF"} else "FOCUS —"
    metering = _meter_method(state)
    flash = state.get("camera_flash") or {}
    flash_label = (
        "FLASH " + {"front": "F", "rear": "R"}.get(flash.get("sync"), "—")
        if flash.get("available") and flash.get("enabled")
        else ""
    )
    focal_interval = state.get("focal_length_exposure_mm")
    lens_label = f"{focal:g} mm" if _numeric(focal) else "LENS —"
    if state.get("lens_profile") == PHONE_LENS and _numeric(focal):
        lens_label = f"{phone_ratio(focal):.3g}× ({focal:g} mm)"
    if (
        isinstance(focal_interval, (list, tuple))
        and len(focal_interval) == 2
        and all(_numeric(value) and value > 0 for value in focal_interval)
        and not math.isclose(*focal_interval, rel_tol=1e-6, abs_tol=1e-5)
    ):
        separator = "→"
        lens_label = f"{focal_interval[0]:.3g}{separator}{focal_interval[1]:.3g} mm"
    return dict(
        flash=flash_label,
        mode=state.get("camera_mode") or "—",
        shutter=shutter_label(state.get("shutter_seconds")),
        aperture=f"f/{fstop:.3g}" if _numeric(fstop) and fstop > 0 else "f/—",
        iso=f"{iso:g}" if _numeric(iso) else "—",
        lens=lens_label,
        ev=ev_label,
        ael=""
        if state.get("camera_mode") == "M"
        else "AEL ON"
        if ael is True
        else "AEL OFF"
        if ael is False
        else "AEL —",
        focus=focus_label,
        meter="METER " + {"spot": "SPOT", "matrix": "MULTI"}[metering]
        if metering in {"spot", "matrix"}
        else "AE METER —",
    )


@lru_cache(maxsize=96)
def _font(size, bold=False):
    from PIL import ImageFont

    name = "DejaVuSans-Bold.ttf" if bold else "DejaVuSans.ttf"
    try:
        return ImageFont.truetype(name, size)
    except OSError:
        try:
            return ImageFont.load_default(size=size)
        except TypeError:
            return ImageFont.load_default()


def _status_text_runs(value, font):
    """Keep EV unit labels subordinate to the exposure numbers."""
    unit_font = None
    for part in re.split(r"(\bEV\b)", value):
        if not part:
            continue
        if part == "EV":
            if unit_font is None:
                unit_font = _font(max(1, round(getattr(font, "size", 12) * 0.7)))
            yield part, unit_font
        else:
            yield part, font


def _status_text_width(draw, value, font):
    return sum(
        draw.textlength(part, font=run_font)
        for part, run_font in _status_text_runs(value, font)
    )


def _draw_status_text(draw, position, value, *, font, fill, anchor="lm"):
    if not re.search(r"\bEV\b", value):
        draw.text(position, value, font=font, fill=fill, anchor=anchor)
        return
    x, y = position
    ascent, descent = font.getmetrics()
    baseline = y + ((ascent - descent) / 2 if anchor == "lm" else ascent)
    for part, run_font in _status_text_runs(value, font):
        draw.text((x, baseline), part, font=run_font, fill=fill, anchor="ls")
        x += draw.textlength(part, font=run_font)


def flash_meter_labels(camera_state):
    """Capture-specific estimates; historical missing preflash is never zero."""
    if not (camera_state.get("camera_flash") or {}).get("enabled"):
        return None
    meter = camera_state.get("flash_metering") or {}
    if meter.get("available") is False and meter.get("fallback_reason"):
        return "AMB —", "TOTAL —"
    ambient = (
        meter.get("ambient_deviation_ev")
        if meter.get("available")
        else camera_state.get("meter_deviation_ev")
    )
    if not _numeric(ambient):
        error = camera_state.get("exposure_error_ev")
        ambient = -error if _numeric(error) else None
    total = meter.get("total_deviation_ev") if meter.get("available") else None

    def label(name, value):
        return (
            name
            + " "
            + (
                f"{0.0 if abs(value) < 0.05 else value:+.1f} EV"
                if _numeric(value)
                else "—"
            )
        )

    return label("AMB", ambient), label("TOTAL", total)


def _draw_flash_indicator(canvas, x, middle, size, sync, font_size, color):
    """Classic flash bolt with an attached subscript sync letter."""
    from PIL import ImageDraw

    _paste_icon(canvas, "flash", x, middle - size / 2, size, color)
    ImageDraw.Draw(canvas).text(
        (x + size, middle + size * 0.28),
        sync,
        font=_font(font_size),
        fill=color,
        anchor="lm",
    )


def _draw_compact(canvas, scale, camera_state, *, measure_only=False):
    """Draw one supersampled row, using icon lock, flash and metering symbols."""
    from PIL import ImageDraw

    draw = ImageDraw.Draw(canvas)
    width, header = canvas.size
    aa = _ANTIALIAS_SCALE
    labels = readout_labels(camera_state)
    meter = _meter_method(camera_state)
    ael = camera_state.get("ael_enabled")
    if camera_state.get("camera_mode") == "M":
        ael = None
    items = [
        ("mode", labels["mode"]),
        ("shutter", labels["shutter"]),
        ("aperture", labels["aperture"]),
        ("iso", "ISO " + labels["iso"]),
        ("lens", labels["lens"]),
    ]
    wb = camera_state.get("white_balance") or {}
    if wb.get("mode") == "auto":
        items.append(("wb", "AWB"))
    elif wb.get("kelvin") and wb["kelvin"] != NEUTRAL_K:
        items.append(("wb", f"{wb['kelvin']}K"))
    if camera_state.get("nd_stops"):
        items.append(("nd", f"ND{camera_state['nd_stops']}"))
    mist = camera_state.get("diffusion_filter")
    if mist:
        label = "BM" if mist["kind"] == "black_mist" else "WM"
        items.append(("mist", label + " " + mist["strength"]))
    if labels["ev"]:
        items.append(("ev", labels["ev"]))
    if labels["ael"]:
        items.append(("ael", "AEL" if isinstance(ael, bool) else labels["ael"]))
    if labels["flash"]:
        items.append(("flash", labels["flash"].removeprefix("FLASH ")))
    if labels["focus"]:
        items.append(("focus", labels["focus"]))
    if meter in {"spot", "matrix"}:
        items.append(("meter", {"spot": "SPOT", "matrix": "MULTI"}[meter]))
    error = camera_state.get("exposure_error_ev")
    dual = flash_meter_labels(camera_state)
    second_row = bool(dual and canvas.width / _ANTIALIAS_SCALE < 640)
    if dual and not second_row:
        items.extend([("ambient", dual[0]), ("total", dual[1])])
    elif not dual and _numeric(error) and abs(error) > 1e-3:
        items.append(
            (
                "limit",
                f"METER {-error:+.1f} EV"
                if camera_state.get("camera_mode") == "M"
                else f"LIMIT {error:+.1f} EV",
            )
        )
    font_size = max(7 * aa, round(13 * scale))
    margin, gap = max(5 * aa, round(10 * scale)), max(4 * aa, round(14 * scale))
    # icon viewboxes include padding; 16 px retains a readable symbol footprint.
    icon = max(8 * aa, round(16 * scale))
    font = _font(font_size)

    def flash_font_size():
        return max(5 * aa, round(font_size * 0.65))

    def item_width(item):
        key, value = item
        if key == "flash":
            return icon + math.ceil(
                draw.textlength(value, font=_font(flash_font_size()))
            )
        extra = (
            icon + 4 * aa
            if key in {"meter", "ev"} or (key == "ael" and isinstance(ael, bool))
            else 0
        )
        return (
            math.ceil(_status_text_width(draw, value, font))
            + extra
            + (8 * aa if key == "mode" else 0)
        )

    def row_width():
        return sum(item_width(item) for item in items) + gap * (len(items) - 1)

    # The flash readings depend on this meter even in manual exposure mode.
    # Tighten spacing before omitting information on the full-width flash bar.
    keep_meter = bool(dual and not second_row)
    minimum_gap = max(4 * aa, round(8 * scale))
    while row_width() > width - 2 * margin and gap > minimum_gap:
        gap = max(minimum_gap, gap - aa)
    # Keep exposure controls legible on thumbnails; omit secondary information
    # rather than wrapping or printing overlapping numbers.
    animated_lens = "→" in labels["lens"]
    removable_items = (
        ("focus", "meter", "ev", "ael")
        if animated_lens
        else ("lens", "focus", "meter", "ev", "ael")
    )
    removable_items = ("wb",) + tuple(key for key in removable_items if key != "focus")
    if keep_meter:
        removable_items = tuple(key for key in removable_items if key != "meter")
    for removable in removable_items:
        if row_width() <= width - 2 * margin:
            break
        items = [item for item in items if item[0] != removable]
    while row_width() > width - 2 * margin and font_size > 7 * aa:
        font_size -= aa
        font = _font(font_size)
    if row_width() > width - 2 * margin and labels["flash"]:
        # At tiny sizes retain flash and core controls; the full readout
        # and host context still carry the ambient meter diagnostic.
        items = [item for item in items if item[0] != "limit"]
    if row_width() > width - 2 * margin and animated_lens:
        # Tiny thumbnails still prioritize legible core exposure controls.
        items = [item for item in items if item[0] != "lens"]
    for key in ("mist", "nd"):
        if row_width() > width - 2 * margin:
            items = [item for item in items if item[0] != key]
    focus_wrap = bool(row_width() > width - 2 * margin)
    if focus_wrap:
        items = [item for item in items if item[0] != "focus"]
    if measure_only:
        return focus_wrap
    x, middle = (
        margin,
        header
        * (
            0.18
            if focus_wrap and second_row
            else 0.28
            if second_row or focus_wrap
            else 0.5
        ),
    )
    for key, value in items:
        color = (
            "#ffcc70"
            if key == "flash" or (key == "ael" and ael is True)
            else "#ff9b79"
            if key == "limit"
            else "#eef3f6"
        )
        item_size = item_width((key, value))
        if key == "mode":
            draw.rounded_rectangle(
                (
                    x,
                    middle - font_size / 2 - 3 * aa,
                    x + item_size,
                    middle + font_size / 2 + 3 * aa,
                ),
                radius=2 * aa,
                fill="#eef3f6",
            )
            color = "#101820"
            text_x = x + 4 * aa
        elif key == "ael" and isinstance(ael, bool):
            top = middle - icon / 2
            # Closed amber lock = AEL active; open lock = automatic exposure.
            _paste_icon(
                canvas, "ael_locked" if ael else "ael_unlocked", x, top, icon, color
            )
            text_x = x + icon + 4 * aa
        elif key == "flash":
            _draw_flash_indicator(
                canvas, x, middle, icon, value, flash_font_size(), color
            )
            x += item_size + gap
            continue
        elif key in {"meter", "ev"}:
            top = middle - icon / 2
            name = (
                "exposure_compensation"
                if key == "ev"
                else "meter_" + ("center" if meter == "spot" else meter)
            )
            _paste_icon(canvas, name, x, top, icon, color)
            text_x = x + icon + 4 * aa
        else:
            text_x = x
        _draw_status_text(draw, (text_x, middle), value, font=font, fill=color)
        x += item_size + gap
    if second_row:
        value = "  ".join(dual)
        small_font = _font(max(7 * aa, round(11 * scale)))
        size = max(7 * aa, round(11 * scale))
        while (
            _status_text_width(draw, value, small_font) > width - 2 * margin
            and size > 4 * aa
        ):
            size -= aa
            small_font = _font(size)
        _draw_status_text(
            draw,
            (margin, header * (0.5 if focus_wrap else 0.76)),
            value,
            font=small_font,
            fill="#d5e1e9",
        )
    if focus_wrap:
        _draw_status_text(
            draw,
            (margin, header * (0.82 if second_row else 0.76)),
            labels["focus"],
            font=font,
            fill="#eef3f6",
        )
    draw.line((0, header - aa, width, header - aa), fill="#334550", width=aa)


def _draw_spot_overlay(canvas, header, camera_state):
    """Preview-only locator. It deliberately does not depict meter footprint."""
    from PIL import ImageDraw

    overlay = camera_state.get("meter_overlay") or {}
    if _meter_method(camera_state) != "spot" or overlay.get("visible") is not True:
        return
    uv = overlay.get("uv_point")
    if (
        not isinstance(uv, (tuple, list))
        or len(uv) != 2
        or not all(_numeric(v) and 0 <= v <= 1 for v in uv)
    ):
        return
    width, height = canvas.width, canvas.height - header
    side = max(8, round(min(width, height) * 0.12))
    aa = _ANTIALIAS_SCALE
    # Only the transparent graphic is filtered; photograph pixels are untouched.
    with Image.new("RGBA", (width * aa, height * aa)) as layer:
        draw = ImageDraw.Draw(layer)
        x, y = uv[0] * width * aa, (1 - uv[1]) * height * aa
        half = side * aa / 2
        left, right, top, bottom = x - half, x + half, y - half, y + half
        stroke = max(aa, round(min(width, height) / 360 * aa))
        locked = camera_state.get("ael_active")
        if type(locked) is not bool:
            locked = camera_state.get("ael_enabled") is True
        color = "#ffcc70" if locked else "#ffffff"
        draw.rectangle((left, top, right, bottom), outline=color, width=stroke)
        tick = side * aa * 0.08
        for a, b in (
            ((x, top), (x, top + tick)),
            ((x, bottom - tick), (x, bottom)),
            ((left, y), (left + tick, y)),
            ((right - tick, y), (right, y)),
        ):
            draw.line((a, b), fill=color, width=stroke)
        # Color expresses lock state only; A/S/M does not select a color.
        if locked:
            size = max(8 * aa, round(side * aa * 0.26))
            gap = max(3 * aa, round(side * aa * 0.10))
            lock_x = right + gap
            if lock_x + size > width * aa - stroke:
                lock_x = left - gap - size
            lock_y = max(stroke, min(height * aa - size - stroke, y - size / 2))
            if stroke <= lock_x <= width * aa - size - stroke:
                _paste_icon(layer, "ael_locked", lock_x, lock_y, size, color)
        with layer.resize((width, height), Image.Resampling.LANCZOS) as smooth:
            canvas.paste(smooth, (0, header), smooth)


def status_bar(camera, width):
    """Build a status strip at the supplied display width."""
    state = dict(camera)
    flash = camera.get("flash", {})
    state["camera_flash"] = {**flash, "available": bool(flash.get("enabled"))}
    if _numeric(camera.get("meter_deviation_ev")):
        state["exposure_error_ev"] = -camera["meter_deviation_ev"]
    scale = width / 640
    height = max(22, round(30 * scale))
    if flash_meter_labels(state) and width < 640:
        height = max(40, round(50 * scale))
    aa = _ANTIALIAS_SCALE
    with Image.new("RGB", (width * aa, height * aa)) as probe:
        if _draw_compact(probe, scale * aa, state, measure_only=True):
            height += max(16, round(18 * scale))
    with Image.new("RGB", (width * aa, height * aa), "#101820") as bar:
        _draw_compact(bar, scale * aa, state)
        return bar.resize((width, height), Image.Resampling.LANCZOS)


def viewfinder(image, camera):
    """Produce a new display image. RGB-only observations remain RGB-only."""
    if not camera:
        return image.copy()
    bar = status_bar(camera, image.width)
    canvas = Image.new("RGB", (image.width, image.height + bar.height))
    canvas.paste(bar)
    canvas.paste(image, (0, bar.height))
    _draw_spot_overlay(canvas, bar.height, camera)
    return canvas
