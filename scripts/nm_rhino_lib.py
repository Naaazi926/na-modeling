# -*- coding: utf-8 -*-
"""Na modeling - shared helpers for Rhino-side scripts (feature-tree interpreter).

Runs inside Rhino (IronPython 2.7 / Python 3 via _-RunPythonScript).
Every script reads the path of its JSON config from the NM_CFG env var, works in an
ASCII-only work_dir, and writes <stem>_log.txt + <stem>_done.txt.
"""
import codecs
import json
import math
import os
import re
import time
import traceback
from collections import OrderedDict

import Rhino
import Rhino.Geometry as rg
import scriptcontext as sc
import System
import System.Drawing as SD
from System.Drawing import Color

MATH_ENV = {
    'sqrt': math.sqrt, 'sin': math.sin, 'cos': math.cos, 'tan': math.tan,
    'asin': math.asin, 'acos': math.acos, 'atan': math.atan, 'atan2': math.atan2,
    'radians': math.radians, 'degrees': math.degrees, 'pi': math.pi,
    'abs': abs, 'min': min, 'max': max, 'pow': pow, 'round': round,
}


# --------------------------------------------------------------------------- io

def cfg_path():
    p = os.environ.get('NM_CFG', '')
    if not p:
        raise RuntimeError('NM_CFG env var is not set (path to a JSON config)')
    return p


def load_json(path):
    with codecs.open(path, 'r', 'utf-8') as f:
        return json.loads(f.read(), object_pairs_hook=OrderedDict)


def save_json(path, obj, ascii_only=False):
    d = os.path.dirname(path)
    if d and not os.path.isdir(d):
        os.makedirs(d)
    with codecs.open(path, 'w', 'utf-8') as f:
        f.write(json.dumps(obj, ensure_ascii=ascii_only, indent=2))


def save_text(path, text):
    d = os.path.dirname(path)
    if d and not os.path.isdir(d):
        os.makedirs(d)
    with codecs.open(path, 'w', 'utf-8') as f:
        f.write(text)


def finish(work_dir, stem, ok, lines):
    """Write <stem>_log.txt and <stem>_done.txt ('OK' or 'ERR: ...')."""
    if not os.path.isdir(work_dir):
        os.makedirs(work_dir)
    save_text(os.path.join(work_dir, stem + '_log.txt'), u'\n'.join(lines))
    if ok:
        save_text(os.path.join(work_dir, stem + '_done.txt'), u'OK')
    else:
        tail = u' | '.join(lines[-4:]) if lines else u'unknown error'
        tail = tail.replace(u'\r', u' ').replace(u'\n', u' ')
        save_text(os.path.join(work_dir, stem + '_done.txt'), u'ERR: ' + tail[:700])
    try:
        Rhino.RhinoApp.WriteLine(stem.upper() + '_DONE ok=' + str(bool(ok)))
    except Exception:
        pass


# --------------------------------------------------------------------- params

class Env(object):
    """Ordered parameter table. Values may be numbers or python expressions
    evaluated with math functions + previously defined params."""

    def __init__(self, raw):
        self.vals = OrderedDict()
        str_type = basestring if _is_py2() else str
        for k, v in (raw or {}).items():
            if isinstance(v, str_type):
                s = v.strip()
                if _is_numeric_str(s):
                    v = float(s)
                elif s and not k.startswith('_'):
                    v = self.eval(s)
            self.vals[k] = v

    def eval(self, expr):
        ns = {'__builtins__': {}}
        ns.update(MATH_ENV)
        ns.update(self.vals)
        return eval(expr, ns)

    def num(self, x):
        if isinstance(x, bool):
            return int(x)
        if isinstance(x, (int, float)):
            return x
        if isinstance(x, basestring if _is_py2() else str):
            s = x.strip()
            if _is_numeric_str(s):
                return float(s)
            return self.eval(s)
        raise TypeError('cannot convert %r to number' % (x,))

    def vec(self, v):
        return tuple(float(self.num(x)) for x in v)


def _is_py2():
    return str is bytes


def _is_numeric_str(s):
    try:
        float(s)
        return True
    except Exception:
        return False


# ----------------------------------------------------------------------- color

def hex_to_color(h):
    h = h.strip().lstrip('#')
    return Color.FromArgb(int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16))


def color_to_hex(c):
    return '#%02X%02X%02X' % (c.R, c.G, c.B)


# -------------------------------------------------------------------- document

def reset_doc(doc, units_mm=True, tol=0.01):
    """Empty the active document so the script can run on any blank session."""
    for o in list(doc.Objects):
        try:
            doc.Objects.Delete(o.Id, True)
        except Exception:
            pass
    for l in list(doc.Layers):
        try:
            if not l.IsDeleted:
                doc.Layers.Delete(l.Index, True)
        except Exception:
            pass
    for m in list(doc.RenderMaterials):
        try:
            doc.RenderMaterials.Remove(m)
        except Exception:
            pass
    for m in list(doc.Materials):
        try:
            if not m.IsDeleted:
                doc.Materials.Delete(m.MaterialIndex, True)
        except Exception:
            pass
    if units_mm:
        doc.ModelUnitSystem = Rhino.UnitSystem.Millimeters
    doc.ModelAbsoluteTolerance = float(tol)


def add_layer(doc, name, hex_color):
    idx = doc.Layers.FindByFullPath(name, -1)
    if idx >= 0:
        return idx
    lay = Rhino.DocObjects.Layer()
    lay.Name = name
    lay.Color = hex_to_color(hex_color)
    return doc.Layers.Add(lay)


def ensure_render_material(doc, mdef):
    """Create a PBR-ish render material named mdef['name']; returns RenderMaterial."""
    name = mdef['name']
    col = hex_to_color(mdef.get('hex', '#CCCCCC'))
    mat = Rhino.DocObjects.Material()
    mat.Name = name
    mat.DiffuseColor = col
    try:
        mat.ToPhysicallyBased()
        pb = mat.PhysicallyBased
        pb.BaseColor = Rhino.Display.Color4f(col.R / 255.0, col.G / 255.0, col.B / 255.0, 1.0)
        pb.Metallic = float(mdef.get('metallic', 0.0))
        pb.Roughness = float(mdef.get('roughness', 0.5))
        pb.Specular = float(mdef.get('specular', 0.5))
        pb.Opacity = 1.0
    except Exception:
        pass
    rm = Rhino.Render.RenderMaterial.CreateBasicMaterial(mat, doc)
    added = doc.RenderMaterials.Add(rm)
    if not added:
        raise RuntimeError('could not add render material ' + name)
    return doc.RenderMaterials[doc.RenderMaterials.Count - 1]


def add_geom(doc, name, geom, layer_idx, rm, color):
    a = Rhino.DocObjects.ObjectAttributes()
    a.Name = name
    a.LayerIndex = layer_idx
    a.ColorSource = Rhino.DocObjects.ObjectColorSource.ColorFromLayer
    a.PlotColorSource = Rhino.DocObjects.ObjectPlotColorSource.PlotColorFromLayer
    a.ObjectColor = color
    a.PlotColor = color
    a.WireDensity = -1
    if rm is not None:
        a.MaterialSource = Rhino.DocObjects.ObjectMaterialSource.MaterialFromObject
        a.RenderMaterial = rm
    if isinstance(geom, rg.Mesh):
        oid = doc.Objects.AddMesh(geom, a)
    elif isinstance(geom, rg.Brep):
        oid = doc.Objects.AddBrep(geom, a)
    elif isinstance(geom, rg.Curve):
        oid = doc.Objects.AddCurve(geom, a)
    else:
        raise TypeError('unsupported geometry %r' % (geom,))
    if oid == System.Guid.Empty:
        raise RuntimeError('Add geometry failed: ' + name)
    return oid


