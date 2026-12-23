"""Default single-frame Bayer ISP; NumPy only, with bounded spatial tiles.

MHC kernels: Malvar, He & Cutler, ICASSP 2004, Fig. 2.
https://www.microsoft.com/en-us/research/wp-content/uploads/2016/02/Demosaicing_ICASSP04.pdf
The color matrices, WB and denoising are generic approximations, not a measured
Sony/Apple ISP. No temporal fusion, exposure lift or highlight reconstruction.
"""
from physbooth.profiling import span as _timed
from physbooth._lens_shading import LSC_FRACTION
from .camera_optics import shading_strips
from collections.abc import Mapping
import math

import numpy as np

ISP_VERSION = 4
_YCC = np.array([[.2126, .7152, .0722],
                 [-.2126/1.8556, -.7152/1.8556, (1-.0722)/1.8556],
                 [(1-.2126)/1.5748, -.7152/1.5748, -.0722/1.5748]], dtype=np.float32)
_RGB = np.linalg.inv(_YCC).astype(np.float32)
_GREEN = np.array([[0,0,-1,0,0], [0,0,2,0,0], [-1,2,4,2,-1],
                   [0,0,2,0,0], [0,0,-1,0,0]], dtype=np.float32)/8
_HORIZONTAL = np.array([[0,0,.5,0,0], [0,-1,0,-1,0], [-1,4,5,4,-1],
                        [0,-1,0,-1,0], [0,0,.5,0,0]], dtype=np.float32)/8
_OPPOSITE = np.array([[0,0,-1.5,0,0], [0,2,0,2,0], [-1.5,0,6,0,-1.5],
                      [0,2,0,2,0], [0,0,-1.5,0,0]], dtype=np.float32)/8


def isp_settings(value=None, *, default_enabled=True):
    if value is None:
        value = {}
    if not isinstance(value, Mapping):
        raise ValueError('camera_capture.isp must be a mapping')
    extra = set(value)-{'enabled', 'white_balance_gains', 'color_matrix',
                        'luma_denoise', 'chroma_denoise', 'sharpening'}
    if extra:
        raise ValueError('Unknown camera_capture.isp options: '+', '.join(sorted(extra)))
    enabled = value.get('enabled', default_enabled)
    if type(enabled) is not bool:
        raise ValueError('camera_capture.isp.enabled must be boolean')
    result = dict(enabled=enabled)
    for key, default in (('luma_denoise', .25), ('chroma_denoise', .8), ('sharpening', .15)):
        number = value.get(key, default)
        if isinstance(number, bool) or not isinstance(number, (int, float)) or not math.isfinite(number) or not 0 <= number <= 1:
            raise ValueError('camera_capture.isp.'+key+' must be between 0 and 1')
        result[key] = float(number)
    for key, shape, default in (('white_balance_gains', (3,), [1.,1.,1.]),
                                ('color_matrix', (3,3), np.eye(3).tolist())):
        try:
            array = np.asarray(value.get(key, default), dtype=float)
        except (TypeError, ValueError):
            raise ValueError('Invalid camera_capture.isp.'+key) from None
        if array.shape != shape or not np.isfinite(array).all():
            raise ValueError('Invalid camera_capture.isp.'+key)
        if key == 'white_balance_gains' and (np.any(array <= 0) or np.any(array > 16)):
            raise ValueError('ISP white balance gains must be positive and at most 16')
        if key == 'color_matrix' and (np.any(np.abs(array) > 16) or abs(np.linalg.det(array)) < 1e-8):
            raise ValueError('ISP color matrix must be finite, bounded and nonsingular')
        result[key] = array.tolist()
    return result


def _masks(shape, row_offset=0):
    rows = ((np.arange(shape[0])+row_offset) % 2 == 0)[:,None]
    cols = (np.arange(shape[1]) % 2 == 0)[None,:]
    return rows & cols, rows & ~cols, ~rows & cols, ~rows & ~cols


def bayer_sample(rgb, row_offset=0):
    """One charge measurement per photosite; do not divide photon counts by 3."""
    rgb = np.asarray(rgb)
    r, gh, gv, b = _masks(rgb.shape[:2], row_offset)
    return np.where(r, rgb[...,0], np.where(b, rgb[...,2], rgb[...,1]))


