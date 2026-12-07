"""Room relations shared by the issue categories (2026-11-19, the papers
round): which walls bound a room, which doors and windows reach it (and
which every wall hosts), and which rooms share a door.

`space_walls` reads IfcRelSpaceBoundary when the model has wall boundaries
(Coordination View exports; 12 of 370 corpus models). Otherwise it uses a
geometric rule, measured on the papers' models (notes/pp/ifcopenshell_check.md
§b): plan footprints are the union of each shape's projected triangles; a
(room, wall) pair is kept when their heights overlap by at least 0.5 m and the
length of the room outline lying within `tol` of the wall footprint exceeds
the wall's thickness + 2·tol + 0.10 m. On a0.ifc that rule returns exactly the
421 pairs of its IfcRelSpaceBoundary (0 false, 0 missed) for tol 5 mm-20 cm;
the thickness term is what drops walls touching a room corner end-on (contact
0.34-0.43 m for a 0.30 m wall). On p2.ifc, whose walls are 0.10 m thick, keep
tol at 2 cm or less, or the room behind a wall leaks in.
"""

from collections import defaultdict

from shapely.strtree import STRtree

from extraction.geometry_iteration import iterate_shapes
from modality.grid_words import world_settings
from shapely.geometry import Polygon
from shapely.ops import unary_union

from .access_graph import AccessGraph

MIN_HEIGHT_OVERLAP_M = 0.5
CONTACT_MARGIN_M = 0.10
MIN_TRIANGLE_AREA = 1e-9


def _footprints(model, elements):
    """{guid: (plan polygon, z_min, z_max)} from each element's triangles, metres.

    World coordinates through grid_words.world_settings(): the shared
    configure_settings("triangle") sets USE_WORLD_COORDS as an attribute,
    which ifcopenshell 0.8.5 ignores - a wall's footprint then came out in its
    own local frame (0..11 m) while rooms, placed at the origin, looked right."""
    settings = world_settings()
    result = {}
    for shape in iterate_shapes(settings, model, elements, "triangle"):
        verts, faces = shape.geometry.verts, shape.geometry.faces
        if len(verts) < 9:
            continue
        triangles = []
        for i in range(0, len(faces), 3):
            corners = [(verts[3 * v], verts[3 * v + 1]) for v in faces[i:i + 3]]
            triangle = Polygon(corners)
            if triangle.is_valid and triangle.area > MIN_TRIANGLE_AREA:
                triangles.append(triangle)
        if triangles:
            zs = verts[2::3]
            result[shape.guid] = (unary_union(triangles).buffer(0), min(zs), max(zs))
    return result


def _thickness(polygon):
    rect = polygon.minimum_rotated_rectangle
    if rect.geom_type != "Polygon":
        return 0.0
    c = list(rect.exterior.coords)[:3]
    sides = [((c[1][0] - c[0][0]) ** 2 + (c[1][1] - c[0][1]) ** 2) ** 0.5,
             ((c[2][0] - c[1][0]) ** 2 + (c[2][1] - c[1][1]) ** 2) ** 0.5]
    return min(sides)


def _walls_from_boundaries(model):
    walls = defaultdict(set)
    for rel in model.by_type("IfcRelSpaceBoundary"):
        space, element = rel.RelatingSpace, rel.RelatedBuildingElement
        if space is not None and element is not None and space.is_a("IfcSpace") and element.is_a("IfcWall"):
            walls[space.GlobalId].add(element.GlobalId)
    return walls


def _walls_from_geometry(model, tol):
    spaces = {s.GlobalId: s for s in model.by_type("IfcSpace")}
    walls = {w.GlobalId: w for w in model.by_type("IfcWall")}
    space_fp = _footprints(model, [spaces[g] for g in sorted(spaces)])
    wall_fp = _footprints(model, [walls[g] for g in sorted(walls)])
    wall_ids = sorted(wall_fp)
    tree = STRtree([wall_fp[g][0] for g in wall_ids])
    thickness = {g: _thickness(wall_fp[g][0]) for g in wall_ids}
    result = defaultdict(set)
    for space_id in sorted(space_fp):
        polygon, s_lo, s_hi = space_fp[space_id]
        outline = polygon.boundary
        for index in tree.query(polygon.buffer(tol)):
            wall_id = wall_ids[int(index)]
            w_poly, w_lo, w_hi = wall_fp[wall_id]
            if min(s_hi, w_hi) - max(s_lo, w_lo) < MIN_HEIGHT_OVERLAP_M:
                continue
            contact = outline.intersection(w_poly.buffer(tol)).length
            if contact > thickness[wall_id] + 2 * tol + CONTACT_MARGIN_M:
                result[space_id].add(wall_id)
    return result


def space_walls(model, tol=0.02, method="auto"):
    """{space guid: [wall guid, ...]} sorted. `method`: "auto" (boundaries
    when the model has wall boundaries, else geometry), "boundaries" or
    "geometry"."""
    if method not in ("auto", "boundaries", "geometry"):
        raise ValueError(f"method must be auto, boundaries or geometry, got {method!r}")
    walls = _walls_from_boundaries(model) if method != "geometry" else {}
    if method == "geometry" or (method == "auto" and not walls):
        walls = _walls_from_geometry(model, tol)
    return {space: sorted(ids) for space, ids in sorted(walls.items())}


