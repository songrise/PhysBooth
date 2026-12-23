"""Single-exposure RGB sensor approximation, independent of Blender.

Exposure is applied before charge saturation. The output uses a fixed global
curve with a smooth, SNR10-anchored shadow toe; the default single-frame Bayer ISP
adds demosaicing and noise-aware filtering. The older RGB approximation is opt-in.
No HDR merge or shadow recovery.
These are reference-ISO profiles, not complete emulators of individual cameras.

Oracle is a synthetic linear full-frame detector. Only its ISP borrows the
default display curve and middle-gray normalization. It has no charge limit,
noise, or ADC. Physical exposure and optical image formation still apply.

Sony DSC-RX100M7, 14-bit RN_e data at ISO 100. Read noise is
2**1.64 electrons. Use the estimated full well and a nominal Sony
512 DN black pedestal. The common ISP does not reproduce a Sony JPEG.
https://www.photonstophotos.net/Charts/RN_e.htm#Sony%20DSC-RX100M7_14
https://helpguide.sony.net/dsc/1920/v1/en/contents/TP0002392811.html

Fujifilm GFX100S II, Photons to Photos 16-bit RN_e series. ISO 100
corresponds to x=5, y=1.79 log2 electrons (3.46 e-). Adopt the series'
estimated full well and a nominal 4096 DN pedestal. Like other bodies,
use a single reference ISO, the common gain model and the render grid.
https://www.photonstophotos.net/Charts/RN_e.htm#FujiFilm%20GFX%20100S%20II_16
https://www.fujifilm-x.com/global/products/cameras/gfx100s-ii/specifications/

Canon EOS profiles use the 14-bit ISO 100 series, normal stills. The
Photons to Photos RN_e chart stores y = log2(input-referred electrons).
R5/R7 use 2**2.05 and 2**1.99 with the corresponding series' estimated
full-well capacities. The 2048 DN pedestal is a nominal model assumption.
https://www.photonstophotos.net/Charts/RN_e.htm#Canon%20EOS%20R5_14,Canon%20EOS%20R7_14
https://clarkvision.com/reviews/evaluation-canon-r5/
https://clarkvision.com/reviews/evaluation-canon-r7/
https://downloads.canon.com/nw/camera/products/eos/product-1/pdfs/EOSR5_specifications_FINAL_10.20.2020.pdf
https://cam.start.canon/en/C005/manual/html/UG-10_Reference_0100.html
"""
from physbooth.profiling import span as _timed
from .._legacy import read_property
from dataclasses import asdict, dataclass
import math
import json
from typing import Mapping

import numpy as np

MODEL_VERSION = 16


@dataclass(frozen=True)
class SensorProfile:
    name: str
    description: str
    full_well_e: float
    read_noise_e: float
    adc_bits: int
    highlight_headroom_ev: float = 3.0
    minimum_usable_snr: float = 10.0
    sensor_width_mm: float = 35.8
    sensor_height_mm: float = 23.9
    adc_black_level_dn: int = 0
    measurement_iso: int = 100
    source: str = ""
    capacity_basis: str = "ADC-range estimate"

    @property
    def usable_adc_codes(self):
        return (2**self.adc_bits - 1) - self.adc_black_level_dn

    @property
    def minimum_usable_signal_e(self):
        # SNR = N / sqrt(N + read_noise^2 + ADC_step^2/12).
        # Solve for N at the fixed usable threshold, including shot noise.
        step = self.full_well_e / self.usable_adc_codes
        variance = self.read_noise_e**2 + step**2 / 12
        snr_squared = self.minimum_usable_snr**2
        return (snr_squared + math.sqrt(snr_squared**2 + 4 * snr_squared * variance)) / 2

    @property
    def usable_dr_ev(self):
        return math.log2(self.full_well_e / self.minimum_usable_signal_e)

    @property
    def engineering_dr_ev(self):
        # Include ideal ADC quantization noise; this is an SNR~1 engineering
        # range, not a usable photographic range or a JPEG latitude claim.
        step = self.full_well_e / self.usable_adc_codes
        return math.log2(self.full_well_e / math.hypot(self.read_noise_e, step / math.sqrt(12)))