# --------------------------------------------------------------------- curves

def pt3(r, z):
    return rg.Point3d(float(r), 0.0, float(z))


def arc_from_bulge(p0, p1, bulge, pt=None):
    """2D points (u,v) + bulge -> Rhino Arc (3-point). pt maps (u,v) -> 3D point."""
    pt = pt or pt3
    dx = p1[0] - p0[0]
    dy = p1[1] - p0[1]
    L = math.sqrt(dx * dx + dy * dy)
    if L < 1e-12:
        raise ValueError('zero-length arc segment')
    mx = (p0[0] + p1[0]) * 0.5 - dy / L * bulge * L * 0.5
    my = (p0[1] + p1[1]) * 0.5 + dx / L * bulge * L * 0.5
    return rg.Arc(pt(p0[0], p0[1]), pt(mx, my), pt(p1[0], p1[1]))


def _xy_pt(u, v):
    return rg.Point3d(float(u), float(v), 0.0)


def build_profile_curve(pdef, env, tol, pt=None):
    """Build a closed 2D segment profile.

    Default pt maps (r,z) -> world (r, 0, z) for revolve profiles.
    Pass pt=_xy_pt to build a world-XY curve (used by extrude/loft planes).

    pdef = {"start":[u,v], "segments":[
        {"type":"line","to":[u,v]},
        {"type":"arc","to":[u,v],"bulge":-0.4142},
        {"type":"interp","pts":[[u,v],...]},
        {"type":"ellipse","center":[u0,v0],"radii":[a,b],"t0":deg,"t1":deg,"n":24}
    ]}"""
    pt = pt or pt3
    cur = env.vec(pdef['start'])
    segs = []
    for s in pdef.get('segments', []):
        typ = s.get('type', 'line')
        if typ == 'line':
            nxt = env.vec(s['to'])
            c = rg.LineCurve(pt(cur[0], cur[1]), pt(nxt[0], nxt[1]))
            cur = (nxt[0], nxt[1])
        elif typ == 'arc':
            nxt = env.vec(s['to'])
            b = float(env.num(s.get('bulge', 1.0)))
            arc = arc_from_bulge(cur, nxt, b, pt=pt)
            c = rg.ArcCurve(arc)
            cur = (nxt[0], nxt[1])
        elif typ == 'interp':
            uv = [env.vec(q) for q in s['pts']]
            if not uv:
                raise ValueError('interp segment needs at least one point')
            pts = [pt(cur[0], cur[1])] + [pt(q[0], q[1]) for q in uv]
            c = rg.NurbsCurve.Create(False, int(s.get('degree', 3)), pts)
            cur = (uv[-1][0], uv[-1][1])
        elif typ in ('ellipse', 'ellipse_interp'):
            cen = env.vec(s['center'])
            rad = env.vec(s['radii'])
            t0 = math.radians(float(env.num(s['t0'])))
            t1 = math.radians(float(env.num(s['t1'])))
            n = int(s.get('n', 24))
            pts = [pt(cur[0], cur[1])]
            for i in range(1, n + 1):
                t = t0 + (t1 - t0) * float(i) / n
                pts.append(pt(cen[0] + rad[0] * math.cos(t), cen[1] + rad[1] * math.sin(t)))
            # cubic through the sampled ellipse points (smooth, no facet bands)
            c = rg.NurbsCurve.Create(False, int(s.get('degree', 3)), pts)
            cur = (cen[0] + rad[0] * math.cos(t1), cen[1] + rad[1] * math.sin(t1))
        else:
            raise ValueError('unknown segment type: ' + str(typ))
        if c is None:
            raise RuntimeError('segment build failed: %r' % (s,))
        segs.append(c)
    if not segs:
        raise ValueError('profile has no segments')
    joined = rg.Curve.JoinCurves(segs, max(float(tol) * 2.0, 1e-4))
    if not joined:
        raise RuntimeError('profile segments could not be joined (check that each segment ends where the next starts)')
    crv = joined[0]
    if not crv.IsClosed:
        if not crv.MakeClosed(float(tol) * 4.0):
            raise RuntimeError('profile is not closed (gap at %s)' % (crv.PointAtEnd,))
    if not crv.IsClosed:
        raise RuntimeError('profile still not closed after MakeClosed')
    return crv


# ---------------------------------------------------------------- planes / 2D shapes

def plane_from_spec(spec, default_origin=(0, 0, 0), default_u=(1, 0, 0), default_v=(0, 1, 0)):
    """{"origin":[..], "u":[..], "v":[..]} -> rg.Plane (u,v orthonormalized; normal = u x v)."""
    spec = spec or {}
    o = _v(spec.get('origin', default_origin))
    u = _v(spec.get('u', default_u))
    v = _v(spec.get('v', default_v))
    if not u.Unitize():
        raise ValueError('zero plane u axis')
    if not v.Unitize():
        raise ValueError('zero plane v axis')
    w = rg.Vector3d.CrossProduct(u, v)
    if not w.Unitize():
        raise ValueError('plane u and v are parallel')
    v2 = rg.Vector3d.CrossProduct(w, u)
    if not v2.Unitize():
        raise ValueError('plane v could not be orthonormalized')
    return rg.Plane(rg.Point3d(o.X, o.Y, o.Z), u, v2)


def env_plane_spec(spec, env):
    """Evaluate origin/u/v of a plane spec (may contain params/expressions)."""
    spec = spec or {}
    out = {}
    for k in ('origin', 'u', 'v'):
        if spec.get(k) is not None:
            out[k] = env.vec(spec[k])
    return out


def frame_plane(origin, axis=None, x_hint=None):
    """Origin + local Z axis (+ optional local X hint) -> orthonormal rg.Plane."""
    z = _unit(_v(axis if axis is not None else (0.0, 0.0, 1.0)))
    hint = _v(x_hint) if x_hint is not None else rg.Vector3d(1, 0, 0)
    if abs(_dot(hint, z)) > 0.95:
        hint = rg.Vector3d(0, 1, 0)
    x = hint - z * _dot(hint, z)
    x = _unit(x)
    y = rg.Vector3d.CrossProduct(z, x)
    o = _v(origin)
    return rg.Plane(rg.Point3d(o.X, o.Y, o.Z), x, y)


def rounded_rect_pdef(width, height, radius, center=(0.0, 0.0)):
    """Closed 2D rounded-rectangle profile in (u,v) coords for build_profile_curve."""
    w = float(width)
    h = float(height)
    if w <= 0 or h <= 0:
        raise ValueError('rounded_rect width/height must be > 0')
    r = float(radius or 0.0)
    cx = float(center[0])
    cy = float(center[1])
    x0 = cx - w * 0.5
    x1 = cx + w * 0.5
    y0 = cy - h * 0.5
    y1 = cy + h * 0.5
    if r <= 1e-9:
        return {'start': [x0, y0], 'segments': [
            {'type': 'line', 'to': [x1, y0]}, {'type': 'line', 'to': [x1, y1]},
            {'type': 'line', 'to': [x0, y1]}, {'type': 'line', 'to': [x0, y0]}]}
    rmax = min(w, h) * 0.5 - 1e-6
    if r > rmax:
        r = rmax
    b = -0.41421356237309503
    return {'start': [x0 + r, y0], 'segments': [
        {'type': 'line', 'to': [x1 - r, y0]},
        {'type': 'arc', 'to': [x1, y0 + r], 'bulge': b},
        {'type': 'line', 'to': [x1, y1 - r]},
        {'type': 'arc', 'to': [x1 - r, y1], 'bulge': b},
        {'type': 'line', 'to': [x0 + r, y1]},
        {'type': 'arc', 'to': [x0, y1 - r], 'bulge': b},
        {'type': 'line', 'to': [x0, y0 + r]},
        {'type': 'arc', 'to': [x0 + r, y0], 'bulge': b}]}