def hosted_elements(model, wall_guids):
    """{wall guid: [(guid, IfcClass), ...]} - the doors, windows and other
    fillings of each wall's openings (IfcRelVoidsElement -> IfcRelFillsElement),
    sorted by GUID."""
    result = {}
    for guid in sorted(set(wall_guids)):
        try:
            wall = model.by_guid(guid)
        except RuntimeError:
            continue
        items = set()
        for voids in getattr(wall, "HasOpenings", None) or []:
            for fills in getattr(voids.RelatedOpeningElement, "HasFillings", None) or []:
                element = fills.RelatedBuildingElement
                items.add((element.GlobalId, element.is_a()))
        result[guid] = sorted(items)
    return result


def _is_filling(element):
    return element.is_a("IfcDoor") or element.is_a("IfcWindow") or bool(getattr(element, "FillsVoids", None))


def _fillings_from_boundaries(model):
    result = defaultdict(set)
    for rel in model.by_type("IfcRelSpaceBoundary"):
        space, element = rel.RelatingSpace, rel.RelatedBuildingElement
        if space is not None and element is not None and space.is_a("IfcSpace") and _is_filling(element):
            result[space.GlobalId].add((element.GlobalId, element.is_a()))
    return result


def _fillings_from_geometry(model, tol):
    walls_of = space_walls(model, tol)
    # (filling guid, class, host wall guid) per room, from its bounding walls.
    candidates = {space: sorted({(guid, cls, wall) for wall, items in hosted_elements(model, walls).items()
                                 for guid, cls in items})
                  for space, walls in walls_of.items()}
    guids = sorted({guid for items in candidates.values() for guid, _, _ in items})
    hosts = sorted({wall for items in candidates.values() for _, _, wall in items})
    filling_fp = _footprints(model, [model.by_guid(g) for g in guids])
    wall_fp = _footprints(model, [model.by_guid(w) for w in hosts])
    space_fp = _footprints(model, [model.by_guid(s) for s in sorted(candidates)])
    result = defaultdict(set)
    for space, items in candidates.items():
        if space not in space_fp:
            continue
        polygon, s_lo, s_hi = space_fp[space]
        for guid, cls, wall in items:
            if guid not in filling_fp or wall not in wall_fp:
                continue
            f_poly, f_lo, f_hi = filling_fp[guid]
            # A filling sits inside its host wall, anywhere across its
            # thickness (a0: a 0.10 m door 0.20 m from the room in a 0.30 m
            # wall), so it reaches the room within that thickness + tol.
            reach = _thickness(wall_fp[wall][0]) + tol
            if min(s_hi, f_hi) > max(s_lo, f_lo) and f_poly.distance(polygon) <= reach:
                result[space].add((guid, cls))
    return result


def space_fillings(model, tol=0.02, method="auto"):
    """{space guid: [(guid, IfcClass), ...]} - the doors and windows that
    reach each room, sorted by GUID. A room's bounding walls also host the
    fillings of other rooms (a corridor wall carries every office door along
    it; on a0.ifc room 013's walls host 7 doors, one of them its own), so the
    walls' fillings are not the room's. From the door and window
    IfcRelSpaceBoundary when the model has them; otherwise the fillings of
    the room's bounding walls whose plan footprint lies within the host
    wall's thickness + `tol` of the room, at an overlapping height. `method`
    as for space_walls."""
    if method not in ("auto", "boundaries", "geometry"):
        raise ValueError(f"method must be auto, boundaries or geometry, got {method!r}")
    found = _fillings_from_boundaries(model) if method != "geometry" else {}
    if method == "geometry" or (method == "auto" and not found):
        found = _fillings_from_geometry(model, tol)
    return {space: sorted(items) for space, items in sorted(found.items())}


def rooms_sharing_doors(fillings):
    """{space guid: [space guid, ...]} - rooms that share a door, from
    space_fillings' output (doors only; a window joins no rooms). Unlike the
    door/room graph (door_adjacent_spaces), which anchors a door on its
    placement and found 3 of p2 CRD2's 5 doors, this follows the doors that
    reach each room."""
    rooms_of = defaultdict(set)
    for space, items in fillings.items():
        for guid, cls in items:
            if cls == "IfcDoor":
                rooms_of[guid].add(space)
    result = defaultdict(set)
    for rooms in rooms_of.values():
        for room in rooms:
            result[room] |= rooms - {room}
    return {space: sorted(nbrs) for space, nbrs in sorted(result.items()) if nbrs}


def door_adjacent_spaces(model, graph=None):
    """{space guid: [space guid, ...]} - rooms joined by at least one door,
    from the shared door/room graph (access_graph.py)."""
    graph = graph if graph is not None else AccessGraph(model)
    result = defaultdict(set)
    for a, b in graph.doors_by_pair:
        if a != b:
            result[a].add(b)
            result[b].add(a)
    return {space: sorted(nbrs) for space, nbrs in sorted(result.items())}
