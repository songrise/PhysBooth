"""Blender side of the static panorama builder. Only modify in-memory datablocks."""
import json
import math
import sys
from pathlib import Path

import bpy
import numpy as np
from mathutils import Vector

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))
from physbooth._engine.camera_motion import motion_settings
from physbooth._engine.environment_lighting import bind_lighting
from physbooth._engine.scene_visibility import camera_surface_kind


def direction(v):
    x, y, z = v.normalized()
    return dict(yaw=round(math.degrees(math.atan2(x, y)), 3),
                pitch=round(math.degrees(math.asin(z)), 3))


def navigation_links(scene, graph, cameras, key):
    """Skip fog volumes and hidden helpers, but keep solid obstructions."""
    point = cameras[key][0]
    links = {}
    for target, (other, _) in cameras.items():
        delta = other - point
        if delta.length < .1:
            continue
        ray = delta.normalized()
        origin = point
        for _ in range(64):
            remaining = (other - origin).dot(ray) - .05
            hit = scene.ray_cast(graph, origin, ray, distance=remaining) if remaining > 0 else None
            if not hit or not hit[0]:
                links[target] = direction(delta)
                print('SIGHT', key, target, 'visible', flush=True)
                break
            obj = hit[4]
            if not obj.hide_render and camera_surface_kind(obj) != 'ignored':
                print('SIGHT', key, target, obj.name, flush=True)
                break
            origin = hit[1] + ray * .0001
    return links


def expose(scene, base, start, ev):
    """Choose one display exposure from the linear panorama, then apply AgX."""
    if isinstance(ev, dict):
        ev = ev[base.name]
    image = bpy.data.images.load(str(base.with_suffix(".exr")), check_existing=False)
    try:
        w, h = image.size
        rgba = np.empty(w*h*image.channels, dtype=np.float32)
        image.pixels.foreach_get(rgba)
        rgb = rgba.reshape(h, w, -1)[::8, ::8, :3]
        light = rgb @ np.array([.2126, .7152, .0722], dtype=np.float32)
        # Blender image rows start at the bottom. Meter a wide horizontal band
        # and the original view together so a bright window cannot dominate.
        pitch = np.arange(0, h, 8) * (180/h) - 90
        yaw = np.arange(0, w, 8) * (360/w) - 180
        front = light[np.ix_(abs(pitch-start['pitch']) < 25,
                             abs((yaw-start['yaw']+180)%360-180) < 38)]
        band = light[abs(pitch) < 42]
        if not np.isfinite(light).all() or np.percentile(band, 90) <= 0:
            raise ValueError(f"Invalid or empty panorama: {base}")
        def middle(samples):
            median, high = np.percentile(samples, [50, 80])
            return max(median, high * .12, 1e-7)**.65 * max(high, 1e-7)**.35
        reference = middle(front)**.6 * middle(band)**.4
        guess = math.log2(.18 / reference)
        ceiling = math.log2(6 / max(np.percentile(band, 96), 1e-7))
        if ev is None:
            ev = round(float(np.clip(max(guess - 1.5, min(guess, ceiling)), -16, 16)), 2)
        print('DISPLAY', base, 'EV', ev, 'median', np.median(front), flush=True)
        scene.view_settings.exposure = ev
        scene.render.image_settings.file_format = 'PNG'
        scene.render.image_settings.color_mode = 'RGB'
        scene.render.image_settings.color_depth = '8'
        scene.render.image_settings.compression = 15
        image.save_render(str(base.with_suffix('.png')), scene=scene)
        return ev
    finally:
        bpy.data.images.remove(image)


def display_settings(scene):
    scene.view_settings.view_transform = "AgX"
    scene.view_settings.look = "AgX - Medium High Contrast"
    scene.view_settings.exposure = 0
    scene.view_settings.gamma = 1


def develop(job):
    scene = bpy.context.scene
    display_settings(scene)
    for key in job['render']:
        base = Path(job['out']) / key
        start = json.loads(base.with_suffix('.json').read_text())
        ev = expose(scene, base, start, job['ev'])
        base.with_suffix('.ev').write_text(str(ev))


