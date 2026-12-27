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
  features : [
     {"type": "revolve", "name": "...", "layer": "<layer name>", "material": "M-xx",
      "frame": {"origin": [x,y,z], "z": [x,y,z]}            # optional, default world Z
      "profile": {"start": [r,z], "segments": [ ... ]}},
     {"type": "boolean_cut", "target": "<object name>", "cutters": [
         {"shape": "cylinder", "origin": [x,y,z], "axis": [x,y,z], "radius": r, "height": h}]},
     {"type": "knurl_ring", "name": "...", "layer": "...", "material": "...",
      "origin": [x,y,z], "axis": [x,y,z], "t0": .., "t1": .., "r_out": .., "r_root": .., "r_inner": ..,
      "flutes": 52, "land_frac": 0.42, "ramp_frac": 0.17, "end_chamfer": 0.07},
     {"type": "dial_mark", "name": "...", "layer": "...", "material": "...",
      "origin": [x,y,z], "axis": [x,y,z], "r0": .., "r1": .., "angle_deg": 0, "width": .., "t0": .., "t1": ..}
  ]
  expected : {"objects": [...], "bbox_min": [..], "bbox_max": [..], "bbox_tol": 0.5}
"""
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
                bmin, bmax = L.brep_bbox(brep)
                lines.append('  brep solid=%s faces=%d vol=%.2f bbox=%s..%s' % (
                    brep.IsSolid, brep.Faces.Count, L.brep_volume(brep),
                    [round(x, 2) for x in bmin], [round(x, 2) for x in bmax]))
                entry = {'kind': 'brep', 'geom': brep, 'layer': layer_idx[lname], 'layer_name': lname,
                         'mat_key': mkey, 'mat_name': mats[mkey]['name'], 'mat': mats[mkey]['rm'],
                         'color': L.hex_to_color(mats[mkey]['hex'])}
                objs[name] = entry
            elif typ == 'boolean_cut':
                tgt = feat.get('target') or name
                if tgt not in objs or objs[tgt]['kind'] != 'brep':
                    raise RuntimeError('boolean_cut target not found: ' + tgt)
                cutters = []
                for c in feat.get('cutters', []):
                    shape = c.get('shape', 'cylinder')
                    if shape == 'cylinder':
                        cutters.append(L.make_cylinder(env.vec(c['origin']), env.vec(c['axis']),
                                                       env.num(c['radius']), env.num(c['height'])))
                    else:
                        raise RuntimeError('unsupported cutter shape: ' + shape)
                res = L.boolean_difference(objs[tgt]['geom'], cutters, tol, lines)
                if res is None:
                    raise RuntimeError('boolean_cut failed for %s (%d cutters)' % (tgt, len(cutters)))
                objs[tgt]['geom'] = res
                bmin, bmax = L.brep_bbox(res)
                lines.append('  cut %s with %d cutter(s): solid=%s faces=%d vol=%.2f bbox=%s..%s' % (
                    tgt, len(cutters), res.IsSolid, res.Faces.Count, L.brep_volume(res),
                    [round(x, 2) for x in bmin], [round(x, 2) for x in bmax]))
            elif typ == 'knurl_ring':
                lname, mkey = attrs_of(feat)
                m = L.knurl_ring_mesh(env.vec(feat['origin']), env.vec(feat['axis']),
                                      float(env.num(feat['t0'])), float(env.num(feat['t1'])),
                                      float(env.num(feat['r_out'])), float(env.num(feat['r_root'])),
                                      float(env.num(feat['r_inner'])), int(env.num(feat['flutes'])),
                                      float(feat.get('land_frac', 0.42)), float(feat.get('ramp_frac', 0.17)),
                                      float(feat.get('end_chamfer', 0.07)))
                L.fix_mesh(m, lines, name)
                lines.append('  mesh verts=%d faces=%d closed=%s vol=%.3f' % (m.Vertices.Count, m.Faces.Count, m.IsClosed, L.mesh_signed_volume(m)))
                objs[name] = {'kind': 'mesh', 'geom': m, 'layer': layer_idx[lname], 'layer_name': lname,
                              'mat_key': mkey, 'mat_name': mats[mkey]['name'], 'mat': mats[mkey]['rm'],
                              'color': L.hex_to_color(mats[mkey]['hex'])}
            elif typ == 'dial_mark':
                lname, mkey = attrs_of(feat)
                brep = L.dial_mark_box(env.vec(feat['origin']), env.vec(feat['axis']),
                                       env.num(feat['r0']), env.num(feat['r1']),
                                       float(feat.get('angle_deg', 0.0)), env.num(feat['width']),
                                       env.num(feat['t0']), env.num(feat['t1']))
                brep = L.normalize_brep(brep, tol, lines)
                bmin, bmax = L.brep_bbox(brep)
                lines.append('  brep solid=%s vol=%.3f bbox=%s..%s' % (
                    brep.IsSolid, L.brep_volume(brep), [round(x, 2) for x in bmin], [round(x, 2) for x in bmax]))
                objs[name] = {'kind': 'brep', 'geom': brep, 'layer': layer_idx[lname], 'layer_name': lname,
                              'mat_key': mkey, 'mat_name': mats[mkey]['name'], 'mat': mats[mkey]['rm'],
                              'color': L.hex_to_color(mats[mkey]['hex'])}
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
