# -*- coding: utf-8 -*-
"""Na modeling - feature-tree interpreter (stage M2: parametric build).

Run inside Rhino on a blank document:
    Rhino.exe /nosplash /notemplate /runscript="_-RunPythonScript <this>"
with NM_CFG pointing to a model.json (see templates/model.example.json).

model.json top level:
  work_dir, out_3dm, export_glb, glb_name, tolerance
  params   : ordered numbers / expressions (may reference earlier params + math.*)
  layers   : [{"name": "01 Body Cream", "hex": "#ECE6D8"}, ...]
  materials: {"M-01": {"name": "M-01 Cream Matte", "hex": "#E9E2D2", "roughness": 0.55, "metallic": 0.0}, ...}
  features : [   # executed in order; all numbers may be expressions over earlier params
     {"type": "revolve", "name": "...", "layer": "<layer name>", "material": "M-xx",
      "frame": {"origin": [x,y,z], "z": [x,y,z]}            # optional, default world Z
      "profile": {"start": [r,z], "segments": [line/arc+bulge/interp/ellipse ...]}},
     {"type": "primitive", "name": "...", "layer": "...", "material": "...",
      "shape": "box|cylinder|cone|frustum|sphere|ellipsoid|torus", ...fields...},
     {"type": "extrude", "name": "...", "layer": "...", "material": "...",
      "plane": {"origin": [x,y,z], "u": [..], "v": [..]}, "profile": {...}, "vector"|[dx,dy,dz] or "height"+"dir"},
     {"type": "loft", "name": "...", "layer": "...", "material": "...",
      "sections": [{"plane": {...}, "profile": {...}}, ...], "closed": false, "loft_type": "normal"},
     {"type": "pipe", "name": "...", "layer": "...", "material": "...",
      "rail": [[x,y,z], ...], "radius": r, "interp": true, "cap": "round|flat|none"},
     {"type": "boolean_cut", "target": "<object name>", "cutters": [primitive-spec or cylinder ...]},
     {"type": "boolean", "op": "cut|union|intersect", "target": "<object name>",
      "tools": [{"ref": "<object name>"} | primitive-spec, ...], "consume": false},
     {"type": "fillet", "target": "<object name>", "radius": r, "edges": "all"|[edge indices]},
     {"type": "pattern", "source": "<object name>", "mode": "linear|circular|mirror", ...},
     {"type": "knurl_ring", "name": "...", "layer": "...", "material": "...",
      "origin": [x,y,z], "axis": [x,y,z], "t0": .., "t1": .., "r_out": .., "r_root": .., "r_inner": ..,
      "flutes": 52, "land_frac": 0.42, "ramp_frac": 0.17, "end_chamfer": 0.07},
     {"type": "dial_mark", "name": "...", "layer": "...", "material": "...",
      "origin": [x,y,z], "axis": [x,y,z], "r0": .., "r1": .., "angle_deg": 0, "width": .., "t0": .., "t1": ..},
     {"type": "hollow", "target": "<object name>", "thickness": t, "open": "top|bottom|none|[faces]", "mode": "shell|cavity"},
     {"type": "screw_post", "name": "...", "layer": "...", "material": "...", "anchor": {...}|"origin": [x,y,z],
      "axis": [0,0,1], "height": h, "r_outer": ro, "r_pilot": rp, "pilot_depth": d, "r_base": rb, "base_height": bh,
      "union_to": "<object name>"},
     {"type": "rib", "name": "...", "layer": "...", "material": "...", "anchor": {...}|"origin": [x,y,z],
      "length_dir": [1,0,0], "height_dir": [0,0,1], "length": l, "height": h, "height_end": he, "thickness": th,
      "union_to": "<object name>"},
     {"type": "note", "text": "..."} ]
  primitive / extrude also accept "anchor": {"on": "<object>", "at": "zmin|xmin-ymin-zmin|...", "offset": [dx,dy,dz]}
  checks   : [{"name": "...", "type": "bbox_inside|gap|no_overlap", ...}]  (layout/interference assertions)
  expected : {"objects": [...], "bbox_min": [..], "bbox_max": [..], "bbox_tol": 0.5}
See references/config-schema.md for every field and references/cookbook.md for recipes.
"""
import math
import os
import sys
import time
import traceback
from collections import OrderedDict

