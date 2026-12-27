#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Na modeling - sketch vs model silhouette comparison (pure python + numpy, no PIL).

Reads a compare.json config (see templates/compare.example.json):
  sketch.path / crop / thr / x_range / known_width_mm
  model.front / bg_tol / height_mm / width_mm / params_json (optional model.json)
  extras: [{"name": "...", "path": "...", "crop": [x0,y0,x1,y1], "sil_height_px": 432}]
  zoom (overlay zoom, default 2)

Writes into out_dir:
  overlay_front.png   model silhouette (fill + contour) drawn over the sketch crop
  side_by_side.png    sketch | model front | extras, scaled to the same silhouette height
  compare_report.json measured pixels -> mm tables, width-profile error, IoU, knob fit

Run:  <python with numpy> nm_compare.py --config compare.json
"""
import argparse
import json
import math
import os
import struct
import sys
import zlib

import numpy as np


# ------------------------------------------------------------------ png codec

def load_png(path):
    d = open(path, 'rb').read()
    assert d[:8] == b'\x89PNG\r\n\x1a\n', 'not a PNG: ' + path
    pos = 8
    idat = b''
    w = h = ct = None
    while pos < len(d):
        ln, typ = struct.unpack('>I4s', d[pos:pos + 8])
        chunk = d[pos + 8:pos + 8 + ln]
        pos += 12 + ln
        if typ == b'IHDR':
            w, h, _bd, ct, _c, _f, _i = struct.unpack('>IIBBBBB', chunk)
        elif typ == b'IDAT':
            idat += chunk
        elif typ == b'IEND':
            break
    ch = {0: 1, 2: 3, 3: 1, 4: 2, 6: 4}[ct]
    raw = zlib.decompress(idat)
    stride = w * ch
    out = np.zeros((h, stride), dtype=np.uint8)
    prev = np.zeros(stride, dtype=np.int32)
    p = 0
    for y in range(h):
        f = raw[p]
        p += 1
        line = np.frombuffer(raw, dtype=np.uint8, count=stride, offset=p).astype(np.int32)
        p += stride
        if f == 0:
            cur = line
        elif f == 1:
            cur = line.copy()
            for i in range(ch, stride):
                cur[i] = (cur[i] + cur[i - ch]) & 255
        elif f == 2:
            cur = (line + prev) & 255
        elif f == 3:
            cur = line.copy()
            for i in range(stride):
                a = cur[i - ch] if i >= ch else 0
                cur[i] = (cur[i] + ((a + prev[i]) >> 1)) & 255
        elif f == 4:
            cur = line.copy()
            for i in range(stride):
                a = cur[i - ch] if i >= ch else 0
                b = prev[i]
                c = prev[i - ch] if i >= ch else 0
                pa = abs(b - c)
                pb = abs(a - c)
                pc = abs(a + b - 2 * c)
                pr = a if (pa <= pb and pa <= pc) else (b if pb <= pc else c)
                cur[i] = (cur[i] + pr) & 255
        out[y] = cur.astype(np.uint8)
        prev = cur
    arr = out.reshape(h, w, ch)
    if ch == 1:
        arr = np.repeat(arr, 3, axis=2)
    elif ch == 2:
        arr = np.repeat(arr[:, :, :1], 3, axis=2)
    elif ch == 4:
        arr = arr[:, :, :3]
    return arr.astype(np.float32)


def save_png(path, arr):
    """arr: uint8 HxWx3 or HxWx4."""
    arr = np.ascontiguousarray(arr, dtype=np.uint8)
    h, w, ch = arr.shape
    ct = 2 if ch == 3 else 6
    rows = np.zeros((h, 1 + w * ch), dtype=np.uint8)
    rows[:, 1:] = arr.reshape(h, w * ch)
    raw = zlib.compress(rows.tobytes(), 6)

    def chunk(typ, data):
        return struct.pack('>I', len(data)) + typ + data + struct.pack('>I', zlib.crc32(typ + data) & 0xffffffff)

    d = os.path.dirname(path)
    if d and not os.path.isdir(d):
        os.makedirs(d)
    with open(path, 'wb') as f:
        f.write(b'\x89PNG\r\n\x1a\n')
        f.write(chunk(b'IHDR', struct.pack('>IIBBBBB', w, h, 8, ct, 0, 0, 0)))
        f.write(chunk(b'IDAT', raw))
        f.write(chunk(b'IEND', b''))


def resize_bilinear(img, new_h, new_w):
    h, w = img.shape[:2]
    ys = (np.arange(new_h) + 0.5) * (h / float(new_h)) - 0.5
    xs = (np.arange(new_w) + 0.5) * (w / float(new_w)) - 0.5
    y0 = np.clip(np.floor(ys).astype(int), 0, h - 1)
    x0 = np.clip(np.floor(xs).astype(int), 0, w - 1)
    y1 = np.clip(y0 + 1, 0, h - 1)
    x1 = np.clip(x0 + 1, 0, w - 1)
    wy = np.clip(ys - y0, 0, 1)[:, None, None]
    wx = np.clip(xs - x0, 0, 1)[None, :, None]
    a = img[y0][:, x0] * (1 - wx) + img[y0][:, x1] * wx
    b = img[y1][:, x0] * (1 - wx) + img[y1][:, x1] * wx
    return a * (1 - wy) + b * wy


# ------------------------------------------------------------------ silhouette

def rows_extent(mask, min_px=2, drop_axis_x=None, drop_band=4, drop_max_len=3):
    """Per-row [min_x, max_x] of True pixels; rows with fewer than min_px are skipped (-1).
    Runs of length <= drop_max_len whose midpoint is within drop_band px of drop_axis_x are
    ignored: that removes thin drafting centre-line dashes poking out above/below a sketch."""
    h, w = mask.shape
    xl = np.full(h, -1, dtype=int)
    xr = np.full(h, -1, dtype=int)
    for y in range(h):
        m = np.where(mask[y])[0]
        if len(m) == 0:
            continue
        if drop_axis_x is not None:
            cuts = np.where(np.diff(m) > 1)[0] + 1
            runs = np.split(m, cuts)
            keep = [r for r in runs if not (len(r) <= drop_max_len and abs((r[0] + r[-1]) / 2.0 - drop_axis_x) <= drop_band)]
            if not keep:
                continue
            m = np.concatenate(keep)
        if len(m) >= min_px:
            xl[y] = m[0]
            xr[y] = m[-1]
    return xl, xr


def robust_extents(xl, xr, top, bot):
    """Body half-width columns from the widest rows (median -> immune to 1-px excursions)."""
    widths = [(xr[y] - xl[y] + 1) for y in range(top, bot + 1) if xl[y] >= 0]
    wmax = max(widths)
    rows = [y for y in range(top, bot + 1) if xl[y] >= 0 and (xr[y] - xl[y] + 1) >= 0.95 * wmax]
    left = float(np.median([xl[y] for y in rows]))
    right = float(np.median([xr[y] for y in rows]))
    return left, right


def find_seam(lum, xl, xr, top, bot, y_lo=0.28, y_hi=0.72):
    """Locate a horizontal seam line: darkest interior-row band in the middle of the body.
    Returns (y_centroid, [y0, y1], min_mean, baseline) or None."""
    H = bot - top + 1
    prof = {}
    for y in range(int(top + y_lo * H), int(top + y_hi * H) + 1):
        a, b = xl[y], xr[y]
        if a < 0:
            continue
        w = b - a + 1
        c0, c1 = int(a + 0.15 * w), int(b - 0.15 * w)
        prof[y] = float(lum[y, c0:c1 + 1].mean())
    if len(prof) < 20:
        return None
    ys = sorted(prof)
    smooth = {y: float(np.mean([prof[k] for k in range(y - 2, y + 3) if k in prof])) for y in ys}
    y_min = min(ys, key=lambda y: smooth[y])
    nb = [prof[k] for k in ys if 5 <= abs(k - y_min) <= 16]
    if not nb:
        return None
    base = float(np.median(nb))
    depth = base - prof[y_min]
    if depth < 0.10 * base:
        return None
    thr = base - 0.25 * depth
    rows = [y for y in range(y_min - 4, y_min + 5) if y in prof and prof[y] < thr]
    wts = [base - prof[y] for y in rows]
    yc = sum(y * w for y, w in zip(rows, wts)) / float(sum(wts))
    return yc, [min(rows), max(rows)], round(prof[y_min], 1), round(base, 1)


def sample_bilinear(img, x, y):
    """Sample a 2-D float array at float coords (x, y) with bilinear interpolation."""
    h, w = img.shape
    x = np.clip(x, 0, w - 1.001)
    y = np.clip(y, 0, h - 1.001)
    x0 = np.floor(x).astype(int)
    y0 = np.floor(y).astype(int)
    wx = x - x0
    wy = y - y0
    return (img[y0, x0] * (1 - wx) + img[y0, x0 + 1] * wx) * (1 - wy) + \
           (img[y0 + 1, x0] * (1 - wx) + img[y0 + 1, x0 + 1] * wx) * wy


def fit_circle_lum(lum, cx0, cy0, dx, dy, r_lo, r_hi, dr=0.25, nang=120, cstep=0.5):
    """Find the dark outline circle of a knob in a sketch: the circle (cx, cy, r) with the
    lowest mean luminance along its perimeter (stroke-centre radius, sub-pixel sampling).
    Returns (cx, cy, r, mean_lum)."""
    rs = np.arange(r_lo, r_hi + 1e-9, dr)
    xs_c = np.arange(round(cx0) - dx, round(cx0) + dx + 1e-9, cstep)
    ys_c = np.arange(round(cy0) - dy, round(cy0) + dy + 1e-9, cstep)
    ang = np.linspace(0, 2 * math.pi, nang, endpoint=False)
    ca, sa = np.cos(ang), np.sin(ang)
    X, Y = np.meshgrid(xs_c, ys_c)                      # (ncy, ncx)
    best = None
    for r in rs:
        sx = X[:, :, None] + r * ca[None, None, :]
        sy = Y[:, :, None] + r * sa[None, None, :]
        vals = sample_bilinear(lum, sx, sy).mean(axis=2)
        i = int(np.argmin(vals))
        iy, ix = np.unravel_index(i, vals.shape)
        if best is None or vals[iy, ix] < best[0]:
            best = (float(vals[iy, ix]), float(xs_c[ix]), float(ys_c[iy]), float(r))
    return best[1], best[2], best[3], best[0]


def draw_disk(canvas, cx, cy, r, color, alpha=1.0):
    h, w = canvas.shape[:2]
    x0, x1 = max(0, int(cx - r - 1)), min(w - 1, int(cx + r + 1))
    y0, y1 = max(0, int(cy - r - 1)), min(h - 1, int(cy + r + 1))
    if x1 < x0 or y1 < y0:
        return
    yy, xx = np.mgrid[y0:y1 + 1, x0:x1 + 1]
    m = ((xx - cx) ** 2 + (yy - cy) ** 2) <= r * r
    if alpha >= 1.0:
        canvas[y0:y1 + 1, x0:x1 + 1][m] = color
    else:
        sub = canvas[y0:y1 + 1, x0:x1 + 1]
        sub[m] = sub[m] * (1 - alpha) + np.array(color, dtype=np.float32) * alpha


def draw_circle(canvas, cx, cy, r, color, thick=1.3, n=720):
    for i in range(n):
        a = 2 * math.pi * i / n
        draw_disk(canvas, cx + r * math.cos(a), cy + r * math.sin(a), thick, color)


def draw_line(canvas, x0, y0, x1, y1, color, thick=1.3):
    n = int(max(abs(x1 - x0), abs(y1 - y0)) * 1.5) + 1
    for i in range(n + 1):
        t = i / float(n)
        draw_disk(canvas, x0 + (x1 - x0) * t, y0 + (y1 - y0) * t, thick, color)


def eval_params(raw):
    """Evaluate model.json params (numbers or expressions referencing earlier params + math)."""
    env = {'sqrt': math.sqrt, 'sin': math.sin, 'cos': math.cos, 'tan': math.tan, 'asin': math.asin,
           'acos': math.acos, 'atan': math.atan, 'atan2': math.atan2, 'radians': math.radians,
           'degrees': math.degrees, 'pi': math.pi, 'abs': abs, 'min': min, 'max': max}
    vals = {}
    for k, v in (raw or {}).items():
        if k.startswith('_'):
            continue
        if isinstance(v, str):
            s = v.strip()
            try:
                v = float(s)
            except ValueError:
                v = float(eval(s, {'__builtins__': {}}, dict(env, **vals)))
        vals[k] = float(v)
    return vals


# ----------------------------------------------------------------------- main

def main():
    ap = argparse.ArgumentParser(description='Na modeling - sketch vs model comparison')
    ap.add_argument('--config', required=True)
    a = ap.parse_args()
    cfg = json.load(open(a.config, 'r', encoding='utf-8-sig'))
    out_dir = cfg['out_dir']
    if not os.path.isdir(out_dir):
        os.makedirs(out_dir)
    rep = {'ok': False, 'sketch': {}, 'model': {}, 'checks': {}, 'files': {}}

    # ------------------------------------------------------------- sketch
    sk_cfg = cfg['sketch']
    sx0, sy0, sx1, sy1 = [int(v) for v in sk_cfg['crop']]
    crop = load_png(sk_cfg['path'])[sy0:sy1, sx0:sx1]
    ch, cw = crop.shape[:2]
    lum = crop.mean(axis=2)
    thr = float(sk_cfg.get('thr', 140))
    line = lum < thr
    xr_cfg = sk_cfg.get('x_range')
    drop_axis = None
    if xr_cfg:
        keep = np.zeros_like(line)
        keep[:, max(0, int(xr_cfg[0]) - sx0):min(cw, int(xr_cfg[1]) - sx0 + 1)] = True
        line &= keep
        drop_axis = float(xr_cfg[0] + xr_cfg[1]) / 2.0 - sx0
    xl_s, xr_s = rows_extent(line, 2, drop_axis_x=drop_axis, drop_band=4, drop_max_len=3)
    rows = [y for y in range(ch) if xl_s[y] >= 0]
    top_s, bot_s = min(rows), max(rows)
    left_s, right_s = robust_extents(xl_s, xr_s, top_s, bot_s)
    W_s = right_s - left_s + 1
    H_s = bot_s - top_s + 1
    mm_per_px = float(sk_cfg.get('known_width_mm', 84.0)) / W_s
    rep['sketch'] = {
        'crop_xyxy': [sx0, sy0, sx1, sy1],
        'silhouette_px': {'left': round(left_s + sx0, 1), 'right': round(right_s + sx0, 1),
                          'top': top_s + sy0, 'bottom': bot_s + sy0,
                          'width': round(W_s, 1), 'height': H_s, 'cx': round((left_s + right_s) / 2.0 + sx0, 1)},
        'mm_per_px': round(mm_per_px, 5),
        'width_mm_anchor': float(sk_cfg.get('known_width_mm', 84.0)),
        'height_mm': round(H_s * mm_per_px, 2),
        'aspect_H_over_W': round(H_s / W_s, 3),
    }
    seam = find_seam(lum, xl_s, xr_s, top_s, bot_s)
    if seam:
        yseam, yr, dmin, base = seam
        rep['sketch']['seam'] = {'rows_orig_y': [yr[0] + sy0, yr[1] + sy0], 'y': round(yseam + sy0, 1),
                                 'z_mm_from_bottom': round((bot_s - yseam) * mm_per_px, 2),
                                 'row_min_lum': dmin, 'baseline_lum': base}
    # knob: darkest outline circle in the lower-front area (stroke-centre radius)
    cx_k0 = (left_s + right_s) / 2.0
    cy_k0 = bot_s - 0.115 * H_s
    kcx, kcy, kr, klum = fit_circle_lum(lum, cx_k0, cy_k0, dx=4, dy=6,
                                        r_lo=0.088 * W_s, r_hi=0.122 * W_s, dr=0.25)
    rep['sketch']['knob_circle_fit'] = {
        'center_px': [round(kcx + sx0, 1), round(kcy + sy0, 1)],
        'radius_px': round(kr, 2), 'diameter_px': round(2 * kr, 1), 'perimeter_mean_lum': round(klum, 1),
        'diameter_mm': round(2 * kr * mm_per_px, 2),
        'center_z_mm': round((bot_s - kcy) * mm_per_px, 2),
        'center_dx_from_axis_mm': round((kcx - (left_s + right_s) / 2.0) * mm_per_px, 2),
    }

    # -------------------------------------------------------------- model
    m_cfg = cfg['model']
    m_img = load_png(m_cfg['front'])
    bg = m_img[0, 0].copy()
    raw_mask = np.abs(m_img - bg).sum(axis=2) > float(m_cfg.get('bg_tol', 24))
    xl_m, xr_m = rows_extent(raw_mask, 2)
    mrows = [y for y in range(raw_mask.shape[0]) if xl_m[y] >= 0]
    top_m, bot_m = min(mrows), max(mrows)
    left_m, right_m = robust_extents(xl_m, xr_m, top_m, bot_m)
    H_m = bot_m - top_m + 1
    W_m = right_m - left_m + 1
    # separate x / y pixel scales: ViewCapture can stretch one axis by up to ~1 % for
    # non-square captures, and each axis is anchored to a known model dimension
    s_mx = W_m / float(m_cfg.get('width_mm', 84.0))
    s_my = H_m / float(m_cfg.get('height_mm', 164.0))
    s_m = s_my
    # filled silhouette mask (row-convex in a front/side view; heals interior pixels that
    # happen to match the background colour)
    mmask = np.zeros_like(raw_mask)
    for y in mrows:
        mmask[y, xl_m[y]:xr_m[y] + 1] = True
    rep['model'] = {
        'image': os.path.basename(m_cfg['front']), 'bg_rgb': [int(round(v)) for v in bg],
        'silhouette_px': {'left': round(left_m, 1), 'right': round(right_m, 1), 'top': top_m, 'bottom': bot_m,
                          'width': round(W_m, 1), 'height': H_m, 'cx': round((left_m + right_m) / 2.0, 1)},
        'px_per_mm_x': round(s_mx, 4), 'px_per_mm_y': round(s_my, 4),
        'aspect_measured': round((H_m / s_my) / (W_m / s_mx), 4),
        'width_mm_anchor': float(m_cfg.get('width_mm', 84.0)),
        'height_mm_anchor': float(m_cfg.get('height_mm', 164.0)),
    }
    params = {}
    if m_cfg.get('params_json'):
        params = eval_params(json.load(open(m_cfg['params_json'], 'r', encoding='utf-8-sig')).get('params', {}))
    if params:
        rep['model']['params'] = {k: round(v, 3) for k, v in params.items()
                                  if k in ('R', 'H', 'z_seam', 'r_b', 'Hd', 'r_bore', 'knob_z', 'r_pocket', 'r_dial',
                                           'knurl_rout', 'knurl_rroot', 'knurl_t1', 't_front')}
        if 'knob_z' in params:
            rep['model']['knob'] = {
                'center_z_mm': round(params['knob_z'], 2),
                'outer_diameter_mm': round(2 * params.get('knurl_rout', params.get('r_dial', 0)), 2),
                'face_diameter_mm': round(2 * params.get('r_dial', 0), 2),
                'pocket_diameter_mm': round(2 * params.get('r_pocket', 0), 2),
                'seam_z_mm': round(params.get('z_seam', 0), 2),
                'dome_height_mm': round(params.get('Hd', 0), 2),
                'bore_diameter_mm': round(2 * params.get('r_bore', 0), 2),
            }

    # ---------------------------------------------- width profile comparison
    H_ref = params.get('H', H_s * mm_per_px)
    zl = np.linspace(4.0, H_ref - 2.0, 140)            # heights (mm) at which half-widths are compared
    zs = (bot_s - np.arange(ch)) * mm_per_px            # z of every row, mm (increasing index = lower z)
    hs_sk = (xr_s - xl_s + 1) / 2.0 * mm_per_px
    hs_sk = np.where(xl_s >= 0, hs_sk, np.nan)
    sel_s = np.where(xl_s >= 0)[0]
    sk_prof = np.interp(zl, zs[sel_s][::-1], hs_sk[sel_s][::-1])
    zm = (bot_m - np.arange(mmask.shape[0])) / s_my
    hs_mm = (xr_m - xl_m + 1) / 2.0 / s_mx
    sel_m = np.array(mrows)
    md_prof = np.interp(zl, zm[sel_m][::-1], hs_mm[sel_m][::-1])
    d_mm_sk = sk_prof - params.get('R', max(sk_prof))
    d_mm_md = md_prof - params.get('R', max(md_prof))
    diff = d_mm_sk - d_mm_md
    rep['checks']['width_profile'] = {
        'note': 'half-width(z) from silhouette rows, mm; compares the two silhouettes shape-for-shape',
        'rmse_mm': round(float(np.sqrt((diff ** 2).mean())), 3),
        'mean_abs_mm': round(float(np.abs(diff).mean()), 3),
        'max_abs_mm': round(float(np.abs(diff).max()), 3),
        'max_abs_at_z_mm': round(float(zl[int(np.argmax(np.abs(diff)))]), 1),
        'rmse_pct_of_R': round(float(np.sqrt((diff ** 2).mean())) / params.get('R', 42.0) * 100, 2),
        'sketch_halfwidth_minus_Rmm_range': [round(float(d_mm_sk.min()), 2), round(float(d_mm_sk.max()), 2)],
    }
    rep['checks']['aspect_H_over_W_sketch'] = rep['sketch']['aspect_H_over_W']
    rep['checks']['aspect_H_over_W_sketch'] = rep['sketch']['aspect_H_over_W']
    # model aspect from model params (true geometry), if available
    md_aspect = rep['model']['aspect_measured']
    if 'H' in params and 'R' in params:
        md_aspect = params['H'] / (2.0 * params['R'])
    rep['checks']['aspect_H_over_W_model_params'] = round(md_aspect, 3)
    rep['checks']['aspect_rel_diff_pct'] = round((md_aspect / rep['checks']['aspect_H_over_W_sketch'] - 1) * 100, 2)
    if 'knob' in rep['model']:
        ks = rep['sketch']['knob_circle_fit']
        km = rep['model']['knob']
        rep['checks']['knob_sketch_vs_model'] = {
            'diameter_mm': [ks['diameter_mm'], km['outer_diameter_mm']],
            'center_z_mm': [ks['center_z_mm'], km['center_z_mm']],
            'delta_diameter_mm': round(ks['diameter_mm'] - km['outer_diameter_mm'], 2),
            'delta_center_z_mm': round(ks['center_z_mm'] - km['center_z_mm'], 2),
        }
        if 'z_seam' in params:
            rep['checks']['seam_delta_mm'] = round(rep['sketch']['seam']['z_mm_from_bottom'] - params['z_seam'], 2) if 'seam' in rep['sketch'] else None

    # --------------------------------------------------------- overlay map
    s_s = W_s / float(sk_cfg.get('known_width_mm', 84.0))   # sketch px per mm (width anchor)
    ppc_x = s_s / s_mx                                      # model px -> sketch px (x)
    ppc_y = s_s / s_my                                      # model px -> sketch px (y)
    xs_axis = (left_s + right_s) / 2.0 + sx0
    ys_bot = bot_s + sy0
    xm_axis = (left_m + right_m) / 2.0
    ym_bot = float(bot_m)
    ys_grid = np.arange(sy0, sy1)
    xs_grid = np.arange(sx0, sx1)
    v = ym_bot - (ys_bot - ys_grid)[:, None] / ppc_y
    u = xm_axis + (xs_grid - xs_axis)[None, :] / ppc_x
    vi = np.clip(np.round(v).astype(int), 0, mmask.shape[0] - 1)
    ui = np.clip(np.round(u).astype(int), 0, mmask.shape[1] - 1)
    inside = (v >= 0) & (v <= mmask.shape[0] - 1) & (u >= 0) & (u <= mmask.shape[1] - 1)
    pmask = mmask[vi, ui] & inside
    smask = np.zeros_like(pmask)
    for y in range(ch):
        if xl_s[y] >= 0:
            smask[y, xl_s[y]:xr_s[y] + 1] = True
    inter = np.logical_and(pmask, smask).sum()
    union = np.logical_or(pmask, smask).sum()
    rep['checks']['iou_silhouette'] = round(float(inter) / float(max(union, 1)), 4)
    rep['checks']['model_outside_sketch_px'] = int(np.logical_and(pmask, ~smask).sum())
    rep['checks']['sketch_outside_model_px'] = int(np.logical_and(smask, ~pmask).sum())

    # ------------------------------------------------------ overlay_front
    zoom = int(cfg.get('zoom', 2))
    base = np.repeat(np.repeat(crop, zoom, axis=0), zoom, axis=1).copy()
    pm_z = np.repeat(np.repeat(pmask, zoom, axis=0), zoom, axis=1)
    fill = np.array([40, 110, 235], dtype=np.float32)
    base[pm_z] = base[pm_z] * 0.72 + fill * 0.28
    pad = np.pad(pm_z, 1, mode='constant', constant_values=False)
    er = pad[1:-1, 1:-1] & pad[:-2, 1:-1] & pad[2:, 1:-1] & pad[1:-1, :-2] & pad[1:-1, 2:]
    base[pm_z & ~er] = np.array([15, 55, 190], dtype=np.float32)
    # knob circle fit on the sketch (magenta) for checking knob size/position
    if cfg.get('draw_knob_fit', True) and klum < 160:
        draw_circle(base, (kcx + sx0 - sx0) * zoom, (kcy + sy0 - sy0) * zoom, kr * zoom, (215, 30, 160), thick=1.2 * zoom / 2.0)
    ov_path = os.path.join(out_dir, 'overlay_front.png')
    save_png(ov_path, np.clip(base, 0, 255).astype(np.uint8))
    rep['files']['overlay_front'] = ov_path

    # ------------------------------------------------------- side_by_side
    sc = H_m / float(H_s)
    sk_rs = resize_bilinear(crop, int(round(ch * sc)), int(round(cw * sc)))
    pad_px = 24
    ph = H_m + 2 * pad_px
    panels = []
    p0 = np.full((ph, sk_rs.shape[1], 3), 255.0, dtype=np.float32)
    y_off = pad_px - int(round(top_s * sc))
    ys0, ys1 = max(0, y_off), min(ph, y_off + sk_rs.shape[0])
    p0[ys0:ys1] = sk_rs[ys0 - y_off:ys1 - y_off]
    panels.append(p0)
    mx0, mx1 = max(0, int(left_m) - 45), min(m_img.shape[1], int(right_m) + 46)
    my0, my1 = max(0, top_m - 10), min(m_img.shape[0], bot_m + 11)
    mcrop = m_img[my0:my1, mx0:mx1]
    p1 = np.full((ph, mcrop.shape[1], 3), bg, dtype=np.float32)
    yy = pad_px - (top_m - my0)
    p1[yy:yy + mcrop.shape[0]] = mcrop
    panels.append(p1)
    for ex in cfg.get('extras', []):
        eimg = load_png(ex['path'])
        if ex.get('crop'):
            ex0, ey0, ex1, ey1 = [int(v) for v in ex['crop']]
            eimg = eimg[ey0:ey1, ex0:ex1]
        h0, w0 = eimg.shape[:2]
        if ex.get('sil_height_px'):
            es = H_m / float(ex['sil_height_px'])
            eimg = resize_bilinear(eimg, int(round(h0 * es)), int(round(w0 * es)))
        elif ex.get('height_px'):
            es = float(ex['height_px']) / h0
            eimg = resize_bilinear(eimg, int(round(h0 * es)), int(round(w0 * es)))
        panels.append(eimg)
    gap = 16
    total_w = sum(p.shape[1] for p in panels) + gap * (len(panels) - 1)
    board = np.full((ph, total_w, 3), 255.0, dtype=np.float32)
    xoff = 0
    for p in panels:
        board[:min(ph, p.shape[0]), xoff:xoff + p.shape[1]] = p[:min(ph, p.shape[0])]
        xoff += p.shape[1] + gap
    sb_path = os.path.join(out_dir, 'side_by_side.png')
    save_png(sb_path, np.clip(board, 0, 255).astype(np.uint8))
    rep['files']['side_by_side'] = sb_path
    rep['map'] = {'ppc_x_model_px_to_sketch_px': round(ppc_x, 5), 'ppc_y_model_px_to_sketch_px': round(ppc_y, 5),
                  'sketch_px_per_mm': round(s_s, 4), 'model_px_per_mm_x': round(s_mx, 4), 'model_px_per_mm_y': round(s_my, 4),
                  'axis_x_sketch': round(xs_axis, 2), 'bottom_y_sketch': round(ys_bot, 2)}
    rep['ok'] = True
    rp = os.path.join(out_dir, 'compare_report.json')
    with open(rp, 'w', encoding='utf-8') as f:
        json.dump(rep, f, ensure_ascii=False, indent=2)
    print(json.dumps(rep, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    try:
        sys.stdout.reconfigure(encoding='utf-8')
    except Exception:
        pass
    main()