def build_plane_curve(profile, env, tol, plane=None):
    """Build a closed 3D curve on a plane.

    plane: {"origin":[..], "u":[..], "v":[..]} (default world XY at z=0).
    profile:
      {"shape":"rounded_rect", "width":w, "height":h, "radius":r, "center":[u,v]}
      {"shape":"circle", "radius":r, "center":[u,v]}
      {"shape":"ellipse", "radii":[ru,rv], "center":[u,v]}
      OR {"start":[u,v], "segments":[line/arc/interp/ellipse ...]} (same syntax as revolve)"""
    pl = plane if isinstance(plane, rg.Plane) else plane_from_spec(plane or {})
    shape = profile.get('shape')
    if shape in ('circle', 'ellipse'):
        cen = [float(env.num(x)) for x in profile.get('center', [0.0, 0.0])]
        cpl = rg.Plane(pl.PointAt(cen[0], cen[1]), pl.XAxis, pl.YAxis)
        if shape == 'circle':
            return rg.Circle(cpl, float(env.num(profile['radius']))).ToNurbsCurve()
        rad = [float(env.num(x)) for x in env.vec(profile['radii'])]
        return rg.Ellipse(cpl, rad[0], rad[1]).ToNurbsCurve()
    if shape == 'rounded_rect':
        cen = [float(env.num(x)) for x in profile.get('center', [0.0, 0.0])]
        pdef = rounded_rect_pdef(env.num(profile['width']), env.num(profile['height']),
                                 env.num(profile.get('radius', 0.0)), cen)
    else:
        pdef = profile
    crv2d = build_profile_curve(pdef, env, tol, pt=_xy_pt)
    xf = rg.Transform.PlaneToPlane(rg.Plane.WorldXY, pl)
    c = crv2d.DuplicateCurve()
    if not c.Transform(xf):
        raise RuntimeError('plane curve transform failed')
    return c


# ----------------------------------------------------------------------- breps

def normalize_brep(brep, tol, log=None):
    """Make brep solid (cap planar holes if needed) and orient outward."""
    if brep is None:
        return None
    if not brep.IsSolid:
        capped = brep.CapPlanarHoles(float(tol))
        if capped is not None:
            if log is not None:
                log.append('  note: capped planar holes for non-solid brep')
            brep = capped
    try:
        if brep.IsSolid and brep.SolidOrientation == rg.BrepSolidOrientation.Inward:
            brep.Flip()
    except Exception:
        pass
    return brep


def revolve_profile(profile_curve, axis_line, tol, log=None):
    srf = rg.RevSurface.Create(profile_curve, axis_line, 0.0, 2.0 * math.pi)
    if srf is None:
        raise RuntimeError('RevSurface.Create failed')
    brep = None
    try:
        brep = rg.Brep.CreateFromRevSurface(srf, False, False)
    except Exception:
        brep = None
    if brep is None:
        brep = srf.ToBrep()
    if brep is None:
        raise RuntimeError('revolution did not produce a brep')
    try:
        brep.Faces.SplitKinkyFaces(math.radians(1.0), True)
    except Exception:
        pass
    return normalize_brep(brep, tol, log)


def transform_to_frame(geom, origin, z_axis):
    """Map geometry built around world Z at origin -> frame (origin, z_axis)."""
    ez = rg.Vector3d(float(z_axis[0]), float(z_axis[1]), float(z_axis[2]))
    if not ez.Unitize():
        raise ValueError('zero frame axis')
    target = rg.Plane(rg.Point3d(float(origin[0]), float(origin[1]), float(origin[2])), ez)
    xf = rg.Transform.PlaneToPlane(rg.Plane.WorldXY, target)
    g = geom.Duplicate()
    if not g.Transform(xf):
        raise RuntimeError('frame transform failed')
    return g


def make_cylinder(origin, axis, radius, height):
    o = rg.Point3d(*[float(x) for x in origin])
    n = rg.Vector3d(*[float(x) for x in axis])
    if not n.Unitize():
        raise ValueError('zero cylinder axis')
    circle = rg.Circle(rg.Plane(o, n), float(radius))
    return rg.Cylinder(circle, float(height)).ToBrep(True, True)


def brep_volume(brep):
    try:
        mp = rg.VolumeMassProperties.Compute(brep)
        if mp is not None:
            return float(mp.Volume)
    except Exception:
        pass
    return 0.0


def brep_bbox(brep):
    bb = brep.GetBoundingBox(True)
    return [bb.Min.X, bb.Min.Y, bb.Min.Z], [bb.Max.X, bb.Max.Y, bb.Max.Z]


def boolean_difference(target, cutters, tol, log=None):
    res = None
    try:
        res = rg.Brep.CreateBooleanDifference([target], list(cutters), float(tol))
    except Exception as e:
        if log is not None:
            log.append('  boolean exception: %s' % e)
    if not res:
        return None
    # pick the largest solid (abs: open lofts/caps may report negative volume before normalize)
    best = None
    best_v = -1.0
    for b in res:
        v = abs(brep_volume(b))
        if v > best_v:
            best, best_v = b, v
    return normalize_brep(best, tol, log)


def _largest_solid(breps, tol, log=None):
    if not breps:
        return None
    best = None
    best_v = -1.0
    for b in breps:
        v = abs(brep_volume(b))
        if v > best_v:
            best, best_v = b, v
    return normalize_brep(best, tol, log)


def boolean_union(target, tools, tol, log=None):
    try:
        res = rg.Brep.CreateBooleanUnion([target] + list(tools), float(tol))
    except Exception as e:
        if log is not None:
            log.append('  boolean_union exception: %s' % e)
        return None
    return _largest_solid(res, tol, log)


def boolean_intersection(target, tools, tol, log=None):
    try:
        res = rg.Brep.CreateBooleanIntersection([target], list(tools), float(tol))
    except Exception as e:
        if log is not None:
            log.append('  boolean_intersection exception: %s' % e)
        return None
    return _largest_solid(res, tol, log)


# ------------------------------------------------------- general solid primitives

def make_box(center, size, plane=None, round_radius=0.0, tol=0.01, log=None):
    """Axis-aligned-in-frame box centered at `center` with full size [dx,dy,dz]."""
    pl = plane if isinstance(plane, rg.Plane) else frame_plane(center, None, None)
    dx, dy, dz = [float(x) for x in size]
    if dx <= 0 or dy <= 0 or dz <= 0:
        raise ValueError('box size must be > 0')
    b = rg.Box(pl, rg.Interval(-dx * 0.5, dx * 0.5), rg.Interval(-dy * 0.5, dy * 0.5),
               rg.Interval(-dz * 0.5, dz * 0.5)).ToBrep()
    rr = float(round_radius or 0.0)
    if rr > 1e-9:
        b = fillet_brep_edges(b, 'all', rr, tol, log)
    return normalize_brep(b, tol, log)


