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


def arc_from_bulge(p0, p1, bulge):
    """2D points (r,z) + bulge -> Rhino Arc (3-point)."""
    dx = p1[0] - p0[0]
    dz = p1[1] - p0[1]
    L = math.sqrt(dx * dx + dz * dz)
    if L < 1e-12:
        raise ValueError('zero-length arc segment')
    mx = (p0[0] + p1[0]) * 0.5 - dz / L * bulge * L * 0.5
    mz = (p0[1] + p1[1]) * 0.5 + dx / L * bulge * L * 0.5
    return rg.Arc(pt3(p0[0], p0[1]), pt3(mx, mz), pt3(p1[0], p1[1]))


def build_profile_curve(pdef, env, tol):
    """Build a planar (r,z) profile -> curve in world XZ plane (y=0).

    pdef = {"start":[r,z], "segments":[
        {"type":"line","to":[r,z]},
        {"type":"arc","to":[r,z],"bulge":-0.4142},
        {"type":"interp","pts":[[r,z],...]},
        {"type":"ellipse","center":[r0,z0],"radii":[a,b],"t0":deg,"t1":deg,"n":24}
    ]}"""
    cur = env.vec(pdef['start'])
    segs = []
    for s in pdef.get('segments', []):
        typ = s.get('type', 'line')
        if typ == 'line':
            nxt = env.vec(s['to'])
            c = rg.LineCurve(pt3(cur[0], cur[1]), pt3(nxt[0], nxt[1]))
        elif typ == 'arc':
            nxt = env.vec(s['to'])
            b = float(env.num(s.get('bulge', 1.0)))
            arc = arc_from_bulge(cur, nxt, b)
            c = rg.ArcCurve(arc)
        elif typ == 'interp':
            pts = [pt3(cur[0], cur[1])] + [pt3(*env.vec(q)) for q in s['pts']]
            c = rg.NurbsCurve.Create(False, int(s.get('degree', 3)), pts)
        elif typ in ('ellipse', 'ellipse_interp'):
            cen = env.vec(s['center'])
            rad = env.vec(s['radii'])
            t0 = math.radians(float(env.num(s['t0'])))
            t1 = math.radians(float(env.num(s['t1'])))
            n = int(s.get('n', 24))
            pts = [pt3(cur[0], cur[1])]
            for i in range(1, n + 1):
                t = t0 + (t1 - t0) * float(i) / n
                pts.append(pt3(cen[0] + rad[0] * math.cos(t), cen[1] + rad[1] * math.sin(t)))
            # cubic through the sampled ellipse points (smooth, no facet bands)
            c = rg.NurbsCurve.Create(False, int(s.get('degree', 3)), pts)
        else:
            raise ValueError('unknown segment type: ' + str(typ))
        if c is None:
            raise RuntimeError('segment build failed: %r' % (s,))
        segs.append(c)
        e = c.PointAtEnd
        cur = (e.X, e.Z)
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
    # pick the largest solid
    best = None
    best_v = -1.0
    for b in res:
        v = brep_volume(b)
        if v > best_v:
            best, best_v = b, v
    return normalize_brep(best, tol, log)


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


def _dot(a, b):
    return a.X * b.X + a.Y * b.Y + a.Z * b.Z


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