def _filter(image, kernel):
    radius = kernel.shape[0]//2
    padded = np.pad(image, ((radius,radius),(radius,radius)), mode='reflect')
    out = np.zeros_like(image, dtype=np.float32)
    height, width = image.shape
    for y, x in zip(*np.nonzero(kernel)):
        out += kernel[y,x]*padded[y:y+height, x:x+width]
    return out


def demosaic(raw, *, row_offset=0, variance=False):
    """MHC reconstruction, or marginal variance with squared linear weights.

    Inter-channel/spatial covariances are not retained in the denoiser's noise
    estimate. The actual demosaiced image naturally retains their correlations.
    """
    r, gh, gv, b = _masks(raw.shape, row_offset)
    kernels = (_GREEN, _HORIZONTAL, _HORIZONTAL.T, _OPPOSITE)
    g, h, v, opposite = (_filter(raw, k*k if variance else k) for k in kernels)
    red = np.where(r, raw, np.where(b, opposite, np.where(gh,h,v)))
    blue = np.where(b, raw, np.where(r, opposite, np.where(gh,v,h)))
    green = np.where(gh | gv, raw, g)
    return np.stack((red,green,blue), axis=-1)


def srgb_encode(rgb):
    x = np.clip(rgb, 0, 1)
    return np.where(x <= .0031308, 12.92*x, 1.055*np.power(x,1/2.4)-.055)


def srgb_decode(rgb):
    x = np.clip(rgb, 0, 1)
    return np.where(x <= .04045, x/12.92, np.power((x+.055)/1.055,2.4))


def _mean(image, radius):
    # Separable box filter, keeping intermediates bounded to one tile.
    size = 2*radius+1
    p = np.pad(image, ((radius,radius),(radius,radius)), mode='reflect')
    vertical = sum(p[y:y+image.shape[0],:] for y in range(size))/size
    return sum(vertical[:,x:x+image.shape[1]] for x in range(size))/size


def _tone_variance(rgb, variance, tone):
    """Local numerical Jacobian of the unchanged tone curve + sRGB encoding."""
    result = np.zeros_like(rgb)
    # Zero variance stays zero. At Oracle HDR levels, float32 can round
    # both finite-difference probes to the same value.
    if not np.any(variance):
        return result
    for channel in range(3):
        plus, minus = rgb.copy(), rgb.copy()
        plus[...,channel] += 1e-4
        minus[...,channel] = np.maximum(0, minus[...,channel]-1e-4)
        span = plus[...,channel]-minus[...,channel]
        derivative = (srgb_encode(tone(plus))-srgb_encode(tone(minus)))/span[...,None]
        result += derivative*derivative*variance[...,channel,None]
    return result


def _process_display(encoded, variance, settings):
    ycc = encoded @ _YCC.T
    ycc_variance = variance @ (_YCC*_YCC).T
    for channel, strength in enumerate((settings['luma_denoise'], settings['chroma_denoise'], settings['chroma_denoise'])):
        if not strength:
            continue
        value = ycc[...,channel]
        mean = _mean(value, 2)
        local_variance = np.maximum(0, _mean(value*value,2)-mean*mean)
        noise = _mean(ycc_variance[...,channel],2)
        blend = strength*np.minimum(1, noise/np.maximum(local_variance,1e-12))
        ycc[...,channel] = value+blend*(mean-value)
    if settings['sharpening']:
        y = ycc[...,0]
        detail = y-_mean(y,1)
        gate = detail*detail/(detail*detail+4*ycc_variance[...,0]+1e-12)
        ycc[...,0] = y+settings['sharpening']*gate*detail
    return np.clip(ycc @ _RGB.T, 0, 1)


def develop(raw, raw_variance, settings, tone, *, tile_rows=128):
    """WB, MHC, CCM, unchanged tone, then generic YCbCr denoise/sharpen.

    Five-row halos cover demosaic(2) + denoise(2) + sharpen(1).
    Bayer phase is global, including odd tile boundaries. No resizing occurs.
    """
    height, width = raw.shape
    output = np.empty((height,width,3), dtype=np.float32)
    matrix = np.asarray(settings['color_matrix'],dtype=np.float32)
    gains = np.asarray(settings['white_balance_gains'],dtype=np.float32)
    post = any(settings[k] for k in ('luma_denoise','chroma_denoise','sharpening'))
    for top in range(0,height,tile_rows):
        bottom = min(height,top+tile_rows)
        lo, hi = max(0,top-5), min(height,bottom+5)
        r, gh, gv, b = _masks((hi-lo,width),lo)
        wb = np.where(r,gains[0],np.where(b,gains[2],gains[1]))
        rgb = np.maximum(0,demosaic(raw[lo:hi]*wb,row_offset=lo) @ matrix.T)
        mapped = np.clip(tone(rgb),0,1)
        if post:
            variance = demosaic(raw_variance[lo:hi]*wb*wb,row_offset=lo,variance=True) @ (matrix*matrix).T
            encoded_variance = _tone_variance(rgb,variance,tone)
            mapped = srgb_decode(_process_display(srgb_encode(mapped),encoded_variance,settings))
        output[top:bottom] = mapped[top-lo:bottom-lo]
    return output


