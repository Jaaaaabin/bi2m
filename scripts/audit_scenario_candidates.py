"""Read-only IFC inventory for selecting context-dependent door/stair research tasks.

Writes separate audit artifacts; never modifies IFCs or previous extracted graphs.
Run with the repository's IfcOpenShell environment. No LLM/API calls.
"""
from __future__ import annotations

import argparse
from collections import Counter
from concurrent.futures import ProcessPoolExecutor, as_completed
import json
from pathlib import Path
import re
import time

import ifcopenshell
import ifcopenshell.util.element as ue
import ifcopenshell.util.unit as uu

ROOT = Path(__file__).resolve().parents[1]
FIELDS = {
    'FireExit', 'IsExternal', 'SelfClosing', 'SmokeStop', 'FireRating',
    'HandicapAccessible', 'OccupancyType', 'OccupancyNumber', 'OccupancyNumberPeak',
    'OccupancyNumberPermanent', 'PubliclyAccessible', 'Compartmentation',
    'NumberOfRiser', 'NumberOfRisers', 'NumberOfTreads', 'RiserHeight', 'TreadLength',
    'RequiredHeadroom', 'GrossFloorArea', 'NetFloorArea', 'ClearWidth',
}
HINT = re.compile(r'escape|egress|fire.?exit|notaus|flucht|rettung|notwendig|panic|panik|brandabschnitt|smoke|rauch', re.I)


def plain(x):
    if x is None or isinstance(x, (str, int, float, bool)):
        return x
    if isinstance(x, (list, tuple)):
        return [plain(v) for v in x]
    return str(x)


def selected_props(e):
    out, hints = {}, {}
    for pn, ps in ue.get_psets(e).items():
        for k, v in ps.items():
            if k == 'id':
                continue
            if k in FIELDS:
                out[f'{pn}.{k}'] = plain(v)
            if HINT.search(f'{pn}.{k}') or isinstance(v, str) and HINT.search(v):
                hints[f'{pn}.{k}'] = plain(v)
    return out, hints


def scan_one(src, out_dir):
    start = time.monotonic()
    f = ifcopenshell.open(str(src))
    scale = uu.calculate_unit_scale(f)
    types = ['IfcDoor', 'IfcStair', 'IfcStairFlight', 'IfcSpace', 'IfcBuildingStorey',
             'IfcZone', 'IfcRelSpaceBoundary', 'IfcRamp', 'IfcTransportElement']
    counts = {t: len(f.by_type(t)) for t in types}
    data = dict(model=src.stem, schema=f.schema, source_file=str(src.relative_to(ROOT)),
                size_mb=round(src.stat().st_size / 1e6, 2), scale_to_m=scale,
                counts=counts, doors=[], stairs=[], flights=[], spaces=[], zones=[], boundaries=[])
    for kind, typ in [('doors', 'IfcDoor'), ('stairs', 'IfcStair'), ('flights', 'IfcStairFlight'), ('spaces', 'IfcSpace')]:
        for e in f.by_type(typ):
            t = ue.get_type(e)
            c = ue.get_container(e)
            props, hints = selected_props(e)
            n = dict(guid=e.GlobalId, step=e.id(), name=e.Name, object_type=e.ObjectType,
                     long_name=getattr(e, 'LongName', None), type_name=t.Name if t else None,
                     predefined_type=getattr(e, 'PredefinedType', None),
                     container_guid=c.GlobalId if c else None,
                     container_name=c.Name if c else None,
                     props=props, hint_props=hints)
            if kind == 'doors':
                n['operation_type'] = getattr(e, 'OperationType', None)
                n['type_operation_type'] = getattr(t, 'OperationType', None) if t else None
                n['overall_width_m'] = e.OverallWidth * scale if e.OverallWidth is not None else None
                n['overall_height_m'] = e.OverallHeight * scale if e.OverallHeight is not None else None
                n['hosts'] = [r2.RelatingBuildingElement.GlobalId for r in e.FillsVoids
                              for r2 in r.RelatingOpeningElement.VoidsElements]
            if kind in ('stairs', 'flights'):
                n['parts'] = [p.GlobalId for rel in e.IsDecomposedBy for p in rel.RelatedObjects]
                n['parents'] = [rel.RelatingObject.GlobalId for rel in e.Decomposes]
            if kind == 'flights':
                for key in ['NumberOfRisers', 'NumberOfTreads', 'RiserHeight', 'TreadLength']:
                    n[key] = plain(getattr(e, key, None))
            data[kind].append(n)
    for b in f.by_type('IfcRelSpaceBoundary'):
        s, e = b.RelatingSpace, b.RelatedBuildingElement
        data['boundaries'].append(dict(space=s.GlobalId if s else None,
                                      element=e.GlobalId if e else None,
                                      element_type=e.is_a() if e else None,
                                      internal_external=b.InternalOrExternalBoundary,
                                      physical_virtual=b.PhysicalOrVirtualBoundary))
    for z in f.by_type('IfcZone'):
        data['zones'].append(dict(guid=z.GlobalId, name=z.Name,
                                 members=[o.GlobalId for r in z.IsGroupedBy for o in r.RelatedObjects]))
    data['seconds'] = round(time.monotonic() - start, 2)
    (out_dir / f'{src.stem}.json').write_text(json.dumps(data, ensure_ascii=False), encoding='utf-8')
    return {'model': src.stem, 'counts': counts, 'seconds': data['seconds']}