@dataclass(frozen=True)
class OracleSensorProfile:
    name: str = "oracle"
    description: str = "Ideal linear full-frame detector"
    sensor_width_mm: float = 36.
    sensor_height_mm: float = 24.
    full_well_e: None = None
    read_noise_e: float = 0.
    adc_bits: None = None


PROFILES = {
    "oracle": OracleSensorProfile(),
    # Rounded estimate from original ILCE-7 ISO100 PTC: 1.308 DN read noise,
    # 3.593 e-/DN, 14 bits. Full well assumes a usable full ADC code range.
    # RAW black offset 512 DN: rawspeed cameras.xml, Sony ILCE-7. Retain the
    # existing charge-capacity estimate and ideal 14-bit ADC upper endpoint.
    "sony_a7": SensorProfile("sony_a7", "Original Sony A7-inspired, ISO100", 58864., 4.70, 14,
                            adc_black_level_dn=512),
    # Original ILCE-6000 ISO100 PTC: 2.698 DN read noise, 2.686 e-/DN,
    # 14 bits. Rounded read noise is 7.25 e-; capacity is an ADC-range
    # estimate, 2.686 * (2**14 - 1), using the same assumption as sony_a7.
    # Source: https://www.photonstophotos.net/Charts/PTC.htm#Sony%20ILCE-6000
    "sony_a6000": SensorProfile("sony_a6000", "Sony A6000-inspired APS-C, ISO100 (estimated)", 44005., 7.25, 14,
                                sensor_width_mm=23.5, sensor_height_mm=15.6, adc_black_level_dn=512),
    "sony_rx100_vii": SensorProfile(
        "sony_rx100_vii", "Sony RX100 VII-inspired compact, ISO100",
        12338., 3.12, 14, sensor_width_mm=13.2, sensor_height_mm=8.8,
        adc_black_level_dn=512,
        source="https://www.photonstophotos.net/Charts/RN_e.htm#Sony%20DSC-RX100M7_14",
        capacity_basis="Photons to Photos estimated full well"),
    "fuji_gfx100s_ii": SensorProfile(
        "fuji_gfx100s_ii", "Fujifilm GFX100S II-inspired medium format, ISO100",
        41871., 3.46, 16, sensor_width_mm=43.8, sensor_height_mm=32.9,
        adc_black_level_dn=4096,
        source="https://www.photonstophotos.net/Charts/RN_e.htm#FujiFilm%20GFX%20100S%20II_16",
        capacity_basis="Photons to Photos estimated full well"),
    "canon_r5": SensorProfile("canon_r5", "Canon EOS R5-inspired full frame, ISO100",
                              49605., 4.14, 14, sensor_width_mm=36., sensor_height_mm=24.,
                              adc_black_level_dn=2048,
                              source="https://www.photonstophotos.net/Charts/RN_e.htm#Canon%20EOS%20R5_14",
                              capacity_basis="Photons to Photos estimated full well"),
    "canon_r7": SensorProfile("canon_r7", "Canon EOS R7-inspired APS-C, ISO100",
                              25499., 3.97, 14, sensor_width_mm=22.3, sensor_height_mm=14.8,
                              adc_black_level_dn=2048,
                              source="https://www.photonstophotos.net/Charts/RN_e.htm#Canon%20EOS%20R7_14",
                              capacity_basis="Photons to Photos estimated full well"),
    # Ruiz et al., JBO 28(8), 086003 (2023), section 2.2 / figure 6:
    # ISO400 RAW, 0.52 DN/e-, read noise 3.4 DN, black 527, clip 4095.
    # This is an effective RAW clipping capacity at the measured gain, not
    # an independently measured physical full well. We adopt these values at
    # model gain 1 (ISO100); extrapolation across ISO is explicitly approximate.
    "apple_iphone_11": SensorProfile("apple_iphone_11", "iPhone 11 wide RAW-inspired, Ruiz et al. 2023 (ISO400 measurements; ISO gain approximated)",
                                (4095 - 527) / .52, 3.4 / .52, 12,
                                sensor_width_mm=5.64, sensor_height_mm=4.23,
                                adc_black_level_dn=527, measurement_iso=400,
                                source="https://doi.org/10.1117/1.JBO.28.8.086003",
                                capacity_basis="effective RAW clipping charge at ISO400; adopted at model ISO100"),
}


