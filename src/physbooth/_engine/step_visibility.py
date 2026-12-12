"""Separate temporary inactive-step hiding from intended object visibility."""
import json

INACTIVE_KEY = "a3pose_inactive_visibility_v1"


def capture_visibility(obj):
    return {"hide_render": bool(obj.hide_render), "hide_viewport": bool(obj.hide_viewport),
            "hide_set": bool(obj.hide_get())}


def apply_visibility(obj, state):
    """Restore exact visibility without invalidating unchanged objects."""
    for name in ("hide_render", "hide_viewport"):
        if getattr(obj, name) != state[name]:
            setattr(obj, name, state[name])
    if obj.hide_get() != state["hide_set"]:
        obj.hide_set(state["hide_set"])


def hide_inactive_object(obj):
    if INACTIVE_KEY not in obj:
        obj[INACTIVE_KEY] = json.dumps(capture_visibility(obj))
    for name in ("hide_render", "hide_viewport"):
        if not getattr(obj, name):
            setattr(obj, name, True)


def restore_object_visibility(obj):
    raw = obj.get(INACTIVE_KEY)
    if raw is None:
        return False
    state = json.loads(raw)
    for name in ("hide_render", "hide_viewport", "hide_set"):
        if type(state[name]) is not bool:
            raise ValueError(f"Invalid inactive visibility for {obj.name!r}: {name}")
    apply_visibility(obj, state)
    del obj[INACTIVE_KEY]
    return True


def restore_copied_visibility(source, target):
    """Restore source intent without changing the inactive source itself."""
    if INACTIVE_KEY in source:
        target[INACTIVE_KEY] = source[INACTIVE_KEY]
        restore_object_visibility(target)
    else:
        # Object.copy() does not promise to preserve local view-layer hiding.
        hidden = source.hide_get()
        if target.hide_get() != hidden:
            target.hide_set(hidden)
