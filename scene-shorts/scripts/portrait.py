"""Shot-local foreground finishing. No face generation or temporal resampling."""
import math
import re

import cv2
import numpy as np
from PIL import Image

from image_lib import fields, need


def validate_finish(style):
    fields(style, 'clean gain contrast outline grain')
    def within(v, lo, hi):
        return type(v) in (int, float) and lo <= v <= hi
    for key, default, low, high in [('clean', 0, 0, 1), ('contrast', 1, .75, 1.25),
                                    ('grain', 0, 0, 4)]:
        need(within(style.get(key, default), low, high), f'检查 finish.{key} 范围 {low}–{high}')
    gain = style.get('gain', [1, 1, 1])
    need(isinstance(gain, list) and len(gain) == 3 and all(within(v, .75, 1.25) for v in gain),
         'finish.gain 应给 RGB 三个 0.75–1.25 的数')
    if 'outline' in style:
        spec = style['outline']
        fields(spec, 'width color')
        need(within(spec.get('width'), 1, 18), 'outline.width 应为 1–18')
        color = spec.get('color')
        need(isinstance(color, str) and re.fullmatch(r'#[0-9A-Fa-f]{6}', color),
             'outline.color 应为 #RRGGBB')


def resample(rgb, mat, size, style):
    """Filter coverage and premultiplied color together; never filter in hidden RGB."""
    need(rgb.mode == 'RGB' and mat.mode == 'L' and rgb.size == mat.size, '人物与灰度遮罩须等大')
    w, h = size
    need(w > 0 and h > 0 and w*h <= 46_000_000, '人物图层尺寸非法')
    a = np.asarray(mat, dtype=np.float32) / 255
    color = np.asarray(rgb, dtype=np.float32)
    strength = style.get('clean', 0)
    if strength:
        # Borrow color only where a nearby opaque core exists. Do not erode fine hair.
        core = np.clip((a - .87) / .11, 0, 1)
        weight = cv2.boxFilter(core, -1, (7, 7))
        band = (a > 0) & (a < 1) & (weight > .03)
        if np.any(band):
            ref = cv2.boxFilter(color * core[:, :, None], -1, (7, 7))
            mix = strength * (1 - a[band]) * np.minimum(weight[band] * 4, 1)
            color[band] += (ref[band] / weight[band, None] - color[band]) * mix[:, None]
    if size != rgb.size:
        method = cv2.INTER_AREA if w < rgb.width else cv2.INTER_LINEAR
        premul = cv2.resize(color * a[:, :, None], size, interpolation=method)
        a = cv2.resize(a, size, interpolation=method)
        color = premul / np.maximum(a[:, :, None], 1e-6)
    if 'gain' in style or 'contrast' in style:
        color = (color - 128) * style.get('contrast', 1) + 128
        color *= np.asarray(style.get('gain', [1, 1, 1]), dtype=np.float32)
    return (Image.fromarray(np.uint8(np.clip(color + .5, 0, 255))),
            np.uint8(a * 255 + .5))


def exterior(coverage, width):
    """Find only exposed contours at delivery resolution, before crop fades.

    Keep the outside connected to the sky; eyelets, background holes and the
    rectangular camera boundary do not get a line. Use a soft subpixel fringe.
    """
    solid = np.uint8(coverage >= 128)
    n, ids, stats, _ = cv2.connectedComponentsWithStats(solid, connectivity=8)
    keep = stats[:, cv2.CC_STAT_AREA] >= max(4, math.ceil(width**2 / 2))
    keep[0] = False
    if n < 2 or not keep.any():
        return np.zeros_like(coverage)
    silhouette = np.uint8(keep[ids])
    room = np.pad(1 - silhouette, 1, constant_values=1)
    cv2.floodFill(room, None, (0, 0), 2)
    outside = room[1:-1, 1:-1] == 2
    distance = cv2.distanceTransform(1 - silhouette, cv2.DIST_L2, cv2.DIST_MASK_PRECISE)
    ink = np.clip(width + 1 - distance, 0, 1)
    ink[~outside] = 0
    # Antialias at the final size. Never stamp an opaque ring over the interior.
    ink = cv2.GaussianBlur(ink, (3, 3), .57)
    ink[~outside] = 0
    return np.uint8(ink * 255 + .5)


def texture(im, amount, frame):
    """One light, repeatable monochrome grain pass before graphic overlays."""
    if not amount:
        return im
    rng = np.random.default_rng(frame)
    noise = rng.standard_normal((im.height, im.width), dtype=np.float32)
    delta = np.int16(np.rint(noise * amount))
    data = np.asarray(im, dtype=np.int16) + delta[:, :, None]
    return Image.fromarray(np.uint8(np.clip(data, 0, 255)))
