"""Inspect selected contexts directly from IFC meshes and render plan projections.

These projections and proximity measurements corroborate candidate adjacency;
they do not establish passability, evacuation designation or legal compliance.
"""
import json
from pathlib import Path
import argparse
import numpy as np
import ifcopenshell
import ifcopenshell.geom
from shapely.geometry import Polygon
from shapely.ops import unary_union
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.patches import Polygon as Patch

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'runs/scenario_audit_2026-11-04'
CASES = {
    '0024': ['1Ep5E0HArDx8Sd1ci7tGAl'],
    '0272': ['0x_9P8QsTEqebYDNb1N8YK'],
    '0308': ['0KreywXRn7jwCRCVEpWOgh'],
    '0204': ['1egxpSG5fC3Pxxx1UmqbHr', '0nGWV7aUj0IR6cvT_6f$gu'],
}


def footprint(e, settings):
    sh = ifcopenshell.geom.create_shape(settings, e)
    v = np.array(sh.geometry.verts).reshape(-1, 3)
    faces = np.array(sh.geometry.faces).reshape(-1, 3)
    polys = []
    for face in faces:
        p = Polygon(v[face, :2])
        if p.area > 1e-9:
            polys.append(p)
    poly = unary_union(polys)
    return poly, v.min(axis=0).tolist() + v.max(axis=0).tolist()


def draw(ax, poly, **kwargs):
    geoms = [poly] if poly.geom_type == 'Polygon' else getattr(poly, 'geoms', [])
    for p in geoms:
        if p.geom_type == 'Polygon':
            ax.add_patch(Patch(np.asarray(p.exterior.coords), **kwargs))
            for hole in p.interiors:
                ax.add_patch(Patch(np.asarray(hole.coords), facecolor='white', edgecolor='#aaaaaa', lw=.5))


def main(mid):
    f = ifcopenshell.open(str(ROOT / 'data/model_ifc4_0001-0370' / f'{mid}.ifc'))
    inv = json.loads((OUT / 'raw_inventory' / f'{mid}.json').read_text())
    G = json.loads((ROOT / 'runs/graphs' / f'ifc4_{mid}.json').read_text())
    names = {n['guid']: (n['long_name'] or n['name'] or '') for n in inv['spaces']}
    settings = ifcopenshell.geom.settings()
    settings.set('use-world-coords', True)
    shapes, errors = {}, []
    for s in f.by_type('IfcSpace'):
        try:
            shapes[s.GlobalId] = footprint(s, settings)
        except Exception as exc:
            errors.append({'guid': s.GlobalId, 'error': str(exc)[:200]})
    results = []
    for did in CASES[mid]:
        door = f.by_guid(did)
        dp, db = footprint(door, settings)
        cached = [e['o'] for e in G['edges'] if e['s'] == did and e['p'] == 'opensTo']
        native = sorted(set(b['space'] for b in inv['boundaries'] if b['element'] == did))
        nearby = []
        for sid, (p, bb) in shapes.items():
            if bb[2] <= (db[2]+db[5])/2 <= bb[5]:
                distance = dp.distance(p)
                if distance < 1.0 or sid in cached or sid in native:
                    nearby.append(dict(guid=sid, name=names[sid], distance_m=round(distance, 4),
                                       overlap_m2=round(dp.intersection(p).area, 4), bbox=bb))
        results.append(dict(door_guid=did, name=door.Name, door_bbox=db,
                            native_boundary_spaces=native, cached_bbox_neighbors=cached,
                            mesh_projection_neighbors=nearby))
        fig, ax = plt.subplots(figsize=(11, 8))
        color = ['#9edbcb', '#b2c7f7', '#f8d99b', '#e4c0e6']
        selected = {n['guid'] for n in nearby if n['distance_m'] < .45}
        floor = min((shapes[s][1][2] for s in selected), default=db[2])
        for sid, (p, bb) in shapes.items():
            if abs(bb[2] - floor) > .6:
                continue
            if sid in selected:
                draw(ax, p, facecolor=color[len([x for x in sorted(selected) if x < sid]) % 4], edgecolor='#333333', lw=1)
                c=p.representative_point()
                ax.text(c.x, c.y, names[sid], ha='center', va='center', fontsize=8, wrap=True)
            else:
                draw(ax, p, facecolor='#f1f3f5', edgecolor='#b3bbc5', lw=.5)
        draw(ax, dp, facecolor='#e24143', edgecolor='#b41518', lw=1.3)
        c=dp.centroid
        ax.annotate('Target door', xy=(c.x,c.y), xytext=(15,30),textcoords='offset points',
                    arrowprops={'arrowstyle':'->','color':'#b41518'},color='#b41518',fontsize=10)
        bounds=unary_union([shapes[s][0] for s in selected]+[dp]).bounds
        margin=max(2, (bounds[2]-bounds[0])*.15)
        ax.set_xlim(bounds[0]-margin,bounds[2]+margin); ax.set_ylim(bounds[1]-margin,bounds[3]+margin)
        ax.set_aspect('equal');ax.set_xlabel('IFC world X (m)');ax.set_ylabel('IFC world Y (m)')
        ax.set_title(f'Model {mid}: door and adjacent space candidates\n{did}', fontsize=12)
        fig.text(.5,.02,'Direct IFC mesh XY projection. Proximity alone does not prove a traversable or legally designated escape route.',ha='center',fontsize=8)
        fig.tight_layout(rect=(0,.035,1,1))
        outfile=OUT/f'context_{mid}_{len(results):02d}.png';fig.savefig(outfile,dpi=160);plt.close(fig)
        results[-1]['plan_image']=str(outfile.relative_to(ROOT))
    (OUT / f'geometry_{mid}.json').write_text(json.dumps(dict(model=mid,space_meshes=len(shapes),errors=errors,cases=results),ensure_ascii=False,indent=2))
    print(mid, 'spaces',len(shapes),'errors',len(errors),'cases',len(results),flush=True)


if __name__ == '__main__':
    ap=argparse.ArgumentParser();ap.add_argument('models',nargs='*',default=list(CASES));args=ap.parse_args()
    for mid in args.models:main(mid)
