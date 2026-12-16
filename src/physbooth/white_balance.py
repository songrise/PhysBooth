"""Manual and automatic white balance for the simulated RGB illuminants."""
import math

MIN_K, NEUTRAL_K, MAX_K = 2500, 6500, 10000


def capabilities():
    return dict(modes=["manual", "auto"], kelvin_range=[MIN_K, MAX_K], neutral_kelvin=NEUTRAL_K)


def setting(params):
    """Canonical requested setting. AWB estimates never replace this value."""
    if not isinstance(params, dict) or params.keys() - {"mode", "kelvin"}:
        raise ValueError("Expected a white balance mapping with mode or kelvin")
    mode = params.get("mode", "manual")
    if mode == "auto" and "kelvin" not in params:
        return {"mode": "auto"}
    k = params.get("kelvin")
    if mode != "manual" or type(k) is not int or not MIN_K <= k <= MAX_K:
        raise ValueError(f"Use mode='auto' alone or manual kelvin in [{MIN_K}, {MAX_K}]")
    return {"mode": "manual", "kelvin": k}


def neutral():
    return {"mode": "manual", "kelvin": NEUTRAL_K}


def illuminant_rgb(temperature):
    """
    Convert a color temperature in Kelvin to an approximate (r, g, b) tuple
    with channel values in [0, 1]. Uses Tanner Helland's algorithm.
    """
    temp = max(1000, min(40000, temperature)) / 100.0

    # Red
    if temp <= 66:
        r = 1.0
    else:
        r = 329.698727446 * ((temp - 60) ** -0.1332047592) / 255.0

    # Green
    if temp <= 66:
        g = (99.4708025861 * math.log(temp) - 161.1195681661) / 255.0
    else:
        g = 288.1221695283 * ((temp - 60) ** -0.0755148492) / 255.0

    # Blue
    if temp >= 66:
        b = 1.0
    elif temp <= 19:
        b = 0.0
    else:
        b = (138.5177312231 * math.log(temp - 10) - 305.0447927307) / 255.0

    return (max(0.0, min(1.0, r)),
            max(0.0, min(1.0, g)),
            max(0.0, min(1.0, b)))


def _estimate(raw):
    """Gray-world approximation from measured, unclipped RGGB cells only."""
    import numpy as np

    h, w = raw.shape
    # Bound sampling cost on large sensors and preserve the CFA phase.
    step = 2 * max(1, math.ceil(max(h, w) / 1024))
    h, w = h - h % 2, w - w % 2
    r = raw[:h:step, :w:step]
    b = raw[1:h:step, 1:w:step]
    g1, g2 = raw[:h:step, 1:w:step], raw[1:h:step, :w:step]
    usable = (np.minimum(np.minimum(r, b), np.minimum(g1, g2)) > .01) & (
        np.maximum(np.maximum(r, b), np.maximum(g1, g2)) < .95)
    if np.count_nonzero(usable) < 8:
        return NEUTRAL_K, True
    ratio = float(b[usable].mean(dtype=np.float64) / r[usable].mean(dtype=np.float64))
    # The simulated illuminant B/R ratio increases with temperature.
    low, high = MIN_K, MAX_K
    while low < high:
        mid = (low + high) // 2
        red, _, blue = illuminant_rgb(mid)
        if blue / red < ratio:
            low = mid + 1
        else:
            high = mid
    return int(round(low / 50)) * 50, False


def resolve(raw, request, base_gains):
    """Relative to 6500 K, preserve green and the profile's factory gains."""
    request = setting(request)
    info = request.copy()
    if request["mode"] == "auto":
        info["kelvin"], info["fallback"] = _estimate(raw)
    if info["kelvin"] == NEUTRAL_K:
        return list(base_gains), info
    reference = illuminant_rgb(NEUTRAL_K)
    white = illuminant_rgb(info["kelvin"])
    gains = [gain * (ref / reference[1]) / (channel / white[1])
             for gain, ref, channel in zip(base_gains, reference, white)]
    return gains, info