def summarize(out_dir):
    models = [json.loads(p.read_text()) for p in sorted(out_dir.glob('[0-9][0-9][0-9][0-9].json'))]
    total, models_with = Counter(), Counter()
    properties, presence = {}, {}
    for m in models:
        total.update(m['counts'])
        models_with.update(t for t, n in m['counts'].items() if n)
    for kind in ['doors', 'stairs', 'flights', 'spaces']:
        vals, mod = {}, {}
        for m in models:
            seen = set()
            for n in m[kind]:
                for k, v in n['props'].items():
                    vals.setdefault(k, Counter())[json.dumps(v, ensure_ascii=False)] += 1
                    seen.add(k)
            for k in seen:
                mod[k] = mod.get(k, 0) + 1
        properties[kind] = {k: dict(v.most_common()) for k, v in vals.items()}
        presence[kind] = mod
    return dict(n_models=len(models), total=dict(total), models_with=dict(models_with),
                property_values=properties, property_model_counts=presence)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--workers', type=int, default=3)
    ap.add_argument('--models', nargs='*')
    ap.add_argument('--out', default='runs/scenario_audit_2026-11-04')
    args = ap.parse_args()
    out = ROOT / args.out
    md = out / 'raw_inventory'
    md.mkdir(parents=True, exist_ok=True)
    files = sorted((ROOT / 'data/model_ifc4_0001-0370').glob('*.ifc'))
    if args.models:
        files = [p for p in files if p.stem in args.models]
    errors = []
    jobs = [p for p in files if not (md / f'{p.stem}.json').exists()]
    with ProcessPoolExecutor(max_workers=args.workers) as ex:
        pending = {ex.submit(scan_one, p, md): p for p in jobs}
        for i, future in enumerate(as_completed(pending), 1):
            try:
                result = future.result()
                if i % 20 == 0 or i == len(jobs):
                    print(f'{i}/{len(jobs)} scanned; latest {result["model"]}, {result["seconds"]}s', flush=True)
            except Exception as exc:
                errors.append(dict(model=pending[future].stem, error=repr(exc)))
                print(errors[-1], flush=True)
    (out / 'summary.json').write_text(json.dumps(summarize(md), indent=2, ensure_ascii=False))
    (out / 'errors.json').write_text(json.dumps(errors, indent=2, ensure_ascii=False))
    print('Audit inventory complete', flush=True)


if __name__ == '__main__':
    main()