def capture_settings(value=None):
    """Normalize the optional config without mutating it; invalid config fails early."""
    if value is None:
        value = {}
    if not isinstance(value, Mapping):
        raise ValueError("camera_capture must be a mapping")
    extra = set(value) - {"enabled", "sensor", "profile", "noise", "seed", "exposure_model", "shutter_min_seconds", "shutter_max_seconds", "auto_exposure_metering", "motion_blur", "handheld_blur", "isp", "mode", "lens", "shutter_speeds", "flash", "filters"}
    if extra:
        raise ValueError("Unknown camera_capture options: " + ", ".join(sorted(extra)))
    sensor = value.get("sensor", True)
    body = value.get("profile", "sony_a7")
    result = dict(enabled=value.get("enabled", True), sensor=sensor, profile=body,
                  noise=value.get("noise", sensor), seed=value.get("seed", 0),
                  exposure_model=value.get("exposure_model", "physical"),
                  auto_exposure_metering=value.get("auto_exposure_metering", "center" if body in ("sony_a6000", "apple_iphone_11") else "matrix"),
                  motion_blur=value.get("motion_blur", False))
    if not isinstance(result["profile"], str):
        raise ValueError("camera_capture.profile must be a profile name")
    if result["profile"] not in PROFILES:
        raise ValueError(f"camera_capture.profile must be one of {tuple(PROFILES)}")
    for key in ("enabled", "sensor", "noise", "motion_blur"):
        if not isinstance(result[key], bool):
            raise ValueError("camera_capture." + key + " must be boolean")
    if isinstance(result["seed"], bool) or not isinstance(result["seed"], int) or result["seed"] < 0:
        raise ValueError("camera_capture.seed must be a nonnegative integer")
    if not isinstance(result["exposure_model"], str) or result["exposure_model"] not in {"physical", "legacy"}:
        raise ValueError("camera_capture.exposure_model must be physical or legacy")
    from physbooth._engine.camera_isp import isp_settings
    # Disabled simulation bypasses ISP. Selecting legacy exposure is itself an
    # explicit old-path choice; an explicit incompatible ISP request still fails.
    result['isp'] = isp_settings(value.get('isp'),
        default_enabled=sensor and result['enabled'] and result['exposure_model'] == 'physical')
    if body == "oracle":
        result["noise"] = False
    if not sensor and (result['noise'] or result['isp']['enabled']):
        raise ValueError("Sensor noise and ISP require an enabled sensor")
    result['handheld_blur'] = value.get('handheld_blur', result['enabled'] and result['exposure_model'] == 'physical')
    if type(result['handheld_blur']) is not bool:
        raise ValueError('camera_capture.handheld_blur must be boolean')
    if result['handheld_blur'] and (not result['enabled'] or result['exposure_model'] != 'physical'):
        raise ValueError('camera_capture.handheld_blur requires enabled physical capture')
    if result["motion_blur"] and (not result["enabled"] or result["exposure_model"] != "physical"):
        raise ValueError("camera_capture.motion_blur requires enabled physical capture")
    if result['isp']['enabled'] and (not result['enabled'] or result['exposure_model'] != 'physical'):
        raise ValueError('camera_capture.isp requires enabled physical capture')
    if result["auto_exposure_metering"] not in ("center", "matrix"):
        raise ValueError("camera_capture.auto_exposure_metering must be center or matrix")
    from physbooth._engine.camera_controls import lens_settings, shutter_settings, shutter_seconds, validate_mode
    from physbooth.optics import filter_names
    result['filters'] = filter_names(value.get("filters"))
    result['lens'] = lens_settings(value.get('lens'), result['profile'])
    result['shutter_speeds'] = shutter_settings(value.get('shutter_speeds'))
    result['shutter_min_seconds'] = shutter_seconds(result['shutter_speeds'][0])
    result['shutter_max_seconds'] = shutter_seconds(result['shutter_speeds'][-1])
    for key in ('shutter_min_seconds','shutter_max_seconds'):
        if key in value and (isinstance(value[key],bool) or not isinstance(value[key],(int,float)) or not math.isclose(value[key],result[key],rel_tol=1e-9)):
            raise ValueError('Configure shutter_speeds; '+key+' must match its endpoints')
    from physbooth._engine.camera_flash import flash_settings
    result['flash'] = flash_settings(value.get('flash'))
    result['mode'] = validate_mode(value.get('mode','A'), result)
    return result


