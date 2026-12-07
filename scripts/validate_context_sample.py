"""Geometric spot-check across candidate models; this is not passability proof."""
import json
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path
import ifcopenshell
import ifcopenshell.geom
from scripts.inspect_scenario_geometry import footprint

ROOT=Path(__file__).resolve().parents[1]
BASE=ROOT/'runs/scenario_audit_2026-11-04'
OUT=BASE/'feasibility'
CORRIDOR_MODELS={'0012','0057','0063','0108','0132','0243','0334','0346'}


def validate(mid,cases):
    f=ifcopenshell.open(str(ROOT/'data/model_ifc4_0001-0370'/f'{mid}.ifc'))
    settings=ifcopenshell.geom.settings();settings.set('use-world-coords',True)
    shapes={}
    def shape(gid):
        if gid not in shapes:shapes[gid]=footprint(f.by_guid(gid),settings)
        return shapes[gid]
    results=[]
    for c in cases:
        result={'model':mid,'scenario':c['scenario'],'door':c['door_guid'],'spaces':[]}
        try:
            dp,db=shape(c['door_guid']);middle=(db[2]+db[5])/2
            for s in c['spaces']:
                sp,sb=shape(s['guid'])
                result['spaces'].append({'guid':s['guid'],'name':s['long_name'] or s['name'],
                    'roles':s['roles'],'distance_m':round(dp.distance(sp),5),
                    'overlap_m2':round(dp.intersection(sp).area,5),
                    'door_middle_in_space_height':sb[2]-.05<=middle<=sb[5]+.05})
            role='corridor' if c['scenario']=='stair_to_corridor' else 'storage_workshop_cellar'
            near=[s for s in result['spaces'] if s['distance_m']<=.10 and s['door_middle_in_space_height']]
            result['two_context_spaces_within_10cm']=any(
                a['guid']!=b['guid'] and 'stair_space' in a['roles'] and role in b['roles'] for a in near for b in near)
        except Exception as exc:result['error']=repr(exc)
        results.append(result)
    return results


if __name__=='__main__':
    data=json.loads((BASE/'door_context_candidates.json').read_text())
    selected={}
    for c in data:
        if c['method']!='cached_bbox_candidate':continue
        if c['scenario']=='stair_to_corridor' and c['model'] not in CORRIDOR_MODELS:continue
        selected.setdefault(c['model'],[]).append(c)
    for mid,cases in selected.items():
        # Prefer exactly two context candidates; deterministic GUID breaks ties.
        selected[mid]=sorted(cases,key=lambda c:(len(c['spaces']),c['door_guid']))[:2]
    results=[]
    with ProcessPoolExecutor(max_workers=2) as pool:
        futures={pool.submit(validate,mid,cases):mid for mid,cases in selected.items()}
        for future in as_completed(futures):
            mid=futures[future]
            try:results.extend(future.result())
            except Exception as exc:results.append({'model':mid,'error':repr(exc)})
            print('Mesh checked',mid,flush=True)
    (OUT/'geometry_spotcheck.json').write_text(json.dumps(results,ensure_ascii=False,indent=2))
    print('Cases',len(results),'supported',sum(r.get('two_context_spaces_within_10cm',False) for r in results),'errors',sum('error' in r for r in results),flush=True)