def make_cone(origin, axis, r_bottom, r_top, height, tol=0.01, log=None):
    """Cylinder / frustum / cone of revolution along `axis` starting at `origin`."""
    rb = float(r_bottom)
    rt = float(r_top)
    h = float(height)
    if h <= 0:
        raise ValueError('cone/cylinder height must be > 0')
    if rb <= 0:
        raise ValueError('r_bottom must be > 0')
    if abs(rb - rt) < 1e-9:
        b = make_cylinder(origin, axis, rb, h)
        return normalize_brep(b, tol, log)
    eps = 1e-9
    if rt <= eps:
        pts = [pt3(0, 0), pt3(rb, 0), pt3(0, h), pt3(0, 0)]
    else:
        pts = [pt3(0, 0), pt3(rb, 0), pt3(rt, h), pt3(0, h), pt3(0, 0)]
    crv = rg.PolylineCurve(pts)
    ax = rg.Line(rg.Point3d(0, 0, 0), rg.Point3d(0, 0, 1))
    b = revolve_profile(crv, ax, tol, log)
    if b is None:
        raise RuntimeError('cone/frustum revolution failed')
    return transform_to_frame(b, origin, axis)


def make_primitive(spec, env, tol, log=None):
    """Build a solid primitive from a model.json spec (see config-schema.md).

    shape: box | cylinder | cone/frustum | sphere | ellipsoid | torus
    All numeric fields may be params/expressions (evaluated through `env`)."""
    shape = spec.get('shape')
    if shape == 'box':
        center = env.vec(spec.get('center', [0.0, 0.0, 0.0]))
        size = env.vec(spec['size'])
        pl = frame_plane(center, spec.get('axis'), spec.get('x_hint'))
        return make_box(center, size, plane=pl, round_radius=env.num(spec.get('round_radius', 0.0)),
                        tol=tol, log=log)
    if shape in ('cylinder', 'cone', 'frustum'):
        origin = env.vec(spec.get('origin', [0.0, 0.0, 0.0]))
        axis = env.vec(spec.get('axis', [0.0, 0.0, 1.0]))
        h = env.num(spec['height'])
        if shape == 'cylinder':
            rb = rt = env.num(spec['radius'])
        else:
            rb = env.num(spec['r_bottom'])
            rt = env.num(spec.get('r_top', 0.0))
        return make_cone(origin, axis, rb, rt, h, tol=tol, log=log)
    if shape == 'sphere':
        center = env.vec(spec.get('center', [0.0, 0.0, 0.0]))
        r = env.num(spec['radius'])
        b = rg.Sphere(rg.Point3d(center[0], center[1], center[2]), float(r)).ToBrep()
        return normalize_brep(b, tol, log)
    if shape == 'ellipsoid':
        center = env.vec(spec.get('center', [0.0, 0.0, 0.0]))
        rad = env.vec(spec['radii'])
        s = rg.Sphere(rg.Point3d.Origin, 1.0).ToNurbsSurface().ToBrep()
        xf = rg.Transform.Scale(rg.Plane.WorldXY, float(rad[0]), float(rad[1]), float(rad[2]))
        if not s.Transform(xf):
            raise RuntimeError('ellipsoid scale failed')
        pl = frame_plane(center, spec.get('axis'), spec.get('x_hint'))
        if not s.Transform(rg.Transform.PlaneToPlane(rg.Plane.WorldXY, pl)):
            raise RuntimeError('ellipsoid frame transform failed')
        return normalize_brep(s, tol, log)
    if shape == 'torus':
        center = env.vec(spec.get('center', [0.0, 0.0, 0.0]))
        pl = frame_plane(center, spec.get('axis'), spec.get('x_hint'))
        major = env.num(spec.get('major_radius', spec.get('radius')))
        minor = env.num(spec['minor_radius'])
        b = rg.Torus(pl, float(major), float(minor)).ToBrep()
        return normalize_brep(b, tol, log)
    raise ValueError('unsupported primitive shape: %s' % shape)


def extrude_profile_plane(profile, env, tol, plane=None, vector=None, log=None):
    """Extrude a closed 2D profile on a plane along `vector` -> capped solid brep."""
    crv = build_plane_curve(profile, env, tol, plane)
    vec = _v(vector)
    if vec.Length < 1e-9:
        raise ValueError('extrude vector is zero')
    srf = rg.Surface.CreateExtrusion(crv, vec)
    if srf is None:
        raise RuntimeError('Surface.CreateExtrusion failed')
    b = srf.ToBrep()
    if b is None:
        raise RuntimeError('extrusion did not produce a brep')
    return normalize_brep(b, tol, log)


def loft_sections(sections, env, tol, closed=False, loft_type='normal', log=None):
    """Loft through closed 2D section curves -> solid brep (capped)."""
    curves = []
    for sec in sections:
        pl = sec.get('plane') if isinstance(sec, dict) else None
        if pl is None and isinstance(sec, dict):
            pl = {'origin': sec.get('origin', [0, 0, 0]), 'u': sec.get('u', [1, 0, 0]),
                  'v': sec.get('v', [0, 1, 0])}
        curves.append(build_plane_curve(sec['profile'], env, tol, pl))
    if len(curves) < 2:
        raise ValueError('loft needs at least 2 sections')
    lt_name = str(loft_type or 'normal').lower()
    lt = {'normal': rg.LoftType.Normal, 'loose': rg.LoftType.Loose, 'tight': rg.LoftType.Tight,
          'straight': rg.LoftType.Straight}.get(lt_name)
    if lt is None:
        raise ValueError('unknown loft_type: %s' % loft_type)
    bs = rg.Brep.CreateFromLoft(curves, rg.Point3d.Unset, rg.Point3d.Unset, lt, bool(closed))
    if not bs:
        raise RuntimeError('Brep.CreateFromLoft returned no breps')
    return _largest_solid(bs, tol, log)


def pipe_brep(points, radius, tol=0.01, interp=True, cap='round', log=None):
    """Round tube along 3D points. interp=True -> smooth cubic rail, else polyline."""
    pts = [_pt(p) for p in points]
    if len(pts) < 2:
        raise ValueError('pipe needs at least 2 rail points')
    if interp and len(pts) >= 3:
        rail = rg.Curve.CreateInterpolatedCurve(pts, 3)
    else:
        rail = rg.PolylineCurve(pts)
    if rail is None:
        raise RuntimeError('could not build pipe rail curve')
    cm = {'round': rg.PipeCapMode.Round, 'flat': rg.PipeCapMode.Flat,
          'none': getattr(rg.PipeCapMode, 'None')}.get(str(cap))
    if cm is None:
        raise ValueError('unknown pipe cap mode: %s' % cap)
    bs = rg.Brep.CreatePipe(rail, float(radius), False, cm, True, float(tol), math.radians(1.0))
    if not bs:
        raise RuntimeError('Brep.CreatePipe returned no breps')
    return _largest_solid(bs, tol, log)