SETTINGS_KEY = "pb_camera_capture_v1"


def scene_capture_settings(scene):
    """One configuration decision shared by capture and physical controls.

    Missing fields use current defaults, including physical exposure and ISP.
    Legacy exposure and the RGB approximation require explicit saved choices.
    """
    raw = read_property(scene, SETTINGS_KEY)
    if raw is None:
        return capture_settings()
    saved = json.loads(raw)
    if not isinstance(saved, dict):
        raise ValueError("Saved camera_capture must be a mapping")
    return capture_settings(saved)


def profile_metadata(settings=None):
    settings = capture_settings(settings)
    profile = PROFILES[settings["profile"]]
    if profile.name == "oracle":
        return dict(model_version=MODEL_VERSION, **settings, parameters=asdict(profile),
                    gain_normalization_iso=100, calibration="synthetic ideal detector",
                    readout="ideal_linear" if settings["sensor"] else "exposure_only")
    return dict(model_version=MODEL_VERSION, **settings, parameters=asdict(profile),
                engineering_dr_ev=profile.engineering_dr_ev,
                minimum_usable_snr=profile.minimum_usable_snr,
                minimum_usable_signal_e=profile.minimum_usable_signal_e,
                usable_dr_ev=profile.usable_dr_ev,
                usable_shadow_floor_ev=profile.highlight_headroom_ev - profile.usable_dr_ev,
                shadow_response="smooth_shared_rgb_gain",
                gain_normalization_iso=100,
                calibration=("approximate ISO100-normalized RGB model using ISO400 iPhone 11 RAW parameters; "
                             "ISO dependence unmeasured; no computational photography"
                             if profile.measurement_iso != 100 else
                             "approximate reference-ISO RGB model; no computational photography"))


def _smooth_shadow_response(fraction, profile):
    """Fixed tone response of measured charge, with a common RGB gain.

    The toe's turnover is the neutral-channel SNR10 signal. It approaches black
    quadratically, with no quality-threshold mask or subtractive black point.
    Rec.709 luminance drives the common gain; its peak-channel response bounds
    that gain to prevent additional gamut clipping. Measured colour ratios
    survive the tone curve, while independent sensor noise still degrades them.
    This approximate display curve is calibrated to the model, not fitted to a
    manufacturer's JPEGs.
    """
    toe_scale = profile.minimum_usable_signal_e / profile.full_well_e
    gray = 2**-profile.highlight_headroom_ev
    middle = gray**2 * (1 + toe_scale) / (gray + toe_scale)
    shoulder = middle * (1 - .18) / (.18 - middle)

    def gain(level):
        toe = level**2 * (1 + toe_scale) / (level + toe_scale)
        brightness = toe * (1 + shoulder) / (toe + shoulder)
        return np.divide(brightness, level, out=np.zeros_like(level), where=level > 0)

    # Avoid short-axis reductions and stacked temporaries on each ISP perturbation.
    # Keep the original float64 Rec.709 products and RGB summation order.
    red, green, blue = np.moveaxis(fraction, -1, 0)
    luminance = np.multiply(red, .2126, dtype=np.float64)
    luminance += np.multiply(green, .7152, dtype=np.float64)
    luminance += np.multiply(blue, .0722, dtype=np.float64)
    peak = np.maximum(np.maximum(red, green), blue).astype(np.float64, copy=False)
    return fraction * np.minimum(gain(luminance), gain(peak))[..., None]