@_timed("sensor.isp")
def capture_isp(linear_rgb, settings, readout, tone, *, rng, optics, wb=None):
    """Apply lens shading correction to signed, black-subtracted CFA samples.

    PhysBooth recovers 80% of the modeled EV loss before WB and demosaicing.
    Source for physical amplitudes and design assumptions: physbooth._lens_shading.
    Estimate variance before correction, then propagate it by squared gain.
    This cannot restore photons or improve the local sensor SNR.
    """
    source = np.asarray(linear_rgb)
    if source.ndim != 3 or source.shape[-1] != 3 or min(source.shape[:2]) < 2:
        raise ValueError('ISP capture requires an HxWx3 image of at least 2x2 photosites')
    height, width = source.shape[:2]
    raw = np.empty((height,width),dtype=np.float32)
    variance = np.empty_like(raw)
    ideal = settings.get("profile") == "oracle"
    totals = dict(saturated_channel_fraction=0., low_snr_channel_fraction=0.)
    if not ideal:
        totals["expected_photoelectrons_mean"] = 0.
    for rows, loss_ev in shading_strips(source.shape, optics):
        sample = bayer_sample(source[rows], rows.start)
        if not np.isfinite(source[rows]).all():
            raise ValueError('Sensor input must be finite scene-linear RGB')
        fraction, metadata = readout(sample,rng)
        if ideal:
            estimate = 0.
        else:
            # Estimate noise from measured samples; never consult clean EXR detail.
            gain = 2**metadata['gain_ev']
            full = metadata['parameters']['full_well_e']
            read = metadata['parameters']['read_noise_e'] if settings['noise'] else 0.
            codes = (2**metadata['parameters']['adc_bits']-1)-metadata['parameters']['adc_black_level_dn']
            estimate = ((gain*np.maximum(fraction,0)/full if settings['noise'] else 0.)
                        + (gain*read/full)**2 + 1/(12*codes*codes))
        correction = np.exp2(LSC_FRACTION * loss_ev)
        raw[rows] = fraction * correction
        variance[rows] = estimate * np.square(correction)
        for key in totals:
            totals[key] += metadata[key]*len(sample)/height
    from physbooth import white_balance
    request = white_balance.neutral() if wb is None else wb
    gains, resolved = white_balance.resolve(raw, request, settings["isp"]["white_balance_gains"])
    isp = dict(settings["isp"], white_balance_gains=gains)
    output = develop(raw, variance, isp, tone)
    metadata.update(totals)
    metadata['isp'] = dict(version=ISP_VERSION, **isp, white_balance=resolved, bayer_pattern='RGGB',
        demosaicing='Malvar-He-Cutler 5x5', sampling='one channel per render photosite',
        lens_shading_ev_fraction=LSC_FRACTION,
        noise_estimate='measured CFA, read and ADC variance scaled by squared lens shading gain',
        color_space='full-range BT.709 YCbCr after existing tone and sRGB encoding',
        calibration='generic single-frame ISP; identity sensor primaries by default; not fitted to Sony/Apple',
        chroma_subsampling='none; output codec owns subsampling', tone_curve='existing unchanged',
        output_size=[width,height], temporal_fusion=False,
        black_handling='signed black-subtracted ADC through lens shading correction/WB/demosaic/CCM; clip at tone input')
    metadata['low_snr_photosite_fraction'] = totals['low_snr_channel_fraction']
    metadata['noise_sample_domain'] = 'none' if ideal else 'CFA photosites'
    if ideal:
        metadata["isp"].update(noise_estimate="zero variance", tone_curve="sony_a7 display reference",
                               black_handling="linear nonnegative signal, no ADC")
    return output,metadata
