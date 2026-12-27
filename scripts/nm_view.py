# -*- coding: utf-8 -*-
"""Na modeling - stage M3: multi-view capture (ortho-like + perspective) of a built .3dm.

Run inside Rhino opened on the model file (see nm_run.py --open):
    nm_run.py --script nm_view.py --config views.json --open model_out.3dm

Each entry in "views":
  name, display_mode ("Shaded"/"Rendered"/...), projection ("perspective"|"parallel"),
  camera [x,y,z], target [x,y,z], lens (perspective, 35mm-equiv),
  width, height, settle, out (optional copy path)
  fit (optional auto-framing, perspective only):
      {"height_px": 1120}   -> object's silhouette height becomes 1120 px
      {"width_px": 640}     -> ... or width becomes 640 px (both may be given;
                               the tighter one wins)
  A probe capture in Shaded mode measures the silhouette first, then the camera is
  moved along the view ray to reach the requested size. This makes framing
  independent of Rhino version / viewport size / lens-to-pixel quirks.
  For orthographic-looking views use a long lens + far camera (lens >= 200,
  distance >= 8 x object height) with projection "perspective".

Writes <work_dir>/<name>.png, views_report.json, nm_view_log.txt, nm_view_done.txt.
"""
import os
import sys
import time
import shutil
import traceback

import Rhino
import Rhino.Geometry as rg
import scriptcontext as sc
import rhinoscriptsyntax as rs
import System
import System.Drawing as SD

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import nm_rhino_lib as L


# ------------------------------------------------------------------ view setup

def _apply_camera(doc, entry, cam):
    v = doc.Views.ActiveView
    vp = v.ActiveViewport
    vname = vp.Name
    tgt = [float(x) for x in entry['target']]
    rs.ViewCameraTarget(vname, [float(x) for x in cam], tgt)
    if entry.get('projection', 'perspective') != 'parallel' and entry.get('lens') is not None:
        rs.ViewCameraLens(vname, float(entry['lens']))
    vp.ConstructionGridVisible = bool(entry.get('grid', False))
    vp.ConstructionAxesVisible = bool(entry.get('axes', False))


def _apply_mode(doc, mode):
    v = doc.Views.ActiveView
    vp = v.ActiveViewport
    vname = vp.Name
    dm = Rhino.Display.DisplayModeDescription.FindByName(mode)
    if dm is None:
        raise RuntimeError('display mode not found: ' + mode)
    rs.ViewDisplayMode(vname, dm.EnglishName)
    vp.DisplayMode = dm
    doc.Views.Redraw()


def _prepare_projection(doc, entry):
    v = doc.Views.ActiveView
    vp = v.ActiveViewport
    vname = vp.Name
    proj = entry.get('projection', 'perspective')
    if proj == 'parallel':
        try:
            rs.ViewProjection(vname, 1)
            vp.ChangeToParallelProjection(True)
        except Exception:
            pass
    else:
        try:
            rs.ViewProjection(vname, 0)
            vp.ChangeToPerspectiveProjection(True, float(entry.get('lens', 50.0)))
        except Exception:
            pass
    vp.ConstructionGridVisible = False
    vp.ConstructionAxesVisible = False


def _capture(doc, path, w, h, settle):
    time.sleep(float(settle))
    doc.Views.Redraw()
    Rhino.RhinoApp.Wait()
    vc = Rhino.Display.ViewCapture()
    vc.Width = int(w)
    vc.Height = int(h)
    vc.ScaleScreenItems = False
    vc.DrawGrid = False
    vc.DrawAxes = False
    vc.DrawGridAxes = False
    vc.TransparentBackground = False
    bmp = vc.CaptureToBitmap(doc.Views.ActiveView)
    if bmp is None:
        return None
    try:
        if os.path.exists(path):
            os.remove(path)
        bmp.Save(path, System.Drawing.Imaging.ImageFormat.Png)
    finally:
        bmp.Dispose()
    return path


# --------------------------------------------------------- probe / silhouette

def _bbox_png(path, tol=24):
    """Bounding box (x0, y0, x1, y1) of pixels that differ from the corner pixel."""
    bmp = SD.Bitmap(path)
    try:
        w, h = bmp.Width, bmp.Height
        bg = bmp.GetPixel(0, 0)
        x0, y0, x1, y1 = w, h, -1, -1
        for y in range(h):
            for x in range(w):
                c = bmp.GetPixel(x, y)
                d = abs(c.R - bg.R) + abs(c.G - bg.G) + abs(c.B - bg.B)
                if d > tol:
                    if x < x0:
                        x0 = x
                    if x > x1:
                        x1 = x
                    if y < y0:
                        y0 = y
                    if y > y1:
                        y1 = y
        if x1 < 0:
            return None
        return (x0, y0, x1, y1, w, h)
    finally:
        bmp.Dispose()