@_timed("sensor.readout")
def _sensor_readout(linear_rgb, *, exposure_ev=0., settings=None, capture_state=None, _rng=None):
    """Shared electron/readout mathematics for RGB or scalar CFA measurements."""
    config = capture_settings(settings)
    rgb = np.asarray(linear_rgb, dtype=np.float64)
    if not math.isfinite(exposure_ev) or abs(exposure_ev) > 64:
        raise ValueError("Sensor exposure must be finite and within +/-64 EV")
    profile = PROFILES[config["profile"]]
    from physbooth._engine.camera_exposure import default_state, exposure_ev as physical_ev, positive, validate_iso, SENSOR_INPUT_SCALE
    state = {**default_state(), "f_stop": 4., **(capture_state or {})}
    physical = config["exposure_model"] == "physical"
    if physical:
        iso = validate_iso(state["iso"])
        exposure_ev = physical_ev(state["shutter_seconds"], state["f_stop"])
    else:
        iso = 100
    input_scale = SENSOR_INPUT_SCALE if physical else 1.0
    rgb = rgb * input_scale
    gain = iso / 100
    if abs(exposure_ev) > 64:
        raise ValueError("Physical exposure must be within +/-64 EV")
    if profile.name == "oracle":
        # No virtual full well or ADC white point. Preserve HDR for the ISP.
        linear = np.maximum(rgb, 0.) * (2**exposure_ev * gain)
        return linear, dict(
            **profile_metadata(config), exposure_ev=float(exposure_ev),
            input_radiance_scale=input_scale, iso=iso, gain_ev=math.log2(gain),
            shutter_seconds=state["shutter_seconds"] if physical else .001,
            f_stop=positive(state["f_stop"], "f_stop"),
            saturated_channel_fraction=0., low_snr_channel_fraction=0.,
            expected_photoelectrons_mean=None)
    white = .18 * 2**profile.highlight_headroom_ev
    # Clip before multiplication to avoid overflow for extremely bright lights.
    exposed = np.minimum(np.maximum(rgb, 0.), white * 100 / 2**exposure_ev) * 2**exposure_ev
    expected = exposed * (profile.full_well_e / white)
    if config["noise"]:
        rng = _rng if _rng is not None else np.random.default_rng(config["seed"])
        charge = rng.poisson(expected).astype(np.float64)
    else:
        charge = expected.copy()
    charge = np.minimum(charge, profile.full_well_e)
    if config["noise"]:
        charge += rng.normal(0., profile.read_noise_e, size=charge.shape)
    codes = profile.usable_adc_codes
    signal_dn = charge * gain / profile.full_well_e * codes
    if physical:
        # Digitize around an actual positive pedestal, then subtract it in
        # floating point. Negative black-subtracted measurements must survive
        # until reconstruction; never rectify read noise before demosaicing.
        black = profile.adc_black_level_dn
        adc = np.rint(np.clip(signal_dn + black, 0., 2**profile.adc_bits - 1))
        fraction = (adc - black) / codes
    else:
        fraction = np.rint(np.clip(signal_dn, 0., codes)) / codes
    adc_step_e = profile.full_well_e / (gain * codes)
    variance = profile.read_noise_e**2 + adc_step_e**2/12
    snr2 = profile.minimum_usable_snr**2
    minimum_signal = (snr2 + math.sqrt(snr2**2 + 4*snr2*variance))/2
    ceiling = min(profile.full_well_e, profile.full_well_e/gain)
    usable = expected >= minimum_signal
    shadow_floor = white * minimum_signal / profile.full_well_e / input_scale
    metadata = profile_metadata(config)
    metadata.update(minimum_usable_signal_e=minimum_signal, usable_dr_ev=math.log2(ceiling/minimum_signal),
                    engineering_dr_ev=math.log2(ceiling/math.sqrt(variance)),
                    usable_shadow_floor_ev=profile.highlight_headroom_ev-math.log2(ceiling/minimum_signal))
    return fraction, dict(
        **metadata, exposure_ev=float(exposure_ev), white_scene_linear_at_ev0=white / input_scale,
        input_radiance_scale=input_scale,
        iso=iso, gain_ev=math.log2(gain), shutter_seconds=state["shutter_seconds"] if physical else .001,
        f_stop=positive(state["f_stop"], "f_stop"), effective_saturation_e=ceiling,
        adc_black_subtracted_signed=physical,
        adc_black_subtracted_min=(-profile.adc_black_level_dn / codes if physical else 0.),
        expected_photoelectrons_mean=float(expected.mean()),
        white_scene_linear_threshold=white / (input_scale * 2**exposure_ev * gain),
        minimum_usable_scene_linear_at_ev0=shadow_floor,
        minimum_usable_scene_linear_threshold=shadow_floor / 2**exposure_ev,
        # Retained aliases describe the SNR10 quality boundary, not hard black.
        shadow_floor_scene_linear_at_ev0=shadow_floor,
        shadow_floor_scene_linear_threshold=shadow_floor / 2**exposure_ev,
        saturated_channel_fraction=float(np.mean(expected >= ceiling)),
        low_snr_channel_fraction=float(np.mean(~usable)),
    )


