"""Independent emitter create/update operations in the persisted lighting frame."""
import math
from physbooth._engine.lighting_devices import find_device, register_device, set_enabled, number, ENABLED
from physbooth._engine.lighting_limits import clamp_light_energy, DEFAULT_LIGHT_ENERGY_W


def set_emitter(manager, device_id, *, frame_resolver, light_type=None, energy=None,
                color_temperature=None, size=None, distance=None, azimuth=None,
                elevation=None, enabled=None):
    owner = manager._get_collection()
    obj = find_device(owner, device_id, 'emitter')
    kind = light_type if light_type is not None else (obj.data.type if obj else 'AREA')
    if kind not in {'AREA', 'POINT', 'SPOT'} or (obj is not None and kind != obj.data.type):
        raise ValueError('light_type must be AREA, POINT or SPOT; remove a device before changing its type.')
    if enabled is not None and type(enabled) is not bool:
        raise ValueError('enabled must be a boolean.')
    if obj is None and any(v is None for v in (distance, azimuth, elevation)):
        raise ValueError('Creating an emitter requires distance, azimuth and elevation.')
    values = {k:number(v,k) for k,v in dict(distance=distance,azimuth=azimuth,elevation=elevation,
                                          size=size,color_temperature=color_temperature).items() if v is not None}
    if 'distance' in values and values['distance'] <= 0: raise ValueError('distance must be positive.')
    if 'elevation' in values and not -90 <= values['elevation'] <= 90: raise ValueError('elevation must be -90 to 90.')
    if 'size' in values:
        if kind == 'SPOT': raise ValueError('size is available for AREA and POINT lights only.')
        values['size'] = max(.01,min(2.,values['size']))
    if 'color_temperature' in values and not 1000 <= values['color_temperature'] <= 40000:
        raise ValueError('color_temperature must be 1000-40000 K.')
    power = clamp_light_energy(energy) if energy is not None else None
    # Resolve and validate before creating a frame or object.
    if manager.get_effective_group_pivot() is None:
        frame = frame_resolver()
        manager._persist_group_metadata(pivot_point=frame['pivot'], forward_direction=frame['forward'],
                                        up_direction=frame['up'], name_prefix='devices')
    pivot = manager.get_effective_group_pivot()
    right, forward, up = manager._get_active_group_basis()
    if obj is not None:
        arm = obj.location - pivot
        radius = arm.length
        angle = math.degrees(math.atan2(arm.dot(right),arm.dot(forward)))
        elev = math.degrees(math.atan2(arm.dot(up), math.hypot(arm.dot(right),arm.dot(forward))))
        wrapper = manager.get(obj.name)
    else:
        radius, angle, elev = 0,0,0
        wrapper = None
    radius = values.get('distance',radius)
    angle, elev = math.radians(values.get('azimuth',angle)), math.radians(values.get('elevation',elev))
    location = pivot + radius*(right*(math.cos(elev)*math.sin(angle))+forward*(math.cos(elev)*math.cos(angle))+up*math.sin(elev))
    if wrapper is None:
        wrapper = manager.create_light(name=f'device_{device_id}_{owner.name}',light_type=kind,
            location=tuple(location),energy=power if power is not None else DEFAULT_LIGHT_ENERGY_W,
            color_temperature=values.get('color_temperature',5500),semantic_role=device_id,name_prefix='devices')
        obj = wrapper.light_obj
        register_device(owner,obj,device_id,'emitter')
        manager.set_light_auto_aim_pivot(obj, True)
    if power is not None: wrapper.set_energy(power)
    if 'color_temperature' in values: wrapper.set_color_temperature(values['color_temperature'])
    if 'size' in values:
        if kind == 'AREA': wrapper.set_area_size(values['size'],values['size'])
        else: wrapper.set_radius(values['size'])
    wrapper.set_location(location)
    wrapper.look_at(pivot)
    wrapper.apply()
    set_enabled(obj,enabled,owner)
    return {'device_id':device_id,'kind':'emitter','enabled':bool(obj[ENABLED]),
            'requested_energy':energy,'achieved_energy':wrapper.energy}
