"""Capture action ordering and UV validation."""
ORBIT_CAMERA_MOTION = "camera_motion_v1"
ORBIT_LEGACY_VIEW_TURN = "legacy_view_turn"
ORBIT_DIRECTION_CONVENTIONS = {ORBIT_CAMERA_MOTION, ORBIT_LEGACY_VIEW_TURN}


def validate_spot_metering(uv_point, *, adjust_exposure=False, lock_exposure=False):
    """Validate normalized bottom-left UV and explicit exposure-control flags."""
    import math
    if not isinstance(uv_point, (list, tuple)) or len(uv_point) != 2:
        raise ValueError("uv_point must contain exactly two values: (u, v)")
    if any(isinstance(v, bool) or not isinstance(v, (int, float))
           or not math.isfinite(v) or not 0 <= v <= 1 for v in uv_point):
        raise ValueError("uv_point values must be finite numbers in [0, 1]")
    if type(adjust_exposure) is not bool or type(lock_exposure) is not bool:
        raise ValueError("adjust_exposure and lock_exposure must be boolean")
    if lock_exposure and not adjust_exposure:
        raise ValueError("lock_exposure requires adjust_exposure=True")
    return tuple(float(v) for v in uv_point)


# Only consecutive geometry controls may defer implicit AE. Every other action
# (including meters, AEL/mode changes, lights, renders and reverts) is a barrier.
CAMERA_GEOMETRY_ACTIONS = frozenset({
    'pan', 'tilt', 'roll', 'dolly', 'truck', 'pedestal', 'zoom', 'dolly_zoom',
    'orbit', 'place_spherical', 'look_at_body_part',
})


def camera_action_segments(actions):
    pending = []
    for action in actions:
        if action.get('action') in CAMERA_GEOMETRY_ACTIONS:
            pending.append(action)
        else:
            if pending:
                yield len(pending) > 1, pending
                pending = []
            yield False, [action]
    if pending:
        yield len(pending) > 1, pending