def _exposure_only(rgb, config, capture_state, exposure_ev, handheld):
    """Apply optical exposure and ISO once, without electronic or ISP processing."""
    from .camera_exposure import SENSOR_INPUT_SCALE, default_state, exposure_ev as physical_ev, validate_iso

    state = {**default_state(), **(capture_state or {})}
    if config["exposure_model"] == "physical":
        exposure_ev = physical_ev(state["shutter_seconds"], state["f_stop"])
        gain = SENSOR_INPUT_SCALE * (validate_iso(state["iso"]) / 100)
    else:
        gain = 1.0
    if abs(exposure_ev) > 64:
        raise ValueError("Physical exposure must be within +/-64 EV")
    # The Standard sRGB output is bounded, even though there is no full well or ADC.
    scale = gain * 2**exposure_ev
    linear = np.clip(rgb, 0, 1 / scale) * scale
    info = dict(config, exposure_ev=exposure_ev, handheld_blur=handheld,
                readout="exposure_only", display_linear_gain=scale)
    return linear.astype(np.float32), info


@_timed("sensor")
def sensor_capture(linear_rgb, *, exposure_ev=0., settings=None, capture_state=None, _rng=None,
                   flash_rgb=None, flash_time_window=None):
    """Capture one integrated linear frame; return display-linear RGB.

    RGB and ISP use the same pedestal-aware electronics. RGB mode keeps three
    independent color measurements; ISP samples one RGGB channel per photosite,
    then reconstructs/filters it. No native-resolution oversampling or spectral
    sensitivity model is inferred. Native motion integration happens upstream;
    handheld drift filters integrated radiance before CFA sampling. Shot/read noise is applied once per captured photosite, never per time sample.
    """
    config = capture_settings(settings)
    rgb = np.asarray(linear_rgb)
    if rgb.ndim < 2 or rgb.shape[-1] != 3:
        raise ValueError('Sensor input must be finite scene-linear RGB (..., 3)')
    if rgb.ndim == 3 and not all(rgb.shape[:2]):
        raise ValueError('Sensor input must be a nonempty image')
    if not math.isfinite(exposure_ev) or abs(exposure_ev) > 64:
        raise ValueError('Sensor exposure must be finite and within +/-64 EV')
    from physbooth._engine.camera_handheld import apply_handheld_blur
    rgb, handheld = apply_handheld_blur(rgb, settings=config, capture_state=capture_state,
                                      sensor_width_mm=PROFILES[config['profile']].sensor_width_mm)
    if flash_rgb is not None:
        flash_rgb = np.asarray(flash_rgb)
        if flash_rgb.shape != rgb.shape or not np.isfinite(flash_rgb).all():
            raise ValueError('Flash radiance must be finite and match the ambient frame')
        if flash_time_window is None:raise ValueError('Flash requires its pulse time window')
        pulse, pulse_blur = apply_handheld_blur(flash_rgb, settings=config, capture_state=capture_state,
            sensor_width_mm=PROFILES[config['profile']].sensor_width_mm, time_window=flash_time_window)
        rgb = rgb + pulse
        handheld['flash_pulse'] = pulse_blur
    optics = None
    if config["enabled"] and rgb.ndim == 3:
        from .camera_optics import apply, parameters
        optics = parameters(config, capture_state or {}, rgb.shape[1])
        rgb = apply(rgb, optics)
    elif config["enabled"]:
        # Independent RGB samples have no image grid for spatial diffusion.
        from physbooth.optics import check_filters
        active = check_filters(capture_state or {}, config["filters"])
        if active["diffusion_filter"]:
            raise ValueError("Diffusion requires a full RGB image")
        rgb = rgb * (2. ** -active["nd_stops"])
    result, metadata = _develop(rgb, config, capture_state, exposure_ev, handheld, _rng, optics)
    if optics is not None:
        fraction = metadata.get("isp", {}).get("lens_shading_ev_fraction", 0.)
        metadata["optics"] = dict(optics, lsc_ev_fraction=fraction,
                                  residual_corner_ev=(1. - fraction) * optics["corner_loss_ev"])
    return result, metadata


