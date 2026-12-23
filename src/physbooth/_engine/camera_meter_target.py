"""Scene-bound spot and focus locators. Geometry queries never adjust exposure.

UV is bottom-left throughout. Unsupported/ambiguous geometry is deliberately
unavailable after reframing; a stale screen coordinate is never a substitute.
"""
from copy import deepcopy
import math
import uuid

from .._legacy import read_property

TARGET_ID = 'pb_meter_target_id_v1'


def validate_reference(value):
    if value is None:
        return None
    if not isinstance(value, dict) or value.get('version') != 1 or value.get('method') not in {'spot', 'matrix'}:
        raise ValueError('Invalid camera meter reference')
    if value['method'] == 'spot':
        uv = value.get('uv_point')
        if not isinstance(uv, (list, tuple)) or len(uv) != 2 or any(
                isinstance(x, bool) or not isinstance(x, (float, int)) or not math.isfinite(x) or not 0 <= x <= 1 for x in uv):
            raise ValueError('Invalid meter reference UV')
    return deepcopy(value)


def reference_for_state(state):
    key = 'locked_meter_reference' if state.get('ae_lock_enabled') and state.get('mode') != 'M' else 'meter_reference'
    return validate_reference(state.get(key))


def _view(scene):
    camera = scene.camera
    data, render = camera.data, scene.render
    return dict(matrix_world=[list(r) for r in camera.matrix_world],
                frame=[list(v) for v in data.view_frame(scene=scene)],
                camera_type=data.type, clip_start=float(data.clip_start), clip_end=float(data.clip_end),
                scene_time=[int(scene.frame_current), float(scene.frame_subframe)],
                aspect=[int(render.resolution_x), int(render.resolution_y), float(render.pixel_aspect_x), float(render.pixel_aspect_y)])


def _identity(obj, *, create=False):
    component = read_property(obj, 'pb_actor_component_v1')
    if component:
        return dict(component=str(component), realization=str(read_property(obj, 'pb_actor_realization_v1', '')))
    if obj.get('static', False):
        return dict(static_name=obj.name_full, data_name=getattr(obj.data, 'name_full', None),
                    library=obj.library.filepath if obj.library else None)
    tag = read_property(obj, TARGET_ID)
    if not tag and create and obj.library is None:
        tag = uuid.uuid4().hex
        obj[TARGET_ID] = tag
    if tag:
        return dict(target_id=str(tag))
    if obj.library is not None:
        return dict(library=obj.library.filepath, name=obj.name_full)
    return None


def _visible(obj, scene):
    if obj.hide_render or not getattr(obj, 'visible_camera', True):
        return False
    if getattr(obj, 'hide_viewport', False) or obj.hide_get():
        return False
    # A render-hidden collection can still be present in the viewport depsgraph.
    def allowed(collection, inherited=True):
        enabled = inherited and not collection.hide_render
        if enabled and obj.name in collection.objects:
            return True
        return any(allowed(c, enabled) for c in collection.children)
    return allowed(scene.collection)