def fillet_brep_edges(brep, edges, radius, tol, log=None):
    """Fillet selected edges (edges='all' or [indices]) with a constant radius."""
    if brep is None:
        raise RuntimeError('fillet target is missing')
    if isinstance(edges, basestring if _is_py2() else str) or edges == 'all' or edges is None:
        idx = list(range(brep.Edges.Count))
    else:
        idx = [int(e) for e in edges]
    if not idx:
        return brep
    arr = System.Array[System.Int32](idx)
    rad = System.Array[System.Double]([float(radius)] * len(idx))
    res = None
    try:
        res = rg.Brep.CreateFilletEdges(brep, arr, rad, rad, rg.BlendType.Fillet, rg.RailType.RollingBall, float(tol))
    except Exception as e:
        if log is not None:
            log.append('  fillet exception: %s' % e)
    if not res:
        raise RuntimeError('fillet failed (radius %.3f on %d edges)' % (float(radius), len(idx)))
    out = _largest_solid(res, tol, log)
    if out is None or not out.IsSolid or brep_volume(out) <= 0:
        raise RuntimeError('fillet produced a non-solid result (radius %.3f on %d edges)' % (float(radius), len(idx)))
    # guard against Rhino's rolling-ball fillet glitches (occasionally returns exploded/corrupt bbox)
    ob0, ob1 = brep_bbox(brep)
    nb0, nb1 = brep_bbox(out)
    for k in range(3):
        if abs(nb0[k] - ob0[k]) > 1.0 or abs(nb1[k] - ob1[k]) > 1.0:
            raise RuntimeError('fillet changed bbox unexpectedly (radius %.3f on %d edges): %s..%s -> %s..%s' % (
                float(radius), len(idx), [round(x, 2) for x in ob0], [round(x, 2) for x in ob1],
                [round(x, 2) for x in nb0], [round(x, 2) for x in nb1]))
    return out


def transform_copy(geom, xf):
    g = geom.Duplicate()
    if not g.Transform(xf):
        raise RuntimeError('geometry transform failed')
    return g


def ensure_outward(geom, log=None):
    """Flip mirrored/left-handed copies back to outward orientation (positive volume)."""
    if isinstance(geom, rg.Mesh):
        if mesh_signed_volume(geom) < 0:
            geom.Flip(True, True, True)
            geom.Normals.ComputeNormals()
            if log is not None:
                log.append('  mesh copy flipped to outward orientation')
    else:
        try:
            if brep_volume(geom) < 0:
                geom.Flip()
                if log is not None:
                    log.append('  brep copy flipped to outward orientation')
        except Exception:
            pass
    return geom


# ------------------------------------------------- internals / shell / structures

def compute_extrude_vector(feat, env, pl):
    """Evaluate an extrude feature's vector from `vector` or `height` (+ optional `dir`)."""
    if feat.get('vector') is not None:
        return _v(env.vec(feat['vector']))
    h = float(env.num(feat['height']))
    if feat.get('dir') is not None:
        d = _unit(_v(env.vec(feat['dir'])))
    else:
        d = pl.Normal
    return rg.Vector3d(d.X * h, d.Y * h, d.Z * h)


def bbox_anchor(bb, mode):
    """Pick a named point on an axis-aligned bbox [(x0,y0,z0),(x1,y1,z1)].

    Single tokens: center, xmin, xmax, ymin, ymax, zmin, zmax, xc/yc/zc, top (= center-center-zmax),
    bottom (= center-center-zmin). A single axis token moves only that axis (others center).
    Combo (3 tokens joined by '-', ',' or spaces, x then y then z): e.g. 'xmin-ymin-zmin' corner,
    'xmax-center-zmax', 'center-ymin-center'. Each axis token is <axis><min|max|center|c|mid> or bare center/c.
    """
    (x0, y0, z0), (x1, y1, z1) = bb
    vals = {'x': {'min': x0, 'max': x1, 'c': (x0 + x1) * 0.5},
            'y': {'min': y0, 'max': y1, 'c': (y0 + y1) * 0.5},
            'z': {'min': z0, 'max': z1, 'c': (z0 + z1) * 0.5}}
    m = str(mode or 'center').strip().lower()
    if m == 'center':
        return (vals['x']['c'], vals['y']['c'], vals['z']['c'])
    if m == 'top':
        return (vals['x']['c'], vals['y']['c'], vals['z']['max'])
    if m == 'bottom':
        return (vals['x']['c'], vals['y']['c'], vals['z']['min'])

    def kind_of(k):
        k = str(k).lower()
        if k in ('min', 'max'):
            return k
        if k in ('c', 'center', 'mid', 'middle'):
            return 'c'
        raise ValueError('bad bbox anchor token %r' % (k,))

    parts = [p for p in re.split(r'[-,\s]+', m) if p]
    if len(parts) == 1 and parts[0][0] in vals and len(parts[0]) > 1:
        ax = parts[0][0]
        pt = [vals['x']['c'], vals['y']['c'], vals['z']['c']]
        pt['xyz'.index(ax)] = vals[ax][kind_of(parts[0][1:])]
        return tuple(pt)
    if len(parts) == 3:
        out = []
        for p, ax in zip(parts, ('x', 'y', 'z')):
            if p in ('center', 'c', 'mid', 'middle'):
                out.append(vals[ax]['c'])
            elif p[0] == ax and len(p) > 1:
                out.append(vals[ax][kind_of(p[1:])])
            else:
                raise ValueError('bad bbox anchor combo token %r for axis %s in %r' % (p, ax, mode))
        return tuple(out)
    raise ValueError('unknown bbox anchor mode: %r (use center|top|bottom|xmin..zmax, or an x-y-z combo like xmin-ymin-zmin)' % (mode,))


