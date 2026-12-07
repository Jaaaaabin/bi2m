"""Test evidence prerequisites for the proposed Neufert sections in every IFC.

Checks native/cached adjacency coverage, contextual labels and selected metadata.
Counts are candidate support, not verified normative applicability or compliance.
"""
import json
import re
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path

import ifcopenshell
import ifcopenshell.util.element as ue

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT/'runs/scenario_audit_2026-11-04/feasibility'
ROLES = {
    'stair': re.compile(r'stair|trepp', re.I),
    'corridor': re.compile(r'corridor|hallway|\bflur\b|\bgang\b', re.I),
    'ancillary': re.compile(r'storage|store.?room|workshop|cellar|keller|abstell|lager|werkstatt', re.I),
    'office': re.compile(r'office|büro|buero|co.?work', re.I),
}
CONTEXT_KEY = re.compile(r'public|occupancy|compartment|fire.?exit|self.?clos|smoke.?stop|fire.?rating|panic|familiar|use.?unit|usage.?unit|nutzungseinheit|fire.?strategy|evacuation', re.I)
DESIGNATION = re.compile(r'required|necessary|non.?essential|notwendig|fire.?compartment|brandabschnitt|nutzungseinheit|panic|panik', re.I)


def props(e):
    return {f'{pn}.{k}': v for pn, ps in ue.get_psets(e).items() for k, v in ps.items()
            if k != 'id' and CONTEXT_KEY.search(k)}


def scan(path):
    f = ifcopenshell.open(str(path))
    graph = json.loads((ROOT/'runs/graphs'/f'ifc4_{path.stem}.json').read_text())
    spaces = {}
    for e in f.by_type('IfcSpace'):
        name = ' | '.join(str(x) for x in [e.Name, e.LongName, e.ObjectType] if x)
        spaces[e.GlobalId] = {'name': name, 'roles': [k for k, rx in ROLES.items() if rx.search(name)],
                              'props': props(e)}
    doors = {e.GlobalId: e for e in f.by_type('IfcDoor')}
    native, cached = defaultdict(set), defaultdict(set)
    for r in f.by_type('IfcRelSpaceBoundary'):
        if r.RelatedBuildingElement and r.RelatedBuildingElement.GlobalId in doors and r.RelatingSpace:
            native[r.RelatedBuildingElement.GlobalId].add(r.RelatingSpace.GlobalId)
    bad_edges = []
    for e in graph['edges']:
        if e['p'] == 'opensTo' and e['s'] in doors:
            if e['o'] in spaces: cached[e['s']].add(e['o'])
            else: bad_edges.append(e)
    cases = []
    for method, adj in [('native', native), ('cached_bbox', cached)]:
        for did, sids in adj.items():
            sids = sorted(s for s in sids if s in spaces)
            roles = {r for s in sids for r in spaces[s]['roles']}
            if 'stair' not in roles: continue
            for other in ['corridor', 'ancillary', 'office']:
                if other not in roles: continue
                if not any(a != b and 'stair' in spaces[a]['roles'] and other in spaces[b]['roles']
                           for a in sids for b in sids): continue
                door = doors[did]
                typ = ue.get_type(door)
                cases.append({'model': path.stem, 'method': method, 'scenario': f'stair_{other}',
                    'door': did, 'door_type': typ.GlobalId if typ else None,
                    'spaces': [{'guid': sid, **spaces[sid]} for sid in sids], 'door_props': props(door)})
    pc, pexamples = Counter(), defaultdict(list)
    name_evidence, groups = [], []
    for typ in ['IfcBuilding', 'IfcSpace', 'IfcDoor', 'IfcStair', 'IfcWall', 'IfcZone', 'IfcSpatialZone']:
        for e in f.by_type(typ):
            name = ' | '.join(str(x) for x in [e.Name, getattr(e, 'LongName', None), getattr(e, 'Description', None)] if x)
            if DESIGNATION.search(name):
                name_evidence.append({'type': typ, 'guid': e.GlobalId, 'name': name})
            for key, val in props(e).items():
                bucket = f'{typ}:{key}'
                if val is not None and val != '':
                    pc[bucket] += 1
                    if len(pexamples[bucket]) < 5:
                        pexamples[bucket].append({'guid': e.GlobalId, 'value': val})
            if typ in ['IfcZone', 'IfcSpatialZone']:
                groups.append({'type': typ, 'guid': e.GlobalId, 'name': name})
    d = {'model': path.stem, 'cases': cases, 'property_counts': pc, 'property_examples': pexamples,
         'designation_text': name_evidence, 'groups': groups, 'invalid_cached_space_refs': bad_edges,
         'native_door_degrees': Counter(map(len, native.values())),
         'cached_door_degrees': Counter(map(len, cached.values())),
         'document_references': len(f.by_type('IfcDocumentReference'))}
    (OUT/'models'/f'{path.stem}.json').write_text(json.dumps(d, ensure_ascii=False, indent=2, default=str))
    return path.stem


def summarize():
    cases, properties, designations, groups = defaultdict(list), {}, [], []
    bad = 0
    files = sorted((OUT/'models').glob('*.json'))
    for p in files:
        d=json.loads(p.read_text());bad+=len(d['invalid_cached_space_refs'])
        for c in d['cases']:cases[f'{c["method"]}:{c["scenario"]}'].append(c)
        for k,v in d['property_counts'].items():
            q=properties.setdefault(k,{'count':0,'models':[]});q['count']+=v;q['models'].append(d['model'])
        for e in d['designation_text']:designations.append({'model':d['model'],**e})
        for e in d['groups']:groups.append({'model':d['model'],**e})
    summary={'n_models':len(files),'invalid_cached_space_refs':bad,
        'cases':{k:{'count':len(v),'models':sorted({c['model'] for c in v})} for k,v in cases.items()},
        'property_coverage':properties,'designation_text':designations,'groups':groups}
    (OUT/'summary.json').write_text(json.dumps(summary,ensure_ascii=False,indent=2))
    (OUT/'candidate_cases.json').write_text(json.dumps(cases,ensure_ascii=False,indent=2))


if __name__=='__main__':
    (OUT/'models').mkdir(parents=True,exist_ok=True)
    errors=[]
    files=sorted((ROOT/'data/model_ifc4_0001-0370').glob('*.ifc'))
    with ProcessPoolExecutor(max_workers=3) as pool:
        futures={pool.submit(scan,p):p for p in files}
        for i,job in enumerate(as_completed(futures),1):
            try:mid=job.result()
            except Exception as exc:errors.append({'model':futures[job].stem,'error':repr(exc)});mid='ERROR'
            if i%25==0 or i==len(files):print(f'{i}/{len(files)}; {mid}',flush=True)
    (OUT/'errors.json').write_text(json.dumps(errors,indent=2))
    summarize()
    print('Done; errors:',len(errors),flush=True)
