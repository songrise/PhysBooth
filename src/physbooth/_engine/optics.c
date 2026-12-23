// SPDX-License-Identifier: GPL-3.0-or-later
// Plain C ABI: the wheel installer and Blender need not use the same Python.
// All buffers are caller-owned. Keep rounding and pass order in sync with
// camera_optics.py. In particular, do not build with fast-math or FMA.
#include <math.h>
#include <stddef.h>

static void cubic(double p, int n, int idx[4], double weight[4])
{
    // Clamp before converting to int, even for a malformed lens model.
    if (!(p >= 0)) p = 0;
    if (p > n - 1) p = n - 1;
    int i = (int)p;
    double q = p - i;
    idx[0] = i ? i - 1 : 0;
    idx[1] = i;
    idx[2] = i < n - 1 ? i + 1 : n - 1;
    idx[3] = i < n - 2 ? i + 2 : n - 1;
    weight[0] = -.5*q*((1-q)*(1-q));
    weight[1] = 1 + q*q*(1.5*q - 2.5);
    weight[2] = q*(.5 + q*(2 - 1.5*q));
    weight[3] = -.5*q*q*(1-q);
}

void pb_tca_v1(const float *src, float *dst, int h, int w,
               const double *dx, const double *dy, double aspect,
               double radius, double corner, const double *coeff)
{
    const size_t stride = (size_t)w * 3;
    for (int j = 0; j < h; ++j) {
        double z = dy[j] * aspect;
        for (int i = 0; i < w; ++i) {
            double r = sqrt(dx[i]*dx[i] + z*z) / radius;
            double bound = r > corner ? corner : r;
            double attenuation = r > corner ? corner / r : 1.;
            size_t pos = j*stride + (size_t)i*3;
            dst[pos + 1] = src[pos + 1];
            for (int k = 0; k < 2; ++k) {
                const double *c = coeff + k*3;
                double u = bound, scale;
                for (int t = 0; t < 3; ++t) {
                    scale = 1. / (1 + c[0] + u*(c[1] + c[2]*u));
                    u = bound * scale;
                }
                double delta = (scale - 1) * attenuation;
                int x[4], y[4];
                double wx[4], wy[4];
                cubic(i + dx[i]*delta, w, x, wx);
                cubic(j + dy[j]*delta, h, y, wy);
                float value = 0;
                for (int m = 0; m < 4; ++m) {
                    const float *row = src + y[m]*stride + k*2;
                    for (int n = 0; n < 4; ++n)
                        value = (float)(value + row[(size_t)x[n]*3] * (wy[m]*wx[n]));
                }
                dst[pos + k*2] = value < 0 ? 0 : value;
            }
        }
    }
}

// Symmetric padding repeats the edge, even when the crop is smaller than r.
static int reflect(int i, int n)
{
    if (i < 0) i = -1 - i;
    if (i < n) return i;
    i %= 2*n;
    return i < n ? i : 2*n - 1 - i;
}

// Each block has independent scanlines. Consume them in full before writing
// back. Interleave adjacent columns to keep the vertical pass contiguous.
static void box(float *pixels, int h, int w, int r, int horizontal, double *sums)
{
    const int length = horizontal ? w : h;
    const int step = horizontal ? 3 : w*3;
    const int rows = horizontal ? h : 1;
    const int block = horizontal ? 3 : 96;
    const int count = horizontal ? 3 : w*3;
    const int size = 2*r + 1;
    for (int j = 0; j < rows; ++j) {
        for (int c = 0; c < count; c += block) {
            int width = count - c < block ? count - c : block;
            float *line = pixels + (size_t)j*w*3 + c;
            for (int i = 0; i < length + size; ++i) {
                int m = reflect(i - r - 1, length);
                const float *src = line + (size_t)m*step;
                double *dst = sums + (size_t)i*width;
                if (i == 0) {
                    for (int k = 0; k < width; ++k) dst[k] = src[k];
                } else {
                    for (int k = 0; k < width; ++k) dst[k] = dst[k-width] + src[k];
                }
            }
            for (int i = 0; i < length; ++i) {
                const double *a = sums + (size_t)i*width;
                const double *b = a + (size_t)size*width;
                float *dst = line + (size_t)i*step;
                for (int k = 0; k < width; ++k)
                    dst[k] = (float)((b[k] - a[k]) / size);
            }
        }
    }
}

void pb_boxes_v1(float *pixels, int h, int w, int radius, int larger, double *sums)
{
    for (int pass = 0; pass < 3; ++pass) {
        int r = radius + (pass < larger);
        if (r) {
            box(pixels, h, w, r, 0, sums);
            box(pixels, h, w, r, 1, sums);
        }
    }
}

// Fractional blur at sigma <= 1. Apply the forward difference first, then
// the backward difference, rounding to float after each update as in NumPy.
static void fractional(const float *src, float *dst, size_t count, size_t step, float weight)
{
    for (size_t i = 0; i < count; ++i) {
        float v = src[i];
        if (i + step < count) v += weight * (src[i + step] - src[i]);
        if (i >= step) v -= weight * (src[i] - src[i - step]);
        dst[i] = v;
    }
}

void pb_fractional_v1(float *pixels, float *scratch, int h, int w, int passes, float weight)
{
    size_t stride = (size_t)w * 3;
    for (int pass = 0; pass < passes; ++pass) {
        fractional(pixels, scratch, h*stride, stride, weight);
        for (int j = 0; j < h; ++j)
            fractional(scratch + j*stride, pixels + j*stride, stride, 3, weight);
    }
}