def build_inner_cavity(meta, env, thickness, tol, log=None):
    """Analytic inner cavity for hollowing known containers.

    meta = {'kind': 'primitive', 'spec': raw primitive feature}
        or {'kind': 'extrude', 'spec': raw extrude feature}
    Supported: primitive box / cylinder / sphere / ellipsoid / torus; extrude (perpendicular) with
    rounded_rect / circle / ellipse. Returns a closed solid brep (outer shape inset by `thickness`).
    Use `sealed_cavity_brep(outer, inner)` to turn outer + this inner cavity into one hollow solid.
    """
    kind = meta.get('kind')
    spec = meta.get('spec') or {}
    t = float(thickness)
    if t <= 0:
        raise ValueError('hollow thickness must be > 0')
    if kind == 'primitive':
        shape = spec.get('shape')
        if shape == 'box':
            size = [float(x) for x in env.vec(spec['size'])]
            inner = [s - 2.0 * t for s in size]
            if min(inner) <= max(tol, 1e-6):
                raise ValueError('hollow thickness %.3f too large for box size %s' % (t, [round(s, 3) for s in size]))
            rr = float(env.num(spec.get('round_radius', 0.0)))
            rr2 = max(rr - t, 0.0) if rr > 1e-9 else 0.0
            if rr2 < 0.05:
                rr2 = 0.0
            inner_spec = {'shape': 'box', 'center': spec.get('center', [0.0, 0.0, 0.0]),
                          'size': inner, 'round_radius': rr2}
            if spec.get('axis') is not None:
                inner_spec['axis'] = spec['axis']
            if spec.get('x_hint') is not None:
                inner_spec['x_hint'] = spec['x_hint']
            return make_primitive(inner_spec, env, tol, log)
        if shape == 'cylinder':
            origin = env.vec(spec.get('origin', [0.0, 0.0, 0.0]))
            axis = _unit(_v(env.vec(spec.get('axis', [0.0, 0.0, 1.0]))))
            r = float(env.num(spec['radius']))
            h = float(env.num(spec['height']))
            if r - t <= max(tol, 1e-6) or h - 2.0 * t <= max(tol, 1e-6):
                raise ValueError('hollow thickness %.3f too large for cylinder r=%.3f h=%.3f' % (t, r, h))
            inner_spec = {'shape': 'cylinder',
                          'origin': [origin[0] + axis.X * t, origin[1] + axis.Y * t, origin[2] + axis.Z * t],
                          'axis': [axis.X, axis.Y, axis.Z], 'radius': r - t, 'height': h - 2.0 * t}
            return make_primitive(inner_spec, env, tol, log)
        if shape == 'sphere':
            r = float(env.num(spec['radius']))
            if r - t <= max(tol, 1e-6):
                raise ValueError('hollow thickness %.3f too large for sphere radius %.3f' % (t, r))
            inner_spec = {'shape': 'sphere', 'center': spec.get('center', [0.0, 0.0, 0.0]), 'radius': r - t}
            return make_primitive(inner_spec, env, tol, log)
        if shape == 'ellipsoid':
            rad = [float(x) for x in env.vec(spec['radii'])]
            if min(rad) - t <= max(tol, 1e-6):
                raise ValueError('hollow thickness %.3f too large for ellipsoid radii %s' % (t, [round(x, 3) for x in rad]))
            inner_spec = {'shape': 'ellipsoid', 'center': spec.get('center', [0.0, 0.0, 0.0]),
                          'radii': [x - t for x in rad]}
            if spec.get('axis') is not None:
                inner_spec['axis'] = spec['axis']
            if spec.get('x_hint') is not None:
                inner_spec['x_hint'] = spec['x_hint']
            return make_primitive(inner_spec, env, tol, log)
        if shape == 'torus':
            major = float(env.num(spec.get('major_radius', spec.get('radius'))))
            minor = float(env.num(spec['minor_radius']))
            if minor - t <= max(tol, 1e-6):
                raise ValueError('hollow thickness %.3f too large for torus minor radius %.3f' % (t, minor))
            inner_spec = {'shape': 'torus', 'center': spec.get('center', [0.0, 0.0, 0.0]),
                          'major_radius': major, 'minor_radius': minor - t}
            if spec.get('axis') is not None:
                inner_spec['axis'] = spec['axis']
            if spec.get('x_hint') is not None:
                inner_spec['x_hint'] = spec['x_hint']
            return make_primitive(inner_spec, env, tol, log)
        raise ValueError('closed cavity from primitive supports box / cylinder / sphere / ellipsoid / torus (got %r); use shell mode with an open face or model the walls directly' % (shape,))
    if kind == 'extrude':
        pl = plane_from_spec(env_plane_spec(spec.get('plane') or {}, env))
        vec = compute_extrude_vector(spec, env, pl)
        lv = vec.Length
        if lv < 1e-9:
            raise ValueError('extrude vector is zero')
        uv = rg.Vector3d(vec)
        uv.Unitize()
        if abs(_dot(uv, pl.Normal)) < 0.999:
            raise ValueError('closed cavity requires extrusion perpendicular to the profile plane')
        prof = spec.get('profile') or {}
        ph = prof.get('shape')
        cen = [float(env.num(x)) for x in (prof.get('center') or [0.0, 0.0])]
        if lv - 2.0 * t <= max(tol, 1e-6):
            raise ValueError('hollow thickness %.3f too large for extrusion length %.3f' % (t, lv))
        if ph == 'rounded_rect':
            w = float(env.num(prof['width']))
            h = float(env.num(prof['height']))
            r = float(env.num(prof.get('radius', 0.0)))
            if w - 2.0 * t <= max(tol, 1e-6) or h - 2.0 * t <= max(tol, 1e-6):
                raise ValueError('hollow thickness %.3f too large for rounded_rect %.3f x %.3f' % (t, w, h))
            r2 = max(r - t, 0.0) if r > 1e-9 else 0.0
            if r2 < 0.05:
                r2 = 0.0
            inner_prof = {'shape': 'rounded_rect', 'width': w - 2.0 * t, 'height': h - 2.0 * t,
                          'radius': r2, 'center': cen}
        elif ph == 'circle':
            r = float(env.num(prof['radius']))
            if r - t <= max(tol, 1e-6):
                raise ValueError('hollow thickness %.3f too large for circle radius %.3f' % (t, r))
            inner_prof = {'shape': 'circle', 'radius': r - t, 'center': cen}
        elif ph == 'ellipse':
            rad = [float(x) for x in env.vec(prof['radii'])]
            if rad[0] - t <= max(tol, 1e-6) or rad[1] - t <= max(tol, 1e-6):
                raise ValueError('hollow thickness %.3f too large for ellipse radii %.3f, %.3f' % (t, rad[0], rad[1]))
            inner_prof = {'shape': 'ellipse', 'radii': [rad[0] - t, rad[1] - t], 'center': cen}
        else:
            raise ValueError('closed cavity from extrude supports rounded_rect / circle / ellipse profiles only (got %r)' % (ph,))
        o0 = pl.PointAt(0.0, 0.0)
        inner_origin = [o0.X + uv.X * t, o0.Y + uv.Y * t, o0.Z + uv.Z * t]
        inner_pl = {'origin': inner_origin,
                    'u': [pl.XAxis.X, pl.XAxis.Y, pl.XAxis.Z],
                    'v': [pl.YAxis.X, pl.YAxis.Y, pl.YAxis.Z]}
        inner_vec = [uv.X * (lv - 2.0 * t), uv.Y * (lv - 2.0 * t), uv.Z * (lv - 2.0 * t)]
        return extrude_profile_plane(inner_prof, env, tol, plane_from_spec(inner_pl), inner_vec, log)
    raise ValueError('no analytic cavity metadata for hollow (only primitive box/cylinder and extrude rounded_rect/circle/ellipse)')


def sealed_cavity_brep(outer, inner, tol=0.01, log=None):
    """Sealed hollow solid = outer shell + inward-oriented inner shell in ONE Brep.

    Rhino's CreateBooleanDifference returns nothing when a cutter is completely inside the target
    (no surface intersection), even for plain nested boxes (probed 2026-12). Building the two shells
    directly (outer outward + inner flipped inward) gives IsSolid=True and VolumeMassProperties =
    outer - inner, with no boolean involved.
    """
    if outer is None or not outer.IsSolid:
        raise RuntimeError('sealed cavity: outer must be a closed solid')
    if inner is None or not inner.IsSolid:
        raise RuntimeError('sealed cavity: inner must be a closed solid')
    out = outer.DuplicateBrep()
    ic = inner.DuplicateBrep()
    ic.Flip()
    out.Append(ic)
    if not out.IsSolid:
        raise RuntimeError('sealed cavity: combined brep is not solid')
    v = brep_volume(out)
    if v <= 0:
        out.Flip()
        v = brep_volume(out)
    if v <= 0:
        raise RuntimeError('sealed cavity: non-positive volume (inner larger than outer?)')
    if v >= brep_volume(outer) - 1e-9:
        raise RuntimeError('sealed cavity: inner cavity removed no material')
    if log is not None:
        log.append('  sealed cavity: outer %.3f - inner %.3f = %.3f (faces %d)' % (
            brep_volume(outer), brep_volume(inner), v, out.Faces.Count))
    return out