def _develop(rgb, config, capture_state, exposure_ev, handheld, _rng, optics):
    if not config['enabled'] or not config['isp']['enabled']:
        rgb = np.asarray(rgb,dtype=np.float64)
        if not np.isfinite(rgb).all():
            raise ValueError('Sensor input must be finite scene-linear RGB (..., 3)')
        if not config['enabled']:
            return rgb.copy(),dict(enabled=False)
        if not config["sensor"]:
            return _exposure_only(rgb, config, capture_state, exposure_ev, handheld)
        if config["profile"] == "oracle":
            # Only the final Standard display is bounded in this path.
            linear, metadata = _sensor_readout(rgb, exposure_ev=exposure_ev, settings=config,
                                               capture_state=capture_state)
            metadata["handheld_blur"] = handheld
            return np.clip(linear, 0., 1., out=linear).astype(np.float32), metadata
        # Retain bounded readout memory for full spatial RGB frames as well.
        if rgb.ndim == 3:
            rng = _rng if _rng is not None else np.random.default_rng(config['seed'])
            output = np.empty(rgb.shape, dtype=np.float32)
            totals = dict(saturated_channel_fraction=0.,low_snr_channel_fraction=0.,expected_photoelectrons_mean=0.)
            for top in range(0,len(rgb),128):
                strip = rgb[top:top+128]
                fraction, metadata = _sensor_readout(strip,exposure_ev=exposure_ev,settings=config,
                                                     capture_state=capture_state,_rng=rng)
                output[top:top+len(strip)] = _smooth_shadow_response(np.maximum(fraction,0),PROFILES[config['profile']])
                for key in totals:
                    totals[key] += metadata[key]*len(strip)/len(rgb)
            metadata.update(totals, handheld_blur=handheld)
            return output, metadata
        fraction, metadata = _sensor_readout(rgb,exposure_ev=exposure_ev,settings=config,
                                             capture_state=capture_state,_rng=_rng)
        metadata['handheld_blur'] = handheld
        # The RGB approximation has no spatial reconstruction. Its final
        # display boundary clips negative values; ISP delays this until MHC/CCM.
        return _smooth_shadow_response(np.maximum(fraction,0),PROFILES[config['profile']]).astype(np.float32),metadata
    from physbooth._engine.camera_isp import capture_isp
    rng = _rng if _rng is not None else np.random.default_rng(config['seed'])
    ideal = config["profile"] == "oracle"
    display = PROFILES["sony_a7" if ideal else config["profile"]]

    def readout(samples, stream):
        raw, meta = _sensor_readout(samples, exposure_ev=exposure_ev, settings=config,
                                    capture_state=capture_state, _rng=stream)
        if ideal:
            # Match common ISP units without imposing its reference body's clip.
            raw /= .18 * 2**display.highlight_headroom_ev
        return raw, meta

    tone = lambda image: _smooth_shadow_response(image, display)
    output, metadata = capture_isp(rgb,config,readout,tone,rng=rng,optics=optics,
                                   wb=(capture_state or {}).get("white_balance"))
    metadata['handheld_blur'] = handheld
    return output, metadata
