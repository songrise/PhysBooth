"""Independent render-state oracle for Blender QA, never imported by the SDK."""


def _read(owner, names):
    return {key: getattr(owner, key) for key in names.split() if hasattr(owner, key)}


def render_snapshot(scene):
    render = scene.render
    return dict(
        camera=scene.camera.name if scene.camera else None,
        frame=[scene.frame_current, scene.frame_subframe],
        output=_read(
            render.image_settings, "file_format color_mode color_depth exr_codec"
        ),
        render=_read(
            render,
            "engine use_simplify simplify_subdivision_render filepath film_transparent "
            "use_file_extension use_compositing use_sequencer compositor_denoise_device "
            "use_motion_blur motion_blur_shutter motion_blur_position",
        ),
        frame_settings=_read(
            render,
            "resolution_x resolution_y resolution_percentage use_border use_crop_to_border "
            "border_min_x border_max_x border_min_y border_max_y",
        ),
        cycles=_read(
            scene.cycles,
            "device samples seed time_limit use_adaptive_sampling use_denoising denoiser "
            "preview_denoiser denoising_use_gpu preview_denoising_use_gpu blur_glossy "
            "caustics_reflective caustics_refractive use_fast_gi max_bounces diffuse_bounces "
            "sample_clamp_direct sample_clamp_indirect",
        ),
        eevee=_read(
            getattr(scene, "eevee", None), "taa_render_samples use_ssr use_ssao"
        ),
        shading=_read(scene.display.shading, "color_type light"),
        display=scene.display_settings.display_device,
        view=_read(
            scene.view_settings, "view_transform look exposure gamma use_curve_mapping"
        ),
        shutter=[
            [list(point.location), point.handle_type]
            for curve in render.motion_blur_shutter_curve.curves
            for point in curve.points
        ],
    )