def select_open_faces(brep, open_spec, tol):
    """Resolve hollow `open` spec ('top' | 'bottom' | [face indices]) -> face index list."""
    if isinstance(open_spec, (list, tuple)):
        idx = [int(i) for i in open_spec]
        for i in idx:
            if i < 0 or i >= brep.Faces.Count:
                raise ValueError('hollow open face index out of range: %d (faces=%d)' % (i, brep.Faces.Count))
        return idx
    s = str(open_spec).lower()
    if s in ('top', 'bottom'):
        best = None
        best_z = 0.0
        for i in range(brep.Faces.Count):
            f = brep.Faces[i]
            try:
                if not f.IsPlanar(float(tol)):
                    continue
                du = f.Domain(0)
                dv = f.Domain(1)
                n = f.NormalAt(du.Mid, dv.Mid)
                if abs(n.Z) < 0.9:
                    continue
                z = f.GetBoundingBox(True).Center.Z
            except Exception:
                continue
            if best is None or (s == 'top' and z > best_z) or (s == 'bottom' and z < best_z):
                best = i
                best_z = z
        if best is None:
            raise RuntimeError('hollow: no planar %s face (normal along +/-Z) found' % s)
        return [best]
    raise ValueError('unknown hollow open spec: %r (use "none", "top", "bottom" or face index list)' % (open_spec,))


def shell_brep(brep, face_indices, thickness, tol, log=None):
    """Hollow a brep by removing `face_indices` openings, wall thickness `thickness` (closed thick solid)."""
    arr = System.Array[System.Int32]([int(i) for i in face_indices])
    res = None
    try:
        res = rg.Brep.CreateShell(brep, arr, float(thickness), float(tol))
    except Exception as e:
        if log is not None:
            log.append('  shell exception: %s' % e)
    if not res:
        raise RuntimeError('Brep.CreateShell returned no breps (thickness %.3f on faces %s)' % (float(thickness), list(face_indices)))
    out = _largest_solid(res, tol, log)
    if out is None or not out.IsSolid or brep_volume(out) <= 0:
        raise RuntimeError('shell produced a non-solid result')
    return out


def screw_post_brep(origin, axis, height, r_outer, r_pilot=0.0, pilot_depth=0.0, r_base=0.0, base_height=0.0,
                    tol=0.01, log=None):
    """Mounting boss / screw post built as one closed profile of revolution (no booleans).

    origin/axis: base center and growth direction; height: total post height.
    pilot_depth >= height -> through hole; 0 or r_pilot <= 0 -> solid peg.
    r_base/base_height: optional wider flange at the base (r_base > r_outer, base_height <= height).
    Pilot hole is measured from the top (free end) downward.
    """
    o = _v(origin)
    ax = _unit(_v(axis))
    h = float(height)
    ro = float(r_outer)
    rp = float(r_pilot or 0.0)
    pd = float(pilot_depth or 0.0)
    rb = float(r_base or 0.0)
    bh = float(base_height or 0.0)
    if h <= 0 or ro <= 0:
        raise ValueError('screw_post height and r_outer must be > 0')
    if rp > 1e-9 and rp >= ro - 1e-6:
        raise ValueError('screw_post r_pilot (%.3f) must be < r_outer (%.3f)' % (rp, ro))
    flange = rb > ro + 1e-9 and bh > 1e-9
    if rb > 1e-9 and bh > 1e-9 and rb < ro - 1e-9:
        raise ValueError('screw_post r_base (%.3f) must be >= r_outer (%.3f)' % (rb, ro))
    bhh = min(bh, h) if flange else 0.0
    r0 = rb if flange else ro
    has_pilot = rp > 1e-9 and pd > 1e-9
    through = has_pilot and pd >= h - 1e-6

    if through:
        pts = [(rp, 0.0), (r0, 0.0)]
        if flange:
            pts += [(r0, bhh), (ro, bhh)]
        pts += [(ro, h), (rp, h), (rp, 0.0)]
    else:
        pts = [(0.0, 0.0), (r0, 0.0)]
        if flange:
            pts += [(r0, bhh), (ro, bhh)]
        pts += [(ro, h)]
        if has_pilot:
            pts += [(rp, h), (rp, h - pd), (0.0, h - pd)]
        else:
            pts += [(0.0, h)]
        pts.append((0.0, 0.0))

    crv = rg.PolylineCurve([pt3(r, z) for r, z in pts])
    ax_line = rg.Line(rg.Point3d(0, 0, 0), rg.Point3d(0, 0, 1))
    body = revolve_profile(crv, ax_line, tol, log)
    if body is None or not body.IsSolid:
        raise RuntimeError('screw_post revolution failed')
    return transform_to_frame(body, (o.X, o.Y, o.Z), (ax.X, ax.Y, ax.Z))


def rib_brep(origin, length_dir, height_dir, length, height, height_end=0.0, thickness=1.5, tol=0.01, log=None):
    """Gusset / rib / partition plate: triangular (height_end=0), trapezoid (0<height_end<height) or
    rectangular divider (height_end == height), extruded by `thickness`.

    origin: base start point at the wall; u = length_dir (inward); v = height_dir (orthogonalized);
    plate is centered on the u-v plane (thickness / 2 each side). Profile: (0,0) -> (length,0)
    -> (length, height_end) [if > 0] -> (0, height) -> close.
    """
    o = _v(origin)
    u = _unit(_v(length_dir))
    hd = _v(height_dir)
    v = hd - u * _dot(hd, u)
    if not v.Unitize():
        raise ValueError('rib height_dir must not be parallel to length_dir')
    n = rg.Vector3d.CrossProduct(u, v)
    if not n.Unitize():
        raise ValueError('rib frame is degenerate')
    lg = float(length)
    hh = float(height)
    he = float(height_end or 0.0)
    th = float(thickness)
    if lg <= 0 or hh <= 0 or th <= 0:
        raise ValueError('rib length / height / thickness must be > 0')
    if he < -1e-9 or he > hh + 1e-9:
        raise ValueError('rib height_end must satisfy 0 <= height_end <= height')

    def P3(a, b, c):
        return rg.Point3d(o.X + u.X * a + v.X * b + n.X * c,
                          o.Y + u.Y * a + v.Y * b + n.Y * c,
                          o.Z + u.Z * a + v.Z * b + n.Z * c)

    c0 = -th * 0.5
    pts = [P3(0.0, 0.0, c0), P3(lg, 0.0, c0)]
    if he > 1e-9:
        pts.append(P3(lg, he, c0))
    pts.append(P3(0.0, hh, c0))
    pts.append(P3(0.0, 0.0, c0))
    crv = rg.PolylineCurve(pts)
    srf = rg.Surface.CreateExtrusion(crv, rg.Vector3d(n.X * th, n.Y * th, n.Z * th))
    if srf is None:
        raise RuntimeError('rib extrusion failed')
    return normalize_brep(srf.ToBrep(), tol, log)


# ----------------------------------------------------------------------- meshes

def _dot(a, b):
    return a.X * b.X + a.Y * b.Y + a.Z * b.Z


def _unit(v):
    u = _v(v)
    if not u.Unitize():
        raise ValueError('zero-length vector')
    return u