def _fit_camera(doc, entry, work, log):
    """Probe-capture loop: move camera along the view ray until the silhouette
    reaches the requested pixel size."""
    fit = entry['fit']
    W, H = int(entry.get('width', 900)), int(entry.get('height', 1400))
    want_h = float(fit['height_px']) / H if fit.get('height_px') else None
    want_w = float(fit['width_px']) / W if fit.get('width_px') else None
    if want_h is None and want_w is None:
        raise RuntimeError('fit needs height_px and/or width_px')
    # NOTE: the probe must use the SAME pixel size as the final capture. Rhino's
    # ViewCapture framing is not scale invariant with Height, so a smaller probe
    # would frame the object differently. Probe in Shaded mode (uniform background)
    # at full size, then switch to the final display mode.
    probe_w, probe_h = W, H
    tgt = rg.Point3d(*[float(x) for x in entry['target']])
    cam = rg.Point3d(*[float(x) for x in entry['camera']])
    probe_path = os.path.join(work, '_probe.png')
    _apply_mode(doc, entry.get('probe_mode', 'Shaded'))
    for it in range(3):
        _apply_camera(doc, entry, (cam.X, cam.Y, cam.Z))
        doc.Views.Redraw()
        Rhino.RhinoApp.Wait()
        _capture(doc, probe_path, probe_w, probe_h, 0.35)
        bb = _bbox_png(probe_path, int(fit.get('tol', 24)))
        if bb is None:
            raise RuntimeError('fit probe: empty silhouette (object outside view?)')
        x0, y0, x1, y1, pw, ph = bb
        fh = float(y1 - y0 + 1) / ph
        fw = float(x1 - x0 + 1) / pw
        k = 0.0
        if want_h is not None:
            k = max(k, fh / want_h)
        if want_w is not None:
            k = max(k, fw / want_w)
        log.append('  fit probe %d: frac_h=%.3f frac_w=%.3f k=%.4f' % (it, fh, fw, k))
        if abs(k - 1.0) < 0.008:
            break
        v = cam - tgt
        v = v * k
        cam = tgt + v
    return cam


# ----------------------------------------------------------------------- main

def main():
    cfg_path = L.cfg_path()
    cfg = L.load_json(cfg_path)
    work = cfg['work_dir']
    lines = []
    report = {'script': 'nm_view', 'time': time.strftime('%Y-%m-%d %H:%M:%S'), 'config': cfg_path, 'views': [], 'ok': False}
    ok = False
    try:
        doc = sc.doc
        lines.append('doc=%s path=%s objects=%d layers=%d' % (doc.Name, doc.Path, doc.Objects.Count, doc.Layers.Count))
        if doc.Objects.Count == 0:
            raise RuntimeError('document has no objects (open the model 3dm first: nm_run.py --open ...)')
        for entry in cfg.get('views', []):
            name = entry['name']
            png = os.path.join(work, name + '.png')
            e = {'name': name, 'work_png': png, 'ok': False}
            try:
                _prepare_projection(doc, entry)
                cam = entry['camera']
                if entry.get('fit'):
                    c = _fit_camera(doc, entry, work, lines)
                    cam = [c.X, c.Y, c.Z]
                    e['camera_fit'] = [round(x, 3) for x in cam]
                _apply_mode(doc, entry.get('display_mode', 'Shaded'))
                _apply_camera(doc, entry, cam)
                doc.Views.Redraw()
                Rhino.RhinoApp.Wait()
                got = _capture(doc, png, entry.get('width', 1200), entry.get('height', 1200), entry.get('settle', 0.8))
                e['ok'] = bool(got and os.path.exists(png))
                e['bytes'] = os.path.getsize(png) if e['ok'] else 0
                lines.append('[%s] mode=%s cam=%s target=%s lens=%s -> %dx%d png=%s bytes=%d' % (
                    name, entry.get('display_mode', 'Shaded'), e.get('camera_fit', entry['camera']), entry['target'],
                    entry.get('lens'), entry.get('width', 1200), entry.get('height', 1200), e['ok'], e['bytes']))
                if e['ok'] and entry.get('out'):
                    outp = entry['out'].replace('\\', '/')
                    od = os.path.dirname(outp)
                    if od and not os.path.isdir(od):
                        os.makedirs(od)
                    if os.path.exists(outp):
                        os.remove(outp)
                    shutil.copyfile(png, outp)
                    e['copied_to'] = outp
                    lines.append('  copied -> %s (%d bytes)' % (outp, os.path.getsize(outp)))
            except Exception:
                e['error'] = traceback.format_exc()
                lines.append('  ERROR[%s]: %s' % (name, e['error']))
            report['views'].append(e)
        probe_path = os.path.join(work, '_probe.png')
        if os.path.exists(probe_path):
            os.remove(probe_path)
        ok = bool(report['views']) and all(v['ok'] for v in report['views'])
    except Exception:
        lines.append(traceback.format_exc())
    report['ok'] = bool(ok)
    try:
        L.save_json(os.path.join(work, 'views_report.json'), report)
    except Exception:
        pass
    L.finish(work, 'nm_view', ok, lines)


if __name__ == '__main__':
    try:
        main()
    except Exception:
        try:
            wd = L.load_json(L.cfg_path()).get('work_dir', os.getcwd())
        except Exception:
            wd = os.getcwd()
        L.finish(wd, 'nm_view', False, [traceback.format_exc()])
