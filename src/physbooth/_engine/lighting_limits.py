# SPDX-License-Identifier: Apache-2.0
"""Power limits for planner-controlled lighting, independent of scene emitters."""
import math

MIN_LIGHT_ENERGY_W = 1.0
MAX_LIGHT_ENERGY_W = 200.0
DEFAULT_LIGHT_ENERGY_W = 200.0


def clamp_light_energy(value):
    """Clamp a finite requested power; lower-level metering can still turn lights off."""
    if isinstance(value, bool):
        raise ValueError("Light energy must be a finite number of watts.")
    energy = float(value)
    if not math.isfinite(energy):
        raise ValueError("Light energy must be a finite number of watts.")
    return max(MIN_LIGHT_ENERGY_W, min(MAX_LIGHT_ENERGY_W, energy))


def group_brightness(powers, brightness_delta_ev):
    """Resolve one bounded common multiplier without changing emitter ratios."""
    if isinstance(brightness_delta_ev, bool):
        raise ValueError('brightness_delta_ev must be finite.')
    requested = float(brightness_delta_ev)
    if not math.isfinite(requested):
        raise ValueError('brightness_delta_ev must be finite.')
    if any(not math.isfinite(p) or not MIN_LIGHT_ENERGY_W <= p <= MAX_LIGHT_ENERGY_W for p in powers.values()):
        raise ValueError('Managed emitter power is outside 1-200 W.')
    if not powers:
        return dict(requested_delta_ev=requested, achieved_delta_ev=0.0, multiplier=1.0,
                    limiting_device_ids=[], resulting_powers={}, no_op=True)
    low = max(math.log2(MIN_LIGHT_ENERGY_W / p) for p in powers.values())
    high = min(math.log2(MAX_LIGHT_ENERGY_W / p) for p in powers.values())
    achieved = max(low, min(high, requested))
    multiplier = 2.0 ** achieved
    limiting = [key for key,p in powers.items() if (requested > high and math.isclose(p*multiplier, MAX_LIGHT_ENERGY_W))
                or (requested < low and math.isclose(p*multiplier, MIN_LIGHT_ENERGY_W))]
    return dict(requested_delta_ev=requested, achieved_delta_ev=achieved, multiplier=multiplier,
                limiting_device_ids=limiting, resulting_powers={k:p*multiplier for k,p in powers.items()}, no_op=False)


def preset_base_power(requested, scales):
    """Bound preset base power jointly, retaining all authored power ratios."""
    requested = clamp_light_energy(requested)
    if not scales or any(not math.isfinite(s) or s <= 0 for s in scales):
        raise ValueError('Preset power scales must be positive and finite.')
    low = max(MIN_LIGHT_ENERGY_W / s for s in scales)
    high = min(MAX_LIGHT_ENERGY_W / s for s in scales)
    if low > high:
        raise ValueError('Preset power ratios cannot fit the 1-200 W limits.')
    return max(low, min(high, requested))