class Frame(object):
    """Right-handed orthonormal frame in 3D."""

    def __init__(self, origin, z_axis, x_hint=None):
        self.o = _v(origin)
        ez = _unit(z_axis)
        hint = _v(x_hint) if x_hint else rg.Vector3d(1, 0, 0)
        if abs(_dot(hint, ez)) > 0.95:
            hint = rg.Vector3d(0, 1, 0)
        ex = hint - ez * _dot(hint, ez)
        ex = _unit(ex)
        ey = rg.Vector3d.CrossProduct(ez, ex)
        self.ex, self.ey, self.ez = ex, ey, ez

    def pt(self, r, ang, t):
        v = self.o + self.ex * (r * math.cos(ang)) + self.ey * (r * math.sin(ang)) + self.ez * t
        return rg.Point3d(v.X, v.Y, v.Z)


def _v(v):
    if isinstance(v, rg.Vector3d):
        return rg.Vector3d(v)
    if isinstance(v, rg.Point3d):
        return rg.Vector3d(v.X, v.Y, v.Z)
    return rg.Vector3d(float(v[0]), float(v[1]), float(v[2]))


def _pt(p):
    if isinstance(p, rg.Point3d):
        return rg.Point3d(p)
    return rg.Point3d(float(p[0]), float(p[1]), float(p[2]))


def mesh_signed_volume(m):
    vol = 0.0
    for i in range(m.Faces.Count):
        f = m.Faces[i]
        a = rg.Vector3d(m.Vertices[f.A].X, m.Vertices[f.A].Y, m.Vertices[f.A].Z)
        b = rg.Vector3d(m.Vertices[f.B].X, m.Vertices[f.B].Y, m.Vertices[f.B].Z)
        c = rg.Vector3d(m.Vertices[f.C].X, m.Vertices[f.C].Y, m.Vertices[f.C].Z)
        vol += _dot(a, rg.Vector3d.CrossProduct(b, c))
        if f.IsQuad:
            d = rg.Vector3d(m.Vertices[f.D].X, m.Vertices[f.D].Y, m.Vertices[f.D].Z)
            vol += _dot(a, rg.Vector3d.CrossProduct(c, d))
    return vol / 6.0


def fix_mesh(m, log=None, label=''):
    m.Normals.ComputeNormals()
    v = mesh_signed_volume(m)
    if v < 0:
        m.Flip(True, True, True)
        m.Normals.ComputeNormals()
        if log is not None:
            log.append('  mesh %s flipped (volume %.3f -> outward)' % (label, -v))
    m.Compact()
    return m


def knurl_ring_mesh(origin, axis, t0, t1, r_out, r_root, r_inner, flutes,
                    land_frac=0.42, ramp_frac=0.17, end_chamfer=0.07, x_hint=None):
    """Closed fluted band around `axis` (straight knurl) built as a quad mesh."""
    fr = Frame(origin, axis, x_hint)
    N = int(flutes)
    pitch = 2.0 * math.pi / N
    l = pitch * float(land_frac)
    rp = pitch * float(ramp_frac)
    a = [-0.5 * l, 0.5 * l, 0.5 * l + rp, pitch - 0.5 * l - rp]
    radii = [r_out, r_out, r_root, r_root]
    M = 4 * N
    ang = []
    rad = []
    for k in range(N):
        for j in range(4):
            ang.append(k * pitch + a[j])
            rad.append(radii[j])
    ch = float(end_chamfer)
    rows_t = [t0, t0 + 0.09, t1 - 0.09, t1]
    rows_off = [-ch, 0.0, 0.0, -ch]
    m = rg.Mesh()
    # outer rings: row-major [row][m]
    for j in range(4):
        for i in range(M):
            p = fr.pt(rad[i] + rows_off[j], ang[i], rows_t[j])
            m.Vertices.Add(p)
    # inner rings: [0]=t0, [1]=t1 at r_inner
    base_in = 4 * M
    for j, tt in enumerate([t0, t1]):
        for i in range(M):
            p = fr.pt(r_inner, ang[i], tt)
            m.Vertices.Add(p)
    idx = lambda j, i: j * M + (i % M)
    inn = lambda j, i: base_in + j * M + (i % M)
    # outer wall
    for j in range(3):
        for i in range(M):
            m.Faces.AddFace(idx(j, i), idx(j, i + 1), idx(j + 1, i + 1), idx(j + 1, i))
    # top annulus (outer row 3 <-> inner row 1)
    for i in range(M):
        m.Faces.AddFace(idx(3, i), idx(3, i + 1), inn(1, i + 1), inn(1, i))
    # bottom annulus (inner row 0 <-> outer row 0)
    for i in range(M):
        m.Faces.AddFace(inn(0, i), inn(0, i + 1), idx(0, i + 1), idx(0, i))
    # inner wall
    for i in range(M):
        m.Faces.AddFace(inn(0, i), inn(1, i), inn(1, i + 1), inn(0, i + 1))
    return m


def dial_mark_box(origin, axis, r0, r1, angle_deg, width, t0, t1):
    """Oriented box on a dial face (12 o'clock = 0 deg, clockwise positive)."""
    P = _pt(origin)
    a = _unit(axis)
    up = rg.Vector3d(0, 0, 1)
    u = up - a * _dot(up, a)
    if not u.Unitize():
        raise ValueError('dial axis parallel to world Z: no 12 o\'clock direction')
    v = rg.Vector3d.CrossProduct(u, a)  # dial-right
    phi = math.radians(float(angle_deg))
    d = u * math.cos(phi) + v * math.sin(phi)
    lateral = v * math.cos(phi) - u * math.sin(phi)
    # plane with X=d, Y=-lateral -> Z = d x (-lateral) = a  (right-handed)
    base = P + a * float(t0) + d * (0.5 * (float(r0) + float(r1)))
    plane = rg.Plane(base, d, lateral * -1.0)
    box = rg.Box(plane, rg.Interval(-0.5 * (float(r1) - float(r0)), 0.5 * (float(r1) - float(r0))),
                 rg.Interval(-0.5 * float(width), 0.5 * float(width)),
                 rg.Interval(0.0, float(t1) - float(t0)))
    return box.ToBrep()


def mesh_bbox(m):
    bb = m.GetBoundingBox(True)
    return [bb.Min.X, bb.Min.Y, bb.Min.Z], [bb.Max.X, bb.Max.Y, bb.Max.Z]


def write_3dm(doc, path):
    if os.path.exists(path):
        os.remove(path)
    opt = Rhino.FileIO.FileWriteOptions()
    for k, val in [('SuppressDialogBoxes', True), ('UpdateDocumentPath', False), ('IncludePreviewImage', True),
                   ('WriteSelectedObjectsOnly', False), ('WriteGeometryOnly', False)]:
        try:
            setattr(opt, k, val)
        except Exception:
            pass
    return bool(doc.Write3dmFile(path, opt))


def export_glb(path, doc):
    if os.path.exists(path):
        os.remove(path)
    opts = Rhino.FileIO.FileGltfWriteOptions()
    settings = [('MapZToY', True), ('ExportMaterials', True), ('CullBackfaces', False),
                ('UseDisplayColorForUnsetMaterials', True), ('UseRenderMeshes', True),
                ('ExportTextureCoordinates', False), ('ExportVertexNormals', True),
                ('ExportOpenMeshes', True), ('ExportVertexColors', False),
                ('UseDracoCompression', False), ('ExportLayers', True)]
    for k, v in settings:
        try:
            setattr(opts, k, v)
        except Exception:
            pass
    ok = Rhino.FileIO.FileGltf.Write(path, doc, opts)
    return bool(ok) and os.path.exists(path)