def _ray(scene, uv=None, target=None, target_object=None):
    import bpy
    from mathutils import Vector
    from physbooth._engine.scene_visibility import camera_surface_kind
    camera = scene.camera
    # Blender camera projection ignores object scale. Clip planes are axial,
    # even for points away from the centre of the image.
    world = camera.matrix_world.normalized()
    origin = world.translation.copy()
    if target is None or camera.data.type == 'ORTHO':
        frame = camera.data.view_frame(scene=scene)
        lo = Vector((min(v.x for v in frame), min(v.y for v in frame), frame[0].z))
        hi = Vector((max(v.x for v in frame), max(v.y for v in frame), frame[0].z))
        local = Vector((lo.x+(hi.x-lo.x)*uv[0], lo.y+(hi.y-lo.y)*uv[1], lo.z))
        if camera.data.type == 'ORTHO':
            origin = world @ Vector((local.x, local.y, 0))
            direction = -world.col[2].xyz
        elif camera.data.type == 'PERSP':
            direction = world.to_3x3() @ local
        else:
            return None, 'unsupported_projection'
    else:
        direction = Vector(target)-origin
    direction.normalize()
    forward = -world.col[2].xyz
    cosine = direction.dot(forward)
    if cosine <= 0:
        return None, 'out_of_view'
    initial = origin.copy()
    limit = float(camera.data.clip_end) / cosine
    depsgraph = bpy.context.evaluated_depsgraph_get()
    for _ in range(64):
        remaining = limit-(origin-initial).length
        if remaining <= 0:
            break
        hit, point, normal, face, evaluated, matrix = scene.ray_cast(depsgraph, origin, direction, distance=remaining)
        if not hit:
            return None, 'no_surface'
        obj = evaluated.original
        kind = camera_surface_kind(evaluated)
        if _visible(obj, scene) and kind != 'ignored':
            if (point - initial).dot(forward) < camera.data.clip_start:
                origin = point+direction*1e-5
                continue
            if kind == 'uncertain':
                return None, 'uncertain_surface'
            return (obj, point, int(face), matrix.copy()), None
        # Scene raycasts also see render-hidden geometry. At a coincident
        # hidden surface, stepping through it would skip the known visible
        # target too. Verify the already-anchored object directly at that depth.
        if target is not None and target_object is not None:
            tolerance = max(1e-4, (Vector(target)-initial).length*1e-5)
            if (point-Vector(target)).length <= tolerance:
                evaluated_target = target_object.evaluated_get(depsgraph)
                inverse = target_object.matrix_world.inverted()
                local_origin = inverse @ initial
                local_direction = (inverse.to_3x3() @ direction).normalized()
                found, local_point, _, face = evaluated_target.ray_cast(local_origin, local_direction)
                world_point = target_object.matrix_world @ local_point
                if found and (world_point-Vector(target)).length <= tolerance:
                    return (target_object, world_point, int(face), target_object.matrix_world.copy()), None
        origin = point+direction*1e-5
    return None, 'ray_limit'


def focus_depth(scene, uv):
    """Return axial focus distance without creating a persistent metering anchor."""
    hit, _ = _ray(scene, uv=uv)
    if hit is None:
        return None
    world = scene.camera.matrix_world
    depth = (hit[1] - world.translation).dot(-world.col[2].xyz.normalized())
    return depth if math.isfinite(depth) and depth > 0 else None


def make_reference(scene, method, uv_point=None, *, origin='automatic'):
    method = 'spot' if method == 'center' else method
    result = dict(version=1, method=method, origin=origin)
    if method == 'matrix':
        return result
    result.update(uv_point=list(uv_point or (.5, .5)), uv_origin='bottom-left', anchor=None)
    validate_reference(result)
    try:
        import bpy
        result['source_view'] = _view(scene)
        hit, reason = _ray(scene, uv=result['uv_point'])
        result['anchor_reason'] = reason
        if hit is not None:
            obj, point, face, matrix = hit
            # General instances need a persistent instance identity. Do not guess.
            if any(abs(matrix[i][j]-obj.matrix_world[i][j]) > 1e-6 for i in range(4) for j in range(4)):
                result['anchor_reason'] = 'unsupported_instance'
                return result
            identity = _identity(obj, create=True)
            evaluated = obj.evaluated_get(bpy.context.evaluated_depsgraph_get())
            if identity is None or evaluated.type != 'MESH' or face < 0 or face >= len(evaluated.data.polygons):
                result['anchor_reason'] = 'unsupported_geometry'
                return result
            indices = list(evaluated.data.polygons[face].vertices)
            result['anchor'] = dict(identity=identity, local_point=list(matrix.inverted() @ point),
                                    face=face, vertices=indices,
                                    local_vertices=[list(evaluated.data.vertices[i].co) for i in indices])
    except (ImportError, AttributeError, ReferenceError, RuntimeError, ValueError) as error:
        result['anchor_reason'] = 'unavailable_geometry: '+str(error)
    return result


