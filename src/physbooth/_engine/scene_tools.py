from physbooth.profiling import span as _timed
import bpy
import math
import numpy as np
import os
import shutil
import tempfile
from pathlib import Path
from typing import Optional, Tuple, Union

from physbooth._engine.camera_tools import CameraWrapper
from physbooth._engine.utils.blender_context import get_scene, update_view_layer
from physbooth._engine.utils.configs import RenderPreset

_EEVEE_ENGINES = {"BLENDER_EEVEE", "BLENDER_EEVEE_NEXT"}


def _resolve_render_engine(requested_engine: str, available_engines: set[str]) -> str:
    """Map preview-engine aliases to an engine supported by this Blender build."""
    if requested_engine in available_engines:
        return requested_engine
    if requested_engine in _EEVEE_ENGINES:
        for candidate in ("BLENDER_EEVEE_NEXT", "BLENDER_EEVEE"):
            if candidate in available_engines:
                return candidate
    return requested_engine


def _set_if_changed(owner, field, value):
    """Avoid equal RNA writes: some setters invalidate render/dependency caches."""
    if getattr(owner, field) != value:
        setattr(owner, field, value)


class SceneManager:
    """Controller for scene-level operations like camera management and rendering."""

    _EV_CALIBRATION = 3.0
    _MIN_EXPOSURE_EV = -2.0
    _MAX_EXPOSURE_EV = 2.0

    def __init__(
        self,
        scene: Optional[bpy.types.Scene] = None,
        camera: Optional[CameraWrapper] = None,
    ):
        # Headless-safe: avoid bpy.context.scene
        if scene is not None:
            self.scene = scene
        else:
            self.scene = get_scene()

        self.camera = None
        if camera is not None:
            self.set_active_camera(camera.camera_obj, apply=False)
        elif self.scene.camera is not None:
            self.camera = CameraWrapper(camera_obj=self.scene.camera)
        self._meter_temp_dir: Optional[str] = None
        self._meter_output_base: Optional[str] = None
        self._meter_output_path: Optional[str] = None

    def load_standard_camera_config(self) -> None:
        """Set the standard engine and initial camera configuration."""
        self.scene.render.engine = "CYCLES"
        self.scene.render.use_persistent_data = True
        from physbooth._engine.blender_resources import apply_blender_threads
        apply_blender_threads(self.scene)

        # Headless-safe GPU setup
        self.scene.cycles.device = self._configure_gpu_devices()

        if self.camera is not None:
            self.camera.camera_data.dof.use_dof = True
            from physbooth._engine.camera_aperture import apply_camera_optics, initial_aperture
            from physbooth._engine.camera_sensor import scene_capture_settings
            apply_camera_optics(self.camera.camera_data, scene_capture_settings(self.scene))
            self.camera._sync_from_blender()
            self.camera.f_stop = initial_aperture(5.4, scene_capture_settings(self.scene), focal_mm=self.camera.camera_data.lens)
            self.camera.apply()

    def _configure_gpu_devices(self) -> str:
        """Prefer GPU-only execution; bounded CPU remains an explicit fallback."""
        try:
            cycles_prefs = bpy.context.preferences.addons["cycles"].preferences
        except (AttributeError, KeyError):
            return "CPU"
        from physbooth._engine.render_devices import configure_cycles_devices
        device = configure_cycles_devices(cycles_prefs)
        print("[render:devices]", device, [(d.name, d.type, bool(d.use))
                                         for d in cycles_prefs.devices], flush=True)
        return device

    def set_active_camera(
        self,
        camera: Union[bpy.types.Object, str],
        collection: Optional[Union[bpy.types.Collection, str]] = None,
        apply: bool = True,
    ) -> None:
        # Direct assignment if already a Blender object
        if isinstance(camera, bpy.types.Object):
            if camera.type != "CAMERA":
                raise ValueError(f"Object '{camera.name}' is not a camera")
            self.scene.camera = camera
            self.camera = CameraWrapper(camera_obj=camera)
            self._ensure_active_camera_dof_enabled()
            if apply:
                self._update_view_layer()
            return

        # String lookup with optional collection scope
        if collection is not None:
            if isinstance(collection, str):
                if collection not in bpy.data.collections:
                    raise ValueError(f"Collection '{collection}' not found")
                collection_obj = bpy.data.collections[collection]
            else:
                collection_obj = collection

            camera_obj = None
            for obj in collection_obj.objects:
                if obj.name == camera:
                    camera_obj = obj
                    break

            if camera_obj is None:
                raise ValueError(
                    f"Camera '{camera}' not found in collection '{collection_obj.name}'"
                )
        else:
            if camera not in bpy.data.objects:
                raise ValueError(f"Camera '{camera}' not found in scene")
            camera_obj = bpy.data.objects[camera]

        if camera_obj.type != "CAMERA":
            raise ValueError(f"Object '{camera_obj.name}' is not a camera")

        self.scene.camera = camera_obj
        self.camera = CameraWrapper(camera_obj=camera_obj)
        self._ensure_active_camera_dof_enabled()

        if apply:
            self._update_view_layer()

    def _ensure_active_camera_dof_enabled(self) -> None:
        """Enable DOF on the active camera when rendering with Cycles."""
        if self.camera is None:
            return
        if self.scene.render.engine != "CYCLES":
            return
        self.camera.camera_data.dof.use_dof = True

    def _update_view_layer(self) -> None:
        """Update view layer (headless-safe)."""
        update_view_layer(self.scene)

    def get_active_camera(self) -> Optional[CameraWrapper]:
        return self.camera

    def get_object(
        self,
        collection: Union[bpy.types.Collection, str],
        object_name: str,
    ) -> bpy.types.Object:
        if isinstance(collection, str):
            if collection not in bpy.data.collections:
                raise ValueError(f"Collection '{collection}' not found")
            collection_obj = bpy.data.collections[collection]
        else:
            collection_obj = collection

        for obj in collection_obj.objects:
            if obj.name == object_name:
                return obj

        raise ValueError(
            f"Object '{object_name}' not found in collection '{collection_obj.name}'"
        )

    def point_meter(
        self,
        uv_point: Tuple[float, float] = (0.5, 0.5),
        spot_size: float = 0.015,
        samples: int = 64,
        include_luminance: bool = False,
    ) -> float | dict:
        """Perform spot metering at specified UV coordinate."""
        if self.camera is None:
            raise RuntimeError("No active camera set for the scene")

        if not (0.0 <= uv_point[0] <= 1.0 and 0.0 <= uv_point[1] <= 1.0):
            raise ValueError(f"uv_point {uv_point} must be in range [0, 1]")

        from physbooth._engine.camera_exposure import physical_enabled, replay_meter, record_meter
        physical = physical_enabled(self.scene)
        recorded = replay_meter(uv_point) if physical else None
        if recorded is not None:
            return recorded if include_luminance else recorded["ev100"]

        original_settings = self._store_render_settings()
        original_codec = self.scene.render.image_settings.exr_codec
        tmp_image = None

        try:
            res_x = self.scene.render.resolution_x
            res_y = self.scene.render.resolution_y
            diagonal = math.sqrt(res_x**2 + res_y**2)
            spot_radius_pixels = max((spot_size * diagonal) / 2.0, 4.0)

            center_x = uv_point[0] * res_x
            center_y = uv_point[1] * res_y

            border_min_x = max(0.0, (center_x - spot_radius_pixels) / res_x)
            border_max_x = min(1.0, (center_x + spot_radius_pixels) / res_x)
            border_min_y = max(0.0, (center_y - spot_radius_pixels) / res_y)
            border_max_y = min(1.0, (center_y + spot_radius_pixels) / res_y)

            if physical:
                # Include the neighboring highlights needed by both scattering
                # kernels, without tracing the full frame for a tiny spot.
                from .camera_optics import scene_parameters, support_radius, apply
                scale = self.scene.render.resolution_percentage / 100.
                w, h = round(res_x * scale), round(res_y * scale)
                optics = scene_parameters(self.scene, w)
                margin = support_radius(optics)
                x0, x1 = int(border_min_x*w), math.ceil(border_max_x*w)
                y0, y1 = int(border_min_y*h), math.ceil(border_max_y*h)
                left, bottom = max(0, x0-margin), max(0, y0-margin)
                # Blender truncates border coordinates to whole pixels.
                border_min_x, border_min_y = (left+.1)/w, (bottom+.1)/h
                border_max_x = min(1., (x1+margin+.1)/w)
                border_max_y = min(1., (y1+margin+.1)/h)

            self.scene.render.use_border = True
            self.scene.render.use_crop_to_border = True
            self.scene.render.border_min_x = border_min_x
            self.scene.render.border_max_x = border_max_x
            self.scene.render.border_min_y = border_min_y
            self.scene.render.border_max_y = border_max_y
            border_area_ratio = max(
                0.0,
                (border_max_x - border_min_x) * (border_max_y - border_min_y),
            )

            if self.scene.render.engine == "CYCLES":
                self.scene.cycles.samples = self._resolve_meter_samples(
                    requested_samples=samples,
                    border_area_ratio=border_area_ratio,
                )
                self.scene.cycles.use_denoising = False

            self.scene.view_settings.view_transform = "Raw"
            self.scene.view_settings.exposure = 0.0
            self.scene.view_settings.gamma = 1.0
            # Meter scene radiance, independently of image grading.
            self.scene.render.use_compositing = False
            self.scene.render.use_sequencer = False

            tmp_filepath_no_ext, tmp_filepath = self._ensure_meter_output_paths()

            self.scene.render.filepath = tmp_filepath_no_ext
            self.scene.render.image_settings.file_format = "OPEN_EXR"
            self.scene.render.image_settings.color_mode = "RGB"
            self.scene.render.image_settings.exr_codec = "ZIP"

            # Only this request may supply the meter reading.
            if os.path.exists(tmp_filepath):
                os.remove(tmp_filepath)
            # Headless-safe render call
            self._render_with_context()

            if not os.path.exists(tmp_filepath):
                meter_dir = os.path.dirname(tmp_filepath)
                files = os.listdir(meter_dir) if os.path.exists(meter_dir) else []
                raise RuntimeError(
                    f"Render output not found at {tmp_filepath}. Files in temp dir: {files}"
                )

            tmp_image = bpy.data.images.load(tmp_filepath)
            if physical:
                width, height = tmp_image.size
                image = np.empty(width * height * tmp_image.channels, dtype=np.float32)
                tmp_image.pixels.foreach_get(image)
                rgb = apply(image.reshape(height, width, -1)[..., :3], optics,
                            origin=(left, bottom), frame_height=h, bottom_up=True)
                spot = rgb[y0-bottom:y1-bottom, x0-left:x1-left]
                if spot.shape[:2] != (y1-y0, x1-x0):
                    raise ValueError("Incomplete spot metering region")
                luminance = float(np.mean(spot @ np.array([.2126, .7152, .0722])))
            else:
                luminance = self._calculate_luminance_from_image(tmp_image)

            luminance = max(luminance, 1e-10)
            ev100 = math.log2(luminance) + self._EV_CALIBRATION
            if physical:
                record_meter(uv_point, ev100, luminance)

            if include_luminance:
                return {
                    "ev100": ev100,
                    "luminance": luminance,
                }
            return ev100

        finally:
            if tmp_image is not None:
                bpy.data.images.remove(tmp_image)
            self._restore_render_settings(original_settings)
            self.scene.render.image_settings.exr_codec = original_codec

    def matrix_meter(self) -> dict:
        """Fresh full-frame multi-zone reading; temporary render settings restored."""
        if self.camera is None:
            raise RuntimeError("No active camera set for the scene")
        from physbooth._engine.camera_exposure import physical_enabled, replay_meter, record_meter
        from physbooth._engine.camera_metering import evaluate_matrix
        physical = physical_enabled(self.scene)
        recorded = replay_meter(mode="matrix") if physical else None
        if recorded is not None:
            return recorded
        original = self._store_render_settings()
        frame = self._store_frame_settings()
        frame.update(resolution_x=self.scene.render.resolution_x,
                     resolution_y=self.scene.render.resolution_y)
        image_settings = self.scene.render.image_settings
        original_depth, original_codec = image_settings.color_depth, image_settings.exr_codec
        image = None
        try:
            # A single bounded radiance render; no sensor noise or display grading.
            render = self.scene.render
            scale = min(1., 640. / render.resolution_x, 360. / render.resolution_y)
            self._set_full_frame()
            render.resolution_x = max(1, round(render.resolution_x * scale))
            render.resolution_y = max(1, round(render.resolution_y * scale))
            if render.engine == "CYCLES":
                self.scene.cycles.samples = self._resolve_meter_samples(
                    requested_samples=64, border_area_ratio=1.)
                self.scene.cycles.use_denoising = False
            self.scene.view_settings.view_transform = "Raw"
            self.scene.view_settings.exposure = 0.
            self.scene.view_settings.gamma = 1.
            render.use_compositing = False
            render.use_sequencer = False
            base, filepath = self._ensure_meter_output_paths()
            render.filepath = base
            image_settings.file_format = "OPEN_EXR"
            image_settings.color_mode = "RGB"
            image_settings.color_depth = "32"
            image_settings.exr_codec = "ZIP"
            if os.path.exists(filepath):
                os.remove(filepath)
            self._render_with_context()
            if not os.path.isfile(filepath):
                raise RuntimeError("Matrix meter render output not found: " + filepath)
            image = bpy.data.images.load(filepath, check_existing=False)
            image.pixels.update()
            width, height = image.size
            pixels = np.asarray(image.pixels[:], dtype=np.float32).reshape(height, width, image.channels)
            if physical:
                from .camera_optics import meter_rgb
                pixels = meter_rgb(self.scene, pixels)
            reading = evaluate_matrix(pixels)
            reading["ev100"] = math.log2(reading["luminance"]) + self._EV_CALIBRATION
            reading["measurement_resolution"] = [width, height]
            if physical:
                record_meter(None, reading["ev100"], reading["luminance"], mode="matrix", diagnostics=reading)
            return reading
        finally:
            if image is not None:
                bpy.data.images.remove(image)
            self._restore_render_settings(original)
            self._restore_frame_settings(frame)
            image_settings.color_depth = original_depth
            image_settings.exr_codec = original_codec

    @_timed("render.cycles")
    def _render_with_context(self, *, write_still: bool = True, motion_blur: bool = False) -> None:
        """Render once; diagnostics are instantaneous unless RGB capture opts in."""
        from physbooth._engine.blender_resources import apply_blender_threads
        apply_blender_threads(self.scene)
        from contextlib import nullcontext
        from physbooth._engine.camera_motion import motion_settings
        context = nullcontext() if motion_blur else motion_settings(self.scene)
        from physbooth._engine.render_denoising import denoising_device
        with context, denoising_device(self.scene) as denoise:
            self._last_denoising_device = dict(denoise)
            try:
                result = bpy.ops.render.render(write_still=write_still)
            except RuntimeError:
                with bpy.context.temp_override(scene=self.scene):
                    result = bpy.ops.render.render(write_still=write_still)
            if not result or "FINISHED" not in result:
                raise RuntimeError(f"Blender render did not finish: {result!r}")

    def _calculate_luminance_from_image(self, image: bpy.types.Image) -> float:
        """Calculate average luminance from an image."""
        image.pixels.update()

        width = image.size[0]
        height = image.size[1]
        channels = image.channels

        if width == 0 or height == 0:
            raise RuntimeError(f"Image has zero dimensions: {width}x{height}")

        pixels = image.pixels[:]
        num_pixels = len(pixels) // channels

        if num_pixels == 0:
            raise RuntimeError(
                f"Image has no pixels. Size: {width}x{height}, "
                f"Channels: {channels}, Buffer length: {len(pixels)}"
            )
        pixel_array = np.asarray(pixels, dtype=np.float32).reshape(num_pixels, channels)
        rgb = pixel_array[:, :3]
        weights = np.asarray((0.2126, 0.7152, 0.0722), dtype=np.float32)
        luminance = rgb @ weights
        return float(np.mean(luminance))

    def _ensure_meter_output_paths(self) -> Tuple[str, str]:
        """Lazily create a reusable temp output path for point-meter renders."""
        if self._meter_temp_dir is None:
            self._meter_temp_dir = tempfile.mkdtemp(prefix="blender_meter_")
            self._meter_output_base = os.path.join(self._meter_temp_dir, "meter")
            self._meter_output_path = self._meter_output_base + ".exr"
        assert self._meter_output_base is not None
        assert self._meter_output_path is not None
        return self._meter_output_base, self._meter_output_path

    @staticmethod
    def _resolve_meter_samples(
        *,
        requested_samples: int,
        border_area_ratio: float,
    ) -> int:
        """Choose a conservative Cycles sample count for point metering."""
        if border_area_ratio <= 0.01:
            cap = 8
        elif border_area_ratio <= 0.04:
            cap = 16
        else:
            cap = 32
        return max(1, min(int(requested_samples), cap))

    @staticmethod
    def _render_file_extension(file_format: str) -> str:
        """Return the expected file extension for a Blender image format."""
        extension_map = {
            "PNG": ".png",
            "JPEG": ".jpg",
            "OPEN_EXR": ".exr",
            "TIFF": ".tif",
            "BMP": ".bmp",
        }
        return extension_map.get(file_format.upper(), ".png")

    @staticmethod
    def _resolve_scaled_resolution(
        target_resolution: Tuple[int, int],
        render_scale: float,
    ) -> Tuple[int, int]:
        """Return the internal render size for the given target/scale."""
        if render_scale >= 1.0:
            return target_resolution

        return (
            max(1, int(round(target_resolution[0] * render_scale))),
            max(1, int(round(target_resolution[1] * render_scale))),
        )

    def _upscale_rendered_image(
        self,
        source_path: str,
        output_path: str,
        *,
        target_resolution: Tuple[int, int],
        file_format: str,
        use_transparency: bool,
        resample_filter: str = "BILINEAR",
    ) -> None:
        """Resize a rendered image to the caller's requested resolution."""
        if resample_filter.upper() != "BILINEAR":
            raise ValueError(f"Unsupported image resample filter: {resample_filter}")

        image = bpy.data.images.load(source_path)
        try:
            image.scale(target_resolution[0], target_resolution[1])
            image.filepath_raw = output_path
            image.file_format = file_format.upper()
            if use_transparency:
                image.alpha_mode = "STRAIGHT"
            image.save()
        finally:
            bpy.data.images.remove(image)

    def _store_frame_settings(self):
        return {name: getattr(self.scene.render, name) for name in (
            "resolution_percentage", "use_border", "use_crop_to_border",
            "border_min_x", "border_max_x", "border_min_y", "border_max_y",
        )}

    def _set_full_frame(self):
        self.scene.render.use_border = False
        self.scene.render.use_crop_to_border = False
        self.scene.render.resolution_percentage = 100

    def _restore_frame_settings(self, snapshot):
        for name, value in snapshot.items():
            setattr(self.scene.render, name, value)

    def _store_render_settings(self) -> dict:
        settings = {
            "filepath": self.scene.render.filepath,
            "use_border": self.scene.render.use_border,
            "use_crop_to_border": self.scene.render.use_crop_to_border,
            "border_min_x": self.scene.render.border_min_x,
            "border_max_x": self.scene.render.border_max_x,
            "border_min_y": self.scene.render.border_min_y,
            "border_max_y": self.scene.render.border_max_y,
            "file_format": self.scene.render.image_settings.file_format,
            "color_mode": self.scene.render.image_settings.color_mode,
            "view_transform": self.scene.view_settings.view_transform,
            "view_exposure": self.scene.view_settings.exposure,
            "view_gamma": self.scene.view_settings.gamma,
            "use_compositing": self.scene.render.use_compositing,
            "use_sequencer": self.scene.render.use_sequencer,
        }

        if self.scene.render.engine == "CYCLES":
            settings["cycles_samples"] = self.scene.cycles.samples
            settings["cycles_use_denoising"] = self.scene.cycles.use_denoising
            settings["cycles_denoiser"] = getattr(self.scene.cycles, "denoiser", None)
            settings["cycles_preview_denoiser"] = getattr(
                self.scene.cycles, "preview_denoiser", None
            )
            settings["cycles_time_limit"] = getattr(self.scene.cycles, "time_limit", None)

        return settings

    def _restore_render_settings(self, settings: dict) -> None:
        self.scene.render.filepath = settings["filepath"]
        self.scene.render.use_border = settings["use_border"]
        self.scene.render.use_crop_to_border = settings["use_crop_to_border"]
        self.scene.render.border_min_x = settings["border_min_x"]
        self.scene.render.border_max_x = settings["border_max_x"]
        self.scene.render.border_min_y = settings["border_min_y"]
        self.scene.render.border_max_y = settings["border_max_y"]
        self.scene.render.image_settings.file_format = settings["file_format"]
        self.scene.render.image_settings.color_mode = settings["color_mode"]
        self.scene.view_settings.view_transform = settings["view_transform"]
        self.scene.view_settings.exposure = settings["view_exposure"]
        self.scene.view_settings.gamma = settings["view_gamma"]
        self.scene.render.use_compositing = settings["use_compositing"]
        self.scene.render.use_sequencer = settings["use_sequencer"]

        if self.scene.render.engine == "CYCLES":
            self.scene.cycles.samples = settings["cycles_samples"]
            self.scene.cycles.use_denoising = settings["cycles_use_denoising"]
            if (
                "cycles_denoiser" in settings
                and settings["cycles_denoiser"] is not None
                and hasattr(self.scene.cycles, "denoiser")
            ):
                self.scene.cycles.denoiser = settings["cycles_denoiser"]
            if (
                "cycles_preview_denoiser" in settings
                and settings["cycles_preview_denoiser"] is not None
                and hasattr(self.scene.cycles, "preview_denoiser")
            ):
                self.scene.cycles.preview_denoiser = settings["cycles_preview_denoiser"]
            if (
                "cycles_time_limit" in settings
                and settings["cycles_time_limit"] is not None
                and hasattr(self.scene.cycles, "time_limit")
            ):
                self.scene.cycles.time_limit = settings["cycles_time_limit"]

    def adjust_exposure(self, ev100: float, target_gray: float = 0.18) -> None:
        from physbooth._engine.camera_exposure import physical_enabled, resolve_scene
        if physical_enabled(self.scene):
            # Existing radiance EV calibration is retained. Target gray shifts
            # the meter reference rather than adding a second photon multiplier.
            resolve_scene(self.scene, meter_ev100=ev100 + math.log2(.18/target_gray))
            return
        exposure = math.log2(target_gray) + self._EV_CALIBRATION - ev100
        self.set_exposure(exposure)

    def get_exposure(self) -> float:
        from physbooth._engine.camera_exposure import physical_enabled, read_state, exposure_ev
        if physical_enabled(self.scene):
            return exposure_ev(read_state(self.scene)["shutter_seconds"], self.scene.camera.data.dof.aperture_fstop)
        return self.scene.view_settings.exposure

    def set_exposure(self, exposure: float) -> None:
        from physbooth._engine.camera_exposure import physical_enabled
        if physical_enabled(self.scene):
            raise ValueError('Physical capture uses camera mode, ISO, aperture and configured shutter controls')
        self.scene.view_settings.exposure = self._clamp_exposure(exposure)

    def reset_exposure_compensation(self):
        """Lighting handoff: zero compensation, not an arbitrary RGB gain."""
        from physbooth._engine.camera_exposure import physical_enabled, read_state, write_state, resolve_scene
        if not physical_enabled(self.scene):
            self.set_exposure(0.)
            return
        state = read_state(self.scene)
        state["exposure_compensation_ev"] = 0.
        write_state(self.scene, state)
        resolve_scene(self.scene)

    @classmethod
    def _clamp_exposure(cls, exposure: float) -> float:
        exposure_value = float(exposure)
        return max(cls._MIN_EXPOSURE_EV, min(exposure_value, cls._MAX_EXPOSURE_EV))

    def _apply_render_preset(self, preset: RenderPreset) -> dict:
        """Apply a RenderPreset to the scene and return a snapshot of the
        previous state so it can be fully restored by _restore_render_preset()."""
        available_engines = set(self.scene.render.bl_rna.properties["engine"].enum_items.keys())
        resolved_engine = _resolve_render_engine(preset.engine, available_engines)
        snapshot = {
            "engine": self.scene.render.engine,
            "use_simplify": self.scene.render.use_simplify,
            "simplify_subdivision_render": self.scene.render.simplify_subdivision_render,
            # Capture all engine settings up-front so restore is always safe
            "cycles_samples": self.scene.cycles.samples,
            "cycles_device": self.scene.cycles.device,
            "cycles_use_denoising": self.scene.cycles.use_denoising,
            "cycles_denoiser": getattr(self.scene.cycles, "denoiser", None),
            "cycles_preview_denoiser": getattr(self.scene.cycles, "preview_denoiser", None),
            "cycles_blur_glossy": self.scene.cycles.blur_glossy,
            "cycles_caustics_reflective": self.scene.cycles.caustics_reflective,
            "cycles_caustics_refractive": self.scene.cycles.caustics_refractive,
            "cycles_use_fast_gi": self.scene.cycles.use_fast_gi,
            "cycles_max_bounces": getattr(self.scene.cycles, "max_bounces", None),
            "cycles_time_limit": getattr(self.scene.cycles, "time_limit", None),
            "eevee_samples": getattr(self.scene.eevee, "taa_render_samples", None),
            "eevee_use_ssr": getattr(self.scene.eevee, "use_ssr", None),
            "eevee_use_ssao": getattr(self.scene.eevee, "use_ssao", None),
            "workbench_color_type": self.scene.display.shading.color_type,
            "workbench_light": self.scene.display.shading.light,
        }
        for field in ("diffuse_bounces", "sample_clamp_direct", "sample_clamp_indirect"):
            snapshot[f"cycles_{field}"] = getattr(self.scene.cycles, field, None)

        try:
            _set_if_changed(self.scene.render, 'engine', resolved_engine)

            if resolved_engine == "BLENDER_WORKBENCH":
                _set_if_changed(self.scene.display.shading, 'color_type', preset.workbench_color_type)
                _set_if_changed(self.scene.display.shading, 'light', preset.workbench_light)
            elif resolved_engine in _EEVEE_ENGINES:
                if hasattr(self.scene.eevee, "taa_render_samples"):
                    _set_if_changed(self.scene.eevee, 'taa_render_samples', preset.eevee_samples)
                if hasattr(self.scene.eevee, "use_ssr"):
                    _set_if_changed(self.scene.eevee, 'use_ssr', preset.eevee_use_ssr)
                if hasattr(self.scene.eevee, "use_ssao"):
                    _set_if_changed(self.scene.eevee, 'use_ssao', preset.eevee_use_ssao)
            elif resolved_engine == "CYCLES":
                _set_if_changed(self.scene.cycles, 'samples', preset.cycles_samples)
                requested_device = ('CPU' if os.environ.get('PHYSBOOTH_BLENDER_DEVICE') == 'cpu' else preset.cycles_device)
                _set_if_changed(self.scene.cycles, 'device', requested_device)
                _set_if_changed(self.scene.cycles, 'use_denoising', preset.cycles_use_denoising)
                if preset.cycles_use_denoising:
                    if hasattr(self.scene.cycles, "denoiser"):
                        _set_if_changed(self.scene.cycles, 'denoiser', preset.cycles_denoiser)
                    if hasattr(self.scene.cycles, "preview_denoiser"):
                        _set_if_changed(self.scene.cycles, 'preview_denoiser', preset.cycles_denoiser)

                if hasattr(preset, "cycles_use_reflective_caustics"):
                    _set_if_changed(self.scene.cycles, 'caustics_reflective', preset.cycles_use_reflective_caustics)
                    _set_if_changed(self.scene.cycles, 'caustics_refractive', preset.cycles_use_refractive_caustics)
                    _set_if_changed(self.scene.cycles, 'use_fast_gi', preset.cycles_use_fast_gi)
                if hasattr(self.scene.cycles, "max_bounces"):
                    _set_if_changed(self.scene.cycles, 'max_bounces', int(preset.cycles_max_bounces))
                if hasattr(self.scene.cycles, "time_limit"):
                    _set_if_changed(self.scene.cycles, 'time_limit', float(preset.cycles_time_limit))
                for field in ("diffuse_bounces", "sample_clamp_direct", "sample_clamp_indirect"):
                    value = getattr(preset, f"cycles_{field}")
                    if value is not None and hasattr(self.scene.cycles, field):
                        _set_if_changed(self.scene.cycles, field, value)

            _set_if_changed(self.scene.render, 'use_simplify', preset.use_simplify)
            if preset.use_simplify:
                _set_if_changed(self.scene.render, 'simplify_subdivision_render', preset.simplify_subdivision_render)

        except Exception:
            # Assignment can fail halfway through (e.g. an unavailable denoiser).
            # Restore even when the caller never received the snapshot.
            self._restore_render_preset(snapshot)
            raise

        return snapshot

    def _restore_render_preset(self, snapshot: dict) -> None:
        """Restore engine settings from a snapshot produced by _apply_render_preset()."""
        _set_if_changed(self.scene.render, 'engine', snapshot["engine"])
        _set_if_changed(self.scene.render, 'use_simplify', snapshot["use_simplify"])
        _set_if_changed(self.scene.render, 'simplify_subdivision_render', snapshot["simplify_subdivision_render"])
        _set_if_changed(self.scene.cycles, 'samples', snapshot["cycles_samples"])
        _set_if_changed(self.scene.cycles, 'device', snapshot["cycles_device"])
        _set_if_changed(self.scene.cycles, 'use_denoising', snapshot["cycles_use_denoising"])
        if (
            "cycles_denoiser" in snapshot
            and snapshot["cycles_denoiser"] is not None
            and hasattr(self.scene.cycles, "denoiser")
        ):
            _set_if_changed(self.scene.cycles, 'denoiser', snapshot["cycles_denoiser"])
        if (
            "cycles_preview_denoiser" in snapshot
            and snapshot["cycles_preview_denoiser"] is not None
            and hasattr(self.scene.cycles, "preview_denoiser")
        ):
            _set_if_changed(self.scene.cycles, 'preview_denoiser', snapshot["cycles_preview_denoiser"])

        if "cycles_blur_glossy" in snapshot:
            _set_if_changed(self.scene.cycles, 'blur_glossy', snapshot["cycles_blur_glossy"])
            _set_if_changed(self.scene.cycles, 'caustics_reflective', snapshot["cycles_caustics_reflective"])
            _set_if_changed(self.scene.cycles, 'caustics_refractive', snapshot["cycles_caustics_refractive"])
            _set_if_changed(self.scene.cycles, 'use_fast_gi', snapshot["cycles_use_fast_gi"])
        if (
            "cycles_max_bounces" in snapshot
            and snapshot["cycles_max_bounces"] is not None
            and hasattr(self.scene.cycles, "max_bounces")
        ):
            _set_if_changed(self.scene.cycles, 'max_bounces', snapshot["cycles_max_bounces"])
        if (
            "cycles_time_limit" in snapshot
            and snapshot["cycles_time_limit"] is not None
            and hasattr(self.scene.cycles, "time_limit")
        ):
            _set_if_changed(self.scene.cycles, 'time_limit', snapshot["cycles_time_limit"])
        for field in ("diffuse_bounces", "sample_clamp_direct", "sample_clamp_indirect"):
            value = snapshot.get(f"cycles_{field}")
            if value is not None and hasattr(self.scene.cycles, field):
                _set_if_changed(self.scene.cycles, field, value)
            
        if hasattr(self.scene.eevee, "taa_render_samples") and snapshot["eevee_samples"] is not None:
            _set_if_changed(self.scene.eevee, 'taa_render_samples', snapshot["eevee_samples"])
        if hasattr(self.scene.eevee, "use_ssr") and snapshot["eevee_use_ssr"] is not None:
            _set_if_changed(self.scene.eevee, 'use_ssr', snapshot["eevee_use_ssr"])
        if hasattr(self.scene.eevee, "use_ssao") and snapshot["eevee_use_ssao"] is not None:
            _set_if_changed(self.scene.eevee, 'use_ssao', snapshot["eevee_use_ssao"])
        _set_if_changed(self.scene.display.shading, 'color_type', snapshot["workbench_color_type"])
        _set_if_changed(self.scene.display.shading, 'light', snapshot["workbench_light"])

    def render_image(
        self,
        filepath: str,
        resolution: Optional[Tuple[int, int]] = None,
        file_format: str = "PNG",
        samples: Optional[int] = None,
        use_transparency: bool = False,
        preset: Optional[RenderPreset] = None,
    ) -> str:
        """Render the scene to *filepath*.

        Camera RGB uses the default-on single-exposure sensor configured in
        ``camera_capture``. Explicit HDR/EXR output and radiance metering bypass
        it. Disabled simulation retains the scene's existing display pipeline.

        Args:
            filepath: Destination path (extension may be omitted; it is
                derived from *file_format*).
            resolution: ``(width, height)`` in pixels.  Keeps the scene
                resolution when ``None``.
            file_format: Blender image format token (``"PNG"``, ``"JPEG"``,
                ``"OPEN_EXR"``, ``"TIFF"``, ``"BMP"``).
            samples: Override the sample count for the active / preset
                engine.  When ``None`` the preset value (or the current scene
                value) is used.
            use_transparency: Enable film transparency (alpha pass).
            preset: A :class:`~utils.configs.RenderPreset` that controls the
                render engine and its quality settings.  When ``None`` the
                scene's current engine settings are used unchanged.  Preset
                settings are restored after the render completes.

        Returns:
            Absolute path of the written image file.
        """
        if self.camera is None:
            raise RuntimeError("No active camera set for the scene")

        # --- snapshot output-related settings (always restored) ---
        output_snapshot = {
            "filepath": self.scene.render.filepath,
            "resolution_x": self.scene.render.resolution_x,
            "resolution_y": self.scene.render.resolution_y,
            "resolution_percentage": self.scene.render.resolution_percentage,
            "file_format": self.scene.render.image_settings.file_format,
            "color_mode": self.scene.render.image_settings.color_mode,
            "color_depth": self.scene.render.image_settings.color_depth,
            "film_transparent": self.scene.render.film_transparent,
            "cycles_samples": self.scene.cycles.samples,
            "eevee_samples": getattr(self.scene.eevee, "taa_render_samples", None),
        }

        frame_snapshot = self._store_frame_settings()
        # --- apply preset (engine + quality), capture its own snapshot ---
        preset_snapshot = self._apply_render_preset(preset) if preset is not None else None

        try:
            output_path = Path(filepath)
            output_path.parent.mkdir(parents=True, exist_ok=True)
            filepath_no_ext = str(output_path.with_suffix(""))
            file_format_upper = file_format.upper()
            extension = self._render_file_extension(file_format_upper)
            final_output_path = os.path.abspath(filepath_no_ext + extension)
            target_resolution = resolution or (
                self.scene.render.resolution_x,
                self.scene.render.resolution_y,
            )
            render_scale = (
                preset.image_render_scale
                if preset is not None and file_format_upper != "OPEN_EXR"
                else 1.0
            )
            internal_resolution = self._resolve_scaled_resolution(
                target_resolution,
                render_scale,
            )
            needs_upscale = (
                render_scale < 1.0 and internal_resolution != target_resolution
            )
            temp_render_dir = None
            render_filepath_no_ext = filepath_no_ext
            if needs_upscale:
                temp_render_dir = tempfile.mkdtemp(prefix="blender_render_upscale_")
                render_filepath_no_ext = str(Path(temp_render_dir) / "draft_render")

            self.scene.render.filepath = render_filepath_no_ext

            self.scene.render.resolution_x = target_resolution[0]
            self.scene.render.resolution_y = target_resolution[1]
            self._set_full_frame()
            if needs_upscale:
                self.scene.render.resolution_percentage = max(
                    1,
                    int(round(render_scale * 100)),
                )

            self.scene.render.image_settings.file_format = file_format_upper
            self.scene.render.film_transparent = use_transparency

            # samples arg overrides whatever the preset (or scene) set
            if samples is not None:
                if self.scene.render.engine == "CYCLES":
                    self.scene.cycles.samples = samples
                elif self.scene.render.engine in _EEVEE_ENGINES:
                    self.scene.eevee.taa_render_samples = samples

            rendered_output_path = os.path.abspath(render_filepath_no_ext + extension)
            from physbooth._engine.camera_capture import scene_capture_settings, render_sensor_image
            if file_format_upper not in {"OPEN_EXR", "OPEN_EXR_MULTILAYER", "HDR"} and scene_capture_settings(self.scene)["enabled"]:
                diagnostics = render_sensor_image(self, rendered_output_path)
                from physbooth._engine.camera_readout import capture_camera_readout
                diagnostics["camera_state"] = capture_camera_readout(self.scene, diagnostics)
                # Capture diagnostics are artifacts, never an unrestricted RGB
                # observation. No additional scene render or checkpoint.
                import json
                Path(final_output_path + ".capture.json").write_text(json.dumps(diagnostics, indent=2))
            else:
                self._render_with_context()
            if needs_upscale:
                self._upscale_rendered_image(
                    rendered_output_path,
                    final_output_path,
                    target_resolution=target_resolution,
                    file_format=file_format_upper,
                    use_transparency=use_transparency,
                    resample_filter=(
                        preset.image_resample_filter if preset is not None else "BILINEAR"
                    ),
                )
            return final_output_path

        finally:
            # Restore engine / quality settings first, then output settings
            if preset_snapshot is not None:
                self._restore_render_preset(preset_snapshot)

            self._restore_frame_settings(frame_snapshot)
            self.scene.render.filepath = output_snapshot["filepath"]
            self.scene.render.resolution_x = output_snapshot["resolution_x"]
            self.scene.render.resolution_y = output_snapshot["resolution_y"]
            self.scene.render.resolution_percentage = output_snapshot["resolution_percentage"]
            self.scene.render.image_settings.file_format = output_snapshot["file_format"]
            self.scene.render.image_settings.color_mode = output_snapshot["color_mode"]
            self.scene.render.image_settings.color_depth = output_snapshot["color_depth"]
            self.scene.render.film_transparent = output_snapshot["film_transparent"]
            self.scene.cycles.samples = output_snapshot["cycles_samples"]
            if output_snapshot["eevee_samples"] is not None:
                self.scene.eevee.taa_render_samples = output_snapshot["eevee_samples"]
            if "temp_render_dir" in locals() and temp_render_dir is not None:
                shutil.rmtree(temp_render_dir, ignore_errors=True)