import Rhino
import Rhino.Geometry as rg
import scriptcontext as sc

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import nm_rhino_lib as L


def _fmt(v):
    if isinstance(v, float):
        return ('%.6g' % v)
    return str(v)


def summarize(doc, name, entry):
    g = entry['geom']
    item = OrderedDict()
    item['name'] = name
    item['kind'] = entry['kind']
    item['layer'] = entry['layer_name']
    item['material'] = entry['mat_key']
    item['material_name'] = entry['mat_name']
    if entry['kind'] == 'brep':
        bmin, bmax = L.brep_bbox(g)
        item['closed'] = bool(g.IsSolid)
        item['faces'] = int(g.Faces.Count)
        item['volume_mm3'] = round(L.brep_volume(g), 3)
    else:
        bmin, bmax = L.mesh_bbox(g)
        item['closed'] = bool(g.IsClosed)
        item['faces'] = int(g.Faces.Count)
        item['volume_mm3'] = round(L.mesh_signed_volume(g), 3)
    item['bbox_min'] = [round(x, 3) for x in bmin]
    item['bbox_max'] = [round(x, 3) for x in bmax]
    return item


def main():
    cfg_path = L.cfg_path()
    cfg = L.load_json(cfg_path)
    work = cfg['work_dir']
    lines = []
    report = OrderedDict(script='nm_model', time=time.strftime('%Y-%m-%d %H:%M:%S'), config=cfg_path, ok=False)
    ok = False
    try:
        doc = sc.doc
        tol = float(cfg.get('tolerance', 0.01))
        env = L.Env(cfg.get('params', {}))
        lines.append('params: ' + ', '.join('%s=%s' % (k, _fmt(v)) for k, v in env.vals.items()))
        report['params'] = OrderedDict((k, v) for k, v in env.vals.items())

        L.reset_doc(doc, True, tol)
        lines.append('doc reset: units=%s tol=%s objects=%d' % (doc.ModelUnitSystem, doc.ModelAbsoluteTolerance, doc.Objects.Count))

        # layers
        layer_idx = OrderedDict()
        for ld in cfg.get('layers', []):
            idx = L.add_layer(doc, ld['name'], ld.get('hex', '#CCCCCC'))
            layer_idx[ld['name']] = idx
            lines.append('layer [%d] %s %s' % (idx, ld['name'], ld.get('hex', '#CCCCCC')))

        # materials
        mats = OrderedDict()
        for key, mdef in cfg.get('materials', {}).items():
            md = dict(mdef)
            md.setdefault('name', key)
            rm = L.ensure_render_material(doc, md)
            mats[key] = {'rm': rm, 'name': md['name'], 'hex': md.get('hex', '#CCCCCC')}
            lines.append('material %s -> %s' % (key, md['name']))

        objs = OrderedDict()

        def attrs_of(feat):
            lname = feat.get('layer')
            if lname not in layer_idx:
                raise RuntimeError('unknown layer %r in feature %r' % (lname, feat.get('name')))
            mkey = feat.get('material')
            if mkey not in mats:
                raise RuntimeError('unknown material %r in feature %r' % (mkey, feat.get('name')))
            return lname, mkey

        def make_entry(kind, geom, lname, mkey):
            return {'kind': kind, 'geom': geom, 'layer': layer_idx[lname], 'layer_name': lname,
                    'mat_key': mkey, 'mat_name': mats[mkey]['name'], 'mat': mats[mkey]['rm'],
                    'color': L.hex_to_color(mats[mkey]['hex'])}

        def log_geom(label, geom):
            if isinstance(geom, rg.Mesh):
                bmin, bmax = L.mesh_bbox(geom)
                lines.append('  %s mesh verts=%d faces=%d closed=%s vol=%.3f bbox=%s..%s' % (
                    label, geom.Vertices.Count, geom.Faces.Count, geom.IsClosed, L.mesh_signed_volume(geom),
                    [round(x, 2) for x in bmin], [round(x, 2) for x in bmax]))
            else:
                bmin, bmax = L.brep_bbox(geom)
                lines.append('  %s solid=%s faces=%d vol=%.3f bbox=%s..%s' % (
                    label, geom.IsSolid, geom.Faces.Count, L.brep_volume(geom),
                    [round(x, 2) for x in bmin], [round(x, 2) for x in bmax]))

        def put(name, geom, lname, mkey, kind=None, meta=None):
            if name in objs:
                raise RuntimeError('duplicate object name: ' + name)
            if kind is None:
                kind = 'mesh' if isinstance(geom, rg.Mesh) else 'brep'
            objs[name] = make_entry(kind, geom, lname, mkey)
            if meta is not None:
                objs[name]['meta'] = meta
            return objs[name]

        def tool_geom(spec):
            if 'ref' in spec:
                rn = spec['ref']
                if rn not in objs:
                    raise RuntimeError('boolean tool ref not found: ' + str(rn))
                return objs[rn]['geom'].Duplicate()
            return L.make_primitive(spec, env, tol, lines)

        def geom_bbox(entry):
            if entry['kind'] == 'mesh':
                return L.mesh_bbox(entry['geom'])
            return L.brep_bbox(entry['geom'])

        def anchor_point(anchor):
            """Resolve {"on": object, "at": bbox anchor, "offset": [dx,dy,dz]} -> world point."""
            if not isinstance(anchor, dict):
                raise RuntimeError('anchor must be {"on": "<object>", "at": "...", "offset": [dx,dy,dz]}')
            on = anchor.get('on')
            if on not in objs:
                raise RuntimeError('anchor object not found: %r' % (on,))
            base = L.bbox_anchor(geom_bbox(objs[on]), anchor.get('at', 'zmin'))
            off = env.vec(anchor.get('offset', [0.0, 0.0, 0.0]))
            return [base[0] + float(off[0]), base[1] + float(off[1]), base[2] + float(off[2])]

        for fi, feat in enumerate(cfg.get('features', [])):
            typ = feat.get('type')
            name = feat.get('name') or ('feature_%02d' % fi)
            lines.append('--- feature %d: %s [%s]' % (fi, name, typ))
            if typ == 'revolve':
                lname, mkey = attrs_of(feat)
                crv = L.build_profile_curve(feat['profile'], env, tol)
                lines.append('  profile closed=%s length=%.3f bbox=%s..%s' % (
                    crv.IsClosed, crv.GetLength(), crv.GetBoundingBox(True).Min, crv.GetBoundingBox(True).Max))
                axis = rg.Line(rg.Point3d(0, 0, 0), rg.Point3d(0, 0, 1))
                brep = L.revolve_profile(crv, axis, tol, lines)
                fr = feat.get('frame')
                if fr:
                    brep = L.transform_to_frame(brep, env.vec(fr['origin']), env.vec(fr['z']))
                brep = L.normalize_brep(brep, tol, lines)
                if brep is None:
                    raise RuntimeError('revolve produced no geometry for ' + name)
                log_geom('revolve ' + name, brep)
                put(name, brep, lname, mkey)
            elif typ == 'boolean_cut':
                tgt = feat.get('target') or name
                if tgt not in objs or objs[tgt]['kind'] != 'brep':
                    raise RuntimeError('boolean_cut target not found: ' + tgt)
                cutters = []
                for c in feat.get('cutters', []):
                    if c.get('shape', 'cylinder') == 'cylinder' and c.get('radius') is not None:
                        cutters.append(L.make_cylinder(env.vec(c['origin']), env.vec(c['axis']),
                                                       env.num(c['radius']), env.num(c['height'])))
                    else:
                        cutters.append(L.make_primitive(c, env, tol, lines))
                res = L.boolean_difference(objs[tgt]['geom'], cutters, tol, lines)
                if res is None:
                    raise RuntimeError('boolean_cut failed for %s (%d cutters)' % (tgt, len(cutters)))
                objs[tgt]['geom'] = res
                objs[tgt].pop('meta', None)
                log_geom('cut %s with %d cutter(s)' % (tgt, len(cutters)), res)
            elif typ == 'boolean':
                target = feat.get('target')
                if target not in objs or objs[target]['kind'] != 'brep':
                    raise RuntimeError('boolean target is not a brep object: %r' % (target,))
                op = feat.get('op', 'cut')
                tools = [tool_geom(ts) for ts in feat.get('tools', [])]
                if not tools:
                    raise RuntimeError('boolean needs at least one tool')
                if op == 'cut':
                    res = L.boolean_difference(objs[target]['geom'], tools, tol, lines)
                elif op == 'union':
                    res = L.boolean_union(objs[target]['geom'], tools, tol, lines)
                elif op in ('intersect', 'intersection'):
                    res = L.boolean_intersection(objs[target]['geom'], tools, tol, lines)
                else:
                    raise RuntimeError('unknown boolean op: ' + str(op))
                if res is None:
                    raise RuntimeError('boolean %s failed for %s' % (op, target))
                objs[target]['geom'] = res
                objs[target].pop('meta', None)
                log_geom('boolean %s %s (%d tools)' % (op, target, len(tools)), res)
                if feat.get('consume'):
                    for ts in feat.get('tools', []):
                        rn = ts.get('ref') if isinstance(ts, dict) else None
                        if rn and rn != target and rn in objs:
                            del objs[rn]
                            lines.append('  consumed tool object: ' + rn)
            elif typ == 'primitive':
                lname, mkey = attrs_of(feat)
                spec = dict(feat)
                anc = spec.pop('anchor', None)
                if anc is not None:
                    shape = spec.get('shape')
                    if shape in ('box', 'sphere', 'ellipsoid', 'torus'):
                        if spec.get('center') is not None:
                            raise RuntimeError('%s: give either center or anchor, not both' % name)
                        spec['center'] = anchor_point(anc)
                    else:
                        if spec.get('origin') is not None:
                            raise RuntimeError('%s: give either origin or anchor, not both' % name)
                        spec['origin'] = anchor_point(anc)
                brep = L.normalize_brep(L.make_primitive(spec, env, tol, lines), tol, lines)
                if brep is None:
                    raise RuntimeError('primitive produced no geometry for ' + name)
                log_geom('primitive ' + str(spec.get('shape')), brep)
                put(name, brep, lname, mkey, meta={'kind': 'primitive', 'spec': spec})
            elif typ == 'extrude':
                lname, mkey = attrs_of(feat)
                spec = dict(feat)
                anc = spec.pop('anchor', None)
                pl_spec = dict(spec.get('plane') or {})
                if anc is not None:
                    if pl_spec.get('origin') is not None:
                        raise RuntimeError('%s: give either plane.origin or anchor, not both' % name)
                    pl_spec['origin'] = anchor_point(anc)
                if pl_spec:
                    spec['plane'] = pl_spec
                pl = L.plane_from_spec(L.env_plane_spec(pl_spec, env))
                vec = L.compute_extrude_vector(spec, env, pl)
                brep = L.extrude_profile_plane(spec['profile'], env, tol, pl, vec, lines)
                if brep is None:
                    raise RuntimeError('extrude produced no geometry for ' + name)
                log_geom('extrude', brep)
                put(name, brep, lname, mkey, meta={'kind': 'extrude', 'spec': spec})
            elif typ == 'loft':
                lname, mkey = attrs_of(feat)
                sections = []
                for sec in feat.get('sections', []):
                    if sec.get('plane') is not None:
                        ps = L.env_plane_spec(sec.get('plane'), env)
                    else:
                        ps = L.env_plane_spec(sec, env)
                        ps['profile'] = sec.get('profile')
                    sections.append({'plane': ps, 'profile': sec['profile']} if sec.get('plane') is not None else ps)
                brep = L.loft_sections(sections, env, tol,
                                       closed=bool(feat.get('closed', False)),
                                       loft_type=feat.get('loft_type', 'normal'), log=lines)
                if brep is None:
                    raise RuntimeError('loft produced no geometry for ' + name)
                log_geom('loft', brep)
                put(name, brep, lname, mkey)
            elif typ == 'pipe':
                lname, mkey = attrs_of(feat)
                pts = [env.vec(p) for p in feat.get('rail', [])]
                brep = L.pipe_brep(pts, float(env.num(feat['radius'])), tol=tol,
                                   interp=bool(feat.get('interp', True)), cap=feat.get('cap', 'round'),
                                   log=lines)
                if brep is None:
                    raise RuntimeError('pipe produced no geometry for ' + name)
                log_geom('pipe', brep)
                put(name, brep, lname, mkey)
            elif typ == 'fillet':
                target = feat.get('target')
                if target not in objs or objs[target]['kind'] != 'brep':
                    raise RuntimeError('fillet target is not a brep object: %r' % (target,))
                res = L.fillet_brep_edges(objs[target]['geom'], feat.get('edges', 'all'),
                                          float(env.num(feat['radius'])), tol, lines)
                objs[target]['geom'] = res
                objs[target].pop('meta', None)
                log_geom('fillet ' + target, res)
            elif typ == 'pattern':
                src = feat.get('source')
                if src not in objs:
                    raise RuntimeError('pattern source not found: ' + str(src))
                se = objs[src]
                mode = feat.get('mode', 'linear')
                pat = feat.get('name_pattern', src + '_%02d')
                copies = []
                if mode == 'linear':
                    cnt = int(env.num(feat.get('count', 2)))
                    axis = L._unit(L._v(env.vec(feat.get('axis', [1, 0, 0]))))
                    step = float(env.num(feat['step']))
                    for i in range(1, cnt):
                        d = step * i
                        copies.append((pat % (i + 1), rg.Transform.Translation(axis.X * d, axis.Y * d, axis.Z * d)))
                elif mode == 'circular':
                    cnt = int(env.num(feat.get('count', 2)))
                    axis = L._unit(L._v(env.vec(feat.get('axis', [0, 0, 1]))))
                    cen = L._pt(env.vec(feat.get('center', [0, 0, 0])))
                    ang = float(env.num(feat.get('angle_deg', 360.0)))
                    stepdeg = ang / cnt if abs(ang - 360.0) < 1e-9 else ang / max(1, cnt - 1)
                    for i in range(1, cnt):
                        xf = rg.Transform.Rotation(math.radians(stepdeg * i), axis, cen)
                        copies.append((pat % (i + 1), xf))
                elif mode == 'mirror':
                    pn = L._unit(L._v(env.vec(feat.get('plane_normal', [1, 0, 0]))))
                    po = L._pt(env.vec(feat.get('plane_origin', [0, 0, 0])))
                    pl = rg.Plane(po, pn)
                    cn = feat.get('copy_name') or (src + '_mirror')
                    copies.append((cn, rg.Transform.Mirror(pl)))
                else:
                    raise RuntimeError('unknown pattern mode: ' + str(mode))
                for cn, xf in copies:
                    if cn in objs:
                        raise RuntimeError('pattern name collision: ' + cn)
                    g = L.ensure_outward(L.transform_copy(se['geom'], xf), lines)
                    entry = dict(se)
                    entry.pop('meta', None)
                    entry['geom'] = g
                    objs[cn] = entry
                    log_geom('pattern copy ' + cn, g)
            elif typ == 'knurl_ring':
                lname, mkey = attrs_of(feat)
                m = L.knurl_ring_mesh(env.vec(feat['origin']), env.vec(feat['axis']),
                                      float(env.num(feat['t0'])), float(env.num(feat['t1'])),
                                      float(env.num(feat['r_out'])), float(env.num(feat['r_root'])),
                                      float(env.num(feat['r_inner'])), int(env.num(feat['flutes'])),
                                      float(feat.get('land_frac', 0.42)), float(feat.get('ramp_frac', 0.17)),
                                      float(feat.get('end_chamfer', 0.07)))
                L.fix_mesh(m, lines, name)
                log_geom('knurl', m)
                put(name, m, lname, mkey, kind='mesh')
            elif typ == 'dial_mark':
                lname, mkey = attrs_of(feat)
                brep = L.dial_mark_box(env.vec(feat['origin']), env.vec(feat['axis']),
                                       env.num(feat['r0']), env.num(feat['r1']),
                                       float(feat.get('angle_deg', 0.0)), env.num(feat['width']),
                                       env.num(feat['t0']), env.num(feat['t1']))
                brep = L.normalize_brep(brep, tol, lines)
                log_geom('dial_mark', brep)
                put(name, brep, lname, mkey)
            elif typ == 'hollow':
                target = feat.get('target')
                if target not in objs or objs[target]['kind'] != 'brep':
                    raise RuntimeError('hollow target is not a brep object: %r' % (target,))
                t = float(env.num(feat['thickness']))
                open_spec = feat.get('open', 'top')
                mode = feat.get('mode')
                is_none = str(open_spec).lower() == 'none'
                if mode is None:
                    mode = 'cavity' if is_none else 'shell'
                ge = objs[target]['geom']
                if mode == 'shell':
                    if is_none:
                        raise RuntimeError('hollow shell mode needs an open face (open: top|bottom|[indices]); use mode:"cavity" or open:"none" for a sealed cavity')
                    idx = L.select_open_faces(ge, open_spec, tol)
                    res = L.shell_brep(ge, idx, t, tol, lines)
                    lines.append('  hollow %s: shell mode, open faces %s, t=%.3f' % (target, idx, t))
                    objs[target].pop('meta', None)
                elif mode == 'cavity':
                    meta = objs[target].get('meta')
                    if not meta:
                        raise RuntimeError('hollow cavity needs target built by primitive(box/cylinder/sphere/ellipsoid/torus) or extrude(rounded_rect/circle/ellipse) and not booleans/fillet applied since')
                    cav = L.build_inner_cavity(meta, env, t, tol, lines)
                    if cav is None or not cav.IsSolid:
                        raise RuntimeError('hollow cavity build failed for ' + target)
                    res = L.sealed_cavity_brep(ge, cav, tol, lines)
                    lines.append('  hollow %s: cavity mode (sealed multi-shell), t=%.3f' % (target, t))
                else:
                    raise RuntimeError('unknown hollow mode: ' + str(mode))
                objs[target]['geom'] = res
                log_geom('hollow ' + target, res)
            elif typ in ('screw_post', 'rib'):
                anc = feat.get('anchor')
                if anc is not None:
                    if feat.get('origin') is not None:
                        raise RuntimeError('%s: give either origin or anchor, not both' % name)
                    p = anchor_point(anc)
                else:
                    p = env.vec(feat.get('origin', [0.0, 0.0, 0.0]))
                if typ == 'screw_post':
                    g = L.screw_post_brep(p, env.vec(feat.get('axis', [0.0, 0.0, 1.0])),
                                          float(env.num(feat['height'])), float(env.num(feat['r_outer'])),
                                          r_pilot=float(env.num(feat.get('r_pilot', 0.0))),
                                          pilot_depth=float(env.num(feat.get('pilot_depth', 0.0))),
                                          r_base=float(env.num(feat.get('r_base', 0.0))),
                                          base_height=float(env.num(feat.get('base_height', 0.0))),
                                          tol=tol, log=lines)
                else:
                    g = L.rib_brep(p, env.vec(feat.get('length_dir', [1.0, 0.0, 0.0])),
                                   env.vec(feat.get('height_dir', [0.0, 0.0, 1.0])),
                                   float(env.num(feat['length'])), float(env.num(feat['height'])),
                                   float(env.num(feat.get('height_end', 0.0))),
                                   float(env.num(feat.get('thickness', 1.5))), tol=tol, log=lines)
                g = L.normalize_brep(g, tol, lines)
                if g is None or not g.IsSolid:
                    raise RuntimeError('%s produced a non-solid result: %s' % (typ, name))
                log_geom(typ + ' ' + name, g)
                union_to = feat.get('union_to')
                if union_to is not None:
                    if union_to not in objs or objs[union_to]['kind'] != 'brep':
                        raise RuntimeError('%s union_to target is not a brep object: %r' % (typ, union_to))
                    if union_to == name:
                        raise RuntimeError('%s cannot union into itself: %s' % (typ, name))
                    res = L.boolean_union(objs[union_to]['geom'], [g], tol, lines)
                    if res is None:
                        raise RuntimeError('%s union_to %s failed (make sure the base overlaps the target by >= 0.3 mm)' % (typ, union_to))
                    objs[union_to]['geom'] = res
                    objs[union_to].pop('meta', None)
                    log_geom('%s union into %s' % (typ, union_to), res)
                if feat.get('name') is not None:
                    lname, mkey = attrs_of(feat)
                    put(name, g, lname, mkey)
                elif union_to is None:
                    raise RuntimeError('%s needs a name (standalone object) or union_to (merge into a target)' % typ)
            elif typ in ('note', 'comment'):
                lines.append('  (note) ' + str(feat.get('text', '')))
            else:
                raise RuntimeError('unknown feature type: %s' % typ)

        # add to document
        for name, e in objs.items():
            oid = L.add_geom(doc, name, e['geom'], e['layer'], e['mat'], e['color'])
            e['id'] = str(oid)

        # summary + checks
        items = [summarize(doc, n, e) for n, e in objs.items()]
        bbmin = [min(it['bbox_min'][k] for it in items) for k in range(3)]
        bbmax = [max(it['bbox_max'][k] for it in items) for k in range(3)]
        report['objects'] = items
        report['bbox_min'] = [round(x, 3) for x in bbmin]
        report['bbox_max'] = [round(x, 3) for x in bbmax]
        lines.append('objects: %d | overall bbox %s .. %s' % (len(items), report['bbox_min'], report['bbox_max']))
        for it in items:
            lines.append('  %-18s %-5s closed=%-5s faces=%-6d vol=%-12.3f bbox=%s..%s' % (
                it['name'], it['kind'], it['closed'], it['faces'], it['volume_mm3'], it['bbox_min'], it['bbox_max']))

        problems = []
        exp = cfg.get('expected', {})
        if exp.get('objects'):
            for n in exp['objects']:
                if n not in objs:
                    problems.append('missing expected object: ' + n)
            for n in objs:
                if n not in exp['objects']:
                    problems.append('unexpected object: ' + n)
        for it in items:
            if not it['closed']:
                problems.append('object is not closed/solid: ' + it['name'])
            if it['volume_mm3'] <= 0:
                problems.append('object has non-positive volume: ' + it['name'])
        bt = float(exp.get('bbox_tol', 0.5))
        if exp.get('bbox_min'):
            for k in range(3):
                if abs(bbmin[k] - float(exp['bbox_min'][k])) > bt:
                    problems.append('bbox_min[%d]=%.3f expected %.3f (+-%.2f)' % (k, bbmin[k], float(exp['bbox_min'][k]), bt))
        if exp.get('bbox_max'):
            for k in range(3):
                if abs(bbmax[k] - float(exp['bbox_max'][k])) > bt:
                    problems.append('bbox_max[%d]=%.3f expected %.3f (+-%.2f)' % (k, bbmax[k], float(exp['bbox_max'][k]), bt))

        # layout / clearance / interference assertions
        chk_res = []
        for ci, ck in enumerate(cfg.get('checks') or []):
            cname = ck.get('name') or ('check_%02d' % ci)
            ctype = ck.get('type')
            rec = OrderedDict(name=cname, type=ctype, ok=False)
            try:
                if ctype == 'bbox_inside':
                    bi = geom_bbox(objs[ck['inner']])
                    bo = geom_bbox(objs[ck['outer']])
                    mc = float(env.num(ck.get('min_clearance', 0.0)))
                    clr = [bi[0][k] - bo[0][k] for k in range(3)] + [bo[1][k] - bi[1][k] for k in range(3)]
                    worst = min(clr)
                    rec['value'] = round(worst, 4)
                    rec['expected'] = '>= %.4f' % mc
                    rec['clearance_mm'] = [round(x, 3) for x in clr]
                    rec['ok'] = bool(worst >= mc - 1e-6)
                elif ctype == 'gap':
                    ba = geom_bbox(objs[ck['a']])
                    bbx = geom_bbox(objs[ck['b']])
                    ax = {'x': 0, 'y': 1, 'z': 2}[str(ck.get('axis', 'z')).lower()]
                    gval = max(bbx[0][ax] - ba[1][ax], ba[0][ax] - bbx[1][ax])
                    mn = float(env.num(ck.get('min', 0.0)))
                    rec['value'] = round(gval, 4)
                    rec['expected'] = '>= %.4f' % mn
                    rec['ok'] = bool(gval >= mn - 1e-6)
                elif ctype == 'no_overlap':
                    ea = objs[ck['a']]
                    eb = objs[ck['b']]
                    if ea['kind'] != 'brep' or eb['kind'] != 'brep':
                        raise RuntimeError('no_overlap supports brep objects only (mesh not supported)')
                    tol_v = float(env.num(ck.get('tol_mm3', 0.01)))
                    ires = rg.Brep.CreateBooleanIntersection([ea['geom']], [eb['geom']], float(tol))
                    vol = 0.0
                    if ires:
                        for b in ires:
                            vol += abs(L.brep_volume(b))
                    rec['value'] = round(vol, 4)
                    rec['expected'] = '<= %.4f' % tol_v
                    rec['ok'] = bool(vol <= tol_v + 1e-6)
                else:
                    raise RuntimeError('unknown check type: %r' % (ctype,))
            except Exception as ex:
                rec['ok'] = False
                rec['error'] = '%s: %s' % (type(ex).__name__, ex)
            chk_res.append(rec)
            lines.append('check %s [%s] ok=%s value=%s expected=%s%s' % (
                cname, ctype, rec['ok'], rec.get('value'), rec.get('expected'),
                (' error=' + rec['error']) if rec.get('error') else ''))
            if not rec['ok']:
                problems.append('check failed: %s (%s value=%s expected=%s%s)' % (
                    cname, ctype, rec.get('value'), rec.get('expected'),
                    (' error=' + rec['error']) if rec.get('error') else ''))
        if chk_res:
            report['checks'] = chk_res
        report['problems'] = problems
        for p in problems:
            lines.append('PROBLEM: ' + p)

        # save 3dm + glb
        out3dm = os.path.join(work, cfg.get('out_3dm', 'model_out.3dm'))
        wrote = L.write_3dm(doc, out3dm)
        report['out_3dm'] = out3dm
        report['out_3dm_bytes'] = os.path.getsize(out3dm) if os.path.exists(out3dm) else 0
        lines.append('Write3dmFile -> %s ok=%s bytes=%d' % (out3dm, wrote, report['out_3dm_bytes']))
        if not wrote:
            problems.append('Write3dmFile failed')
        glb_info = {'ok': False}
        if cfg.get('export_glb', True):
            glb = os.path.join(work, cfg.get('glb_name', 'model.glb'))
            t0 = time.time()
            gok = L.export_glb(glb, doc)
            glb_info = {'ok': bool(gok), 'path': glb, 'bytes': os.path.getsize(glb) if os.path.exists(glb) else 0, 'seconds': round(time.time() - t0, 1)}
            lines.append('GLB export -> ok=%s bytes=%d (%.1fs)' % (glb_info['ok'], glb_info['bytes'], glb_info['seconds']))
            if not gok:
                problems.append('GLB export failed')
        report['glb'] = glb_info
        ok = len(problems) == 0
    except Exception:
        lines.append(traceback.format_exc())
        report['error'] = traceback.format_exc().splitlines()[-1]
    report['ok'] = bool(ok)
    try:
        L.save_json(os.path.join(work, 'model_report.json'), report)
    except Exception:
        lines.append(traceback.format_exc())
    L.finish(work, 'nm_model', ok, lines)


if __name__ == '__main__':
    try:
        main()
    except Exception:
        try:
            wd = L.load_json(L.cfg_path()).get('work_dir', os.getcwd())
        except Exception:
            wd = os.getcwd()
        L.finish(wd, 'nm_model', False, [traceback.format_exc()])