def render(job):
    bpy.ops.wm.open_mainfile(filepath=job["blend"], load_ui=False, use_scripts=False)
    scene = bpy.context.scene
    # Single-layer EXR must always come from the scene, never an auxiliary
    # effect pass selected by the previous render (e.g. Rain only).
    if len(scene.view_layers) > 1:
        main = scene.view_layers.get('Main') or bpy.context.view_layer
        for layer in scene.view_layers:
            layer.use = layer == main
        bpy.context.window.view_layer = main
    if job["condition"] != "authored":
        bind_lighting(scene, job["condition"], job["default"])
    if job["device"] != "CPU":
        prefs = bpy.context.preferences.addons["cycles"].preferences
        prefs.compute_device_type = job["device"]
        prefs.get_devices()
        for device in prefs.devices:
            device.use = device.type == job["device"]
        if not any(d.use for d in prefs.devices):
            raise RuntimeError("Cycles device unavailable: " + job["device"])
    bpy.context.view_layer.update()
    graph = bpy.context.evaluated_depsgraph_get()
    cameras = {}
    for key, name in job["viewports"].items():
        original = scene.objects[name].evaluated_get(graph)
        if original.type != 'CAMERA' or original.data.type != 'PERSP':
            raise ValueError(f"Expected perspective camera for {key}")
        transform = original.matrix_world.copy()
        forward = -transform.to_3x3().col[2]
        cameras[key] = (transform.translation, dict(**direction(forward),
                        hfov=round(math.degrees(original.data.angle_x), 2)))
    print('VIEWPORTS', cameras, 'WORLD', scene.world.name if scene.world else None, flush=True)
    data = bpy.data.cameras.new("Panorama")
    data.type = "PANO"
    data.panorama_type = "EQUIRECTANGULAR"
    data.clip_start, data.clip_end = 0.01, 10000
    data.dof.use_dof = False
    camera = bpy.data.objects.new("Panorama", data)
    scene.collection.objects.link(camera)
    camera.rotation_euler = (math.pi/2, 0, 0)
    scene.camera = camera
    r = scene.render
    r.engine = "CYCLES"
    scene.cycles.device = 'CPU' if job["device"] == 'CPU' else 'GPU'
    scene.cycles.samples = job["samples"]
    scene.cycles.time_limit = 0
    scene.cycles.use_denoising = True
    if job["device"] == "OPTIX":
        scene.cycles.denoiser = 'OPTIX'
    scene.cycles.use_auto_tile = False
    scene.cycles.use_adaptive_sampling = False
    scene.cycles.max_bounces = max(10, scene.cycles.max_bounces)
    print("QUALITY", job["width"], "spp", scene.cycles.samples,
          "bounces", scene.cycles.max_bounces, "adaptive", scene.cycles.use_adaptive_sampling, flush=True)
    r.use_compositing = r.use_sequencer = False
    r.use_border = r.film_transparent = False
    r.use_persistent_data = True
    r.pixel_aspect_x = r.pixel_aspect_y = 1
    r.resolution_x, r.resolution_y = job['width'], job['width']//2
    r.resolution_percentage = 100
    display_settings(scene)
    for key in job["render"]:
        point, start = cameras[key]
        camera.location = point
        bpy.context.view_layer.update()
        links = navigation_links(scene, graph, cameras, key)
        base = Path(job['out']) / key
        print('RENDER', base, flush=True)
        r.image_settings.file_format = 'OPEN_EXR'
        r.image_settings.color_mode = 'RGB'
        r.image_settings.color_depth = '16'
        r.image_settings.exr_codec = 'ZIPS'
        r.filepath = str(base.with_suffix('.exr'))
        # The panorama camera stays fixed. Integrate authored scene motion
        # once, before projecting the sphere into faces and tile levels.
        seconds = job.get('shutter_seconds')
        with motion_settings(scene, seconds=seconds):
            print('SHUTTER', seconds, 'seconds', 'frame', scene.frame_current,
                  'blur', r.use_motion_blur, 'frames', r.motion_blur_shutter, flush=True)
            bpy.ops.render.render(write_still=True)
        ev = expose(scene, base, start, job['ev'])
        base.with_suffix('.ev').write_text(str(ev))
        base.with_suffix('.json').write_text(json.dumps(dict(**start, links=links)))


if __name__ == "__main__":
    job = json.loads(Path(sys.argv[sys.argv.index("--")+1]).read_text())
    if job.get('develop_only'):
        develop(job)
    else:
        render(job)