def resolve_reference(scene, reference):
    ref = validate_reference(reference)
    result = dict(visible=False, method=ref['method'] if ref else None, uv_origin='bottom-left', reason='missing_reference')
    if ref is None or ref['method'] == 'matrix':
        result['reason'] = 'matrix' if ref else 'missing_reference'
        return result
    try:
        import bpy
        from mathutils import Vector
        from bpy_extras.object_utils import world_to_camera_view
        anchor = ref.get('anchor')
        if anchor is None:
            if ref.get('source_view') == _view(scene) and ref.get('anchor_reason') == 'no_surface':
                hit, reason = _ray(scene, uv=ref['uv_point'])
                if hit is None and reason == 'no_surface':
                    return dict(result, visible=True, uv_point=list(ref['uv_point']), reason='original_view_only')
                return dict(result, reason='unanchored_scene_changed')
            return dict(result, reason=ref.get('anchor_reason') or 'unanchored_reframing')
        matches = [obj for obj in scene.objects if _identity(obj) == anchor['identity'] and _visible(obj, scene)]
        if len(matches) != 1:
            return dict(result, reason='missing_or_ambiguous_target')
        obj = matches[0]
        evaluated = obj.evaluated_get(bpy.context.evaluated_depsgraph_get())
        mesh = evaluated.data
        face = anchor['face']
        if evaluated.type != 'MESH' or face >= len(mesh.polygons) or list(mesh.polygons[face].vertices) != anchor['vertices']:
            return dict(result, reason='changed_geometry')
        for index, previous in zip(anchor['vertices'], anchor['local_vertices']):
            if (mesh.vertices[index].co-Vector(previous)).length > 1e-5:
                return dict(result, reason='deformed_target')
        point = obj.matrix_world @ Vector(anchor['local_point'])
        uv = world_to_camera_view(scene, scene.camera, point)
        if uv.z <= 0 or not 0 <= uv.x <= 1 or not 0 <= uv.y <= 1:
            return dict(result, reason='outside_frame')
        if not scene.camera.data.clip_start <= uv.z <= scene.camera.data.clip_end:
            return dict(result, reason='outside_clip_range')
        hit, reason = _ray(scene, uv=(uv.x, uv.y), target=point, target_object=obj)
        if hit is None:
            return dict(result, reason=reason)
        other, location, _, _ = hit
        tolerance = max(1e-4, (point-scene.camera.matrix_world.translation).length*1e-5)
        if _identity(other) != anchor['identity'] or (location-point).length > tolerance:
            return dict(result, reason='occluded')
        return dict(result, visible=True, uv_point=[float(uv.x), float(uv.y)], reason='verified_surface')
    except (ImportError, AttributeError, ReferenceError, RuntimeError, ValueError, KeyError, IndexError) as error:
        return dict(result, reason='unavailable_geometry: '+str(error))


def commit_reference(scene, method, uv_point=None, *, origin='automatic', replace_locked=False):
    from physbooth._engine.camera_exposure import read_state, write_state
    state = read_state(scene)
    from physbooth._engine.camera_exposure import meter_reference_boundary
    ref = meter_reference_boundary(scene, method, uv_point, origin=origin)
    state['meter_reference'] = ref
    if replace_locked and state['ae_lock_enabled']:
        state['locked_meter_reference'] = deepcopy(ref)
    return write_state(scene, state)


def camera_meter_selection(scene, state, settings):
    """Effective camera meter, without taking a measurement or changing state."""
    ref = reference_for_state(state)
    if state.get('mode') == 'M' and not (state.get('ae_lock_enabled') and ref and ref.get('origin') == 'explicit'):
        ref = None  # Same policy as the live manual-mode diagnostic meter.
    if ref is None:
        if state.get('ae_lock_enabled') and state.get('mode') != 'M':
            return dict(method=None, available=False, reason='missing_locked_reference')
        method = settings['auto_exposure_metering']
        return dict(method='spot' if method == 'center' else method, available=True,
                    uv_point=[.5, .5] if method == 'center' else None, reason='configured_meter')
    if ref['method'] == 'matrix':
        return dict(method='matrix', available=True, uv_point=None, reason='matrix')
    resolved = resolve_reference(scene, ref)
    return dict(method='spot', available=resolved['visible'], uv_point=resolved.get('uv_point'), reason=resolved['reason'])
