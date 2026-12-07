"""Self-checks for src/recognition/space_relations.py on the papers' models
(notes/pp/, local only; skipped with a note when absent).

    uv run python scripts/verify_space_relations.py

The targets come from notes/pp/ifcopenshell_check.md §b: a0.ifc's
IfcRelSpaceBoundary holds 421 distinct (space, wall) pairs, and the geometric
rule must reproduce exactly those; p2.ifc (no boundaries) gives 441 pairs.

Exit code 0 when every check passes, 1 otherwise.
"""

import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "src"))

import ifcopenshell  # noqa: E402
import ifcopenshell.guid  # noqa: E402

from recognition import space_relations as sr  # noqa: E402

RESULTS = []
A0 = REPO_ROOT / "notes/pp/p3/initial/a0.ifc"
P2 = REPO_ROOT / "notes/pp/p2/p2.ifc"


def check(name, condition, detail=""):
    RESULTS.append((name, bool(condition), detail))


def pairs(mapping):
    return {(space, wall) for space, walls in mapping.items() for wall in walls}


def by_name(model, name):
    return next(s for s in model.by_type("IfcSpace") if s.Name == name)


# ---- synthetic model (fix pass F4): two rooms A | B sharing wall W1 with a
# door D1; a long wall W2 along both with a window Wi in front of B only. ----
def _box(model, ctx, x0, y0, x1, y1, z0, z1):
    x0, y0, x1, y1, z0, z1 = (float(v) for v in (x0, y0, x1, y1, z0, z1))
    profile = model.create_entity(
        "IfcRectangleProfileDef", ProfileType="AREA", XDim=x1 - x0, YDim=y1 - y0,
        Position=model.create_entity("IfcAxis2Placement2D", Location=model.create_entity(
            "IfcCartesianPoint", Coordinates=((x0 + x1) / 2, (y0 + y1) / 2))))
    solid = model.create_entity(
        "IfcExtrudedAreaSolid", SweptArea=profile,
        Position=model.create_entity("IfcAxis2Placement3D", Location=model.create_entity(
            "IfcCartesianPoint", Coordinates=(0.0, 0.0, z0))),
        ExtrudedDirection=model.create_entity("IfcDirection", DirectionRatios=(0.0, 0.0, 1.0)), Depth=z1 - z0)
    shape = model.create_entity("IfcShapeRepresentation", ContextOfItems=ctx, RepresentationIdentifier="Body",
                                RepresentationType="SweptSolid", Items=[solid])
    return model.create_entity("IfcProductDefinitionShape", Representations=[shape])


def synthetic_model(with_boundaries):
    model = ifcopenshell.file(schema="IFC4")
    origin = model.create_entity("IfcAxis2Placement3D", Location=model.create_entity(
        "IfcCartesianPoint", Coordinates=(0.0, 0.0, 0.0)))
    ctx = model.create_entity("IfcGeometricRepresentationContext", ContextType="Model",
                              CoordinateSpaceDimension=3, Precision=1e-5, WorldCoordinateSystem=origin)
    units = model.create_entity("IfcUnitAssignment", Units=[model.create_entity(
        "IfcSIUnit", UnitType="LENGTHUNIT", Name="METRE")])
    model.create_entity("IfcProject", GlobalId=ifcopenshell.guid.new(), Name="P",
                        RepresentationContexts=[ctx], UnitsInContext=units)

    def product(cls, name, box):
        return model.create_entity(cls, GlobalId=ifcopenshell.guid.new(), Name=name,
                                   ObjectPlacement=model.create_entity("IfcLocalPlacement", RelativePlacement=origin),
                                   Representation=_box(model, ctx, *box))
    a = product("IfcSpace", "A", (0, 0, 4, 4, 0, 3))
    b = product("IfcSpace", "B", (4.2, 0, 8.2, 4, 0, 3))
    w1 = product("IfcWall", "W1", (4, 0, 4.2, 4, 0, 3))
    w2 = product("IfcWall", "W2", (0, -0.2, 8.2, 0, 0, 3))
    d1 = product("IfcDoor", "D1", (4, 1, 4.2, 2, 0, 2.1))
    wi = product("IfcWindow", "Wi", (6, -0.2, 7, 0, 1, 2))
    for wall, filling in ((w1, d1), (w2, wi)):
        box = {"D1": (4, 1, 4.2, 2, 0, 2.1), "Wi": (6, -0.2, 7, 0, 1, 2)}[filling.Name]
        opening = product("IfcOpeningElement", f"O-{filling.Name}", box)
        model.create_entity("IfcRelVoidsElement", GlobalId=ifcopenshell.guid.new(),
                            RelatingBuildingElement=wall, RelatedOpeningElement=opening)
        model.create_entity("IfcRelFillsElement", GlobalId=ifcopenshell.guid.new(),
                            RelatingOpeningElement=opening, RelatedBuildingElement=filling)
    if with_boundaries:
        for space, element in ((a, w1), (a, w2), (a, d1), (b, w1), (b, w2), (b, d1), (b, wi)):
            model.create_entity("IfcRelSpaceBoundary", GlobalId=ifcopenshell.guid.new(), RelatingSpace=space,
                                RelatedBuildingElement=element, PhysicalOrVirtualBoundary="PHYSICAL",
                                InternalOrExternalBoundary="INTERNAL")
    return model, {e.Name: e.GlobalId for e in (a, b, w1, w2, d1, wi)}


def synthetic_checks():
    for with_boundaries in (False, True):
        model, g = synthetic_model(with_boundaries)
        how = "boundaries" if with_boundaries else "geometry"
        walls = sr.space_walls(model)
        check(f"synthetic ({how}): both rooms are bounded by W1 and W2",
              walls == {g["A"]: sorted([g["W1"], g["W2"]]), g["B"]: sorted([g["W1"], g["W2"]])}, walls)
        fillings = sr.space_fillings(model)
        names = {v: k for k, v in g.items()}
        got = {names[s]: sorted(names[e] for e, _ in items) for s, items in fillings.items()}
        check(f"synthetic ({how}): A reaches only the door; B the door and the window in front of it",
              got == {"A": ["D1"], "B": ["D1", "Wi"]}, got)
        adjacent = sr.rooms_sharing_doors(fillings)
        check(f"synthetic ({how}): A and B share door D1",
              adjacent == {g["A"]: [g["B"]], g["B"]: [g["A"]]}, adjacent)
        check(f"synthetic ({how}): hosted_elements still lists every filling of a wall",
              [n for n, _ in ((names[e], c) for e, c in sr.hosted_elements(model, [g["W2"]])[g["W2"]])] == ["Wi"])


def main():
    synthetic_checks()
    if not (A0.exists() and P2.exists()):
        print("  [skip] papers' models not present (notes/pp/, local only)")
        report()

    a0 = ifcopenshell.open(str(A0))
    from_boundaries = sr.space_walls(a0, method="boundaries")
    from_geometry = sr.space_walls(a0, method="geometry")
    check("a0: 421 (space, wall) pairs from IfcRelSpaceBoundary", len(pairs(from_boundaries)) == 421,
          len(pairs(from_boundaries)))
    check("a0: the geometric rule reproduces exactly those 421",
          pairs(from_geometry) == pairs(from_boundaries),
          f"{len(pairs(from_geometry))} pairs, {len(pairs(from_geometry) - pairs(from_boundaries))} extra, "
          f"{len(pairs(from_boundaries) - pairs(from_geometry))} missed")
    check("a0: auto uses the boundaries", pairs(sr.space_walls(a0)) == pairs(from_boundaries))
    check("every list is sorted", all(walls == sorted(walls) for walls in from_geometry.values()))

    room013 = next(s for s in a0.by_type("IfcSpace") if s.Name == "013")
    hosted = sr.hosted_elements(a0, from_boundaries.get(room013.GlobalId, []))
    doors = {g for items in hosted.values() for g, cls in items if cls == "IfcDoor"}
    check("a0: room 013's walls host at least one door", len(doors) >= 1, len(doors))
    check("hosted lists are (guid, class) pairs sorted by guid",
          all(items == sorted(items) and all(len(item) == 2 for item in items) for items in hosted.values()))

    # Fix pass F2: a room's doors and windows are those that reach it, not
    # every filling of its (often long) bounding walls.
    by_boundary = sr.space_fillings(a0, method="boundaries")
    by_geometry = sr.space_fillings(a0, method="geometry")
    check("a0: 291 (room, door or window) pairs from IfcRelSpaceBoundary",
          len(pairs(by_boundary)) == 291, len(pairs(by_boundary)))
    room = {s.Name: s.GlobalId for s in a0.by_type("IfcSpace")}
    classes = {n: sorted(c for _, c in by_boundary.get(room[n], [])) for n in ("013", "307", "321")}
    check("a0: room 013 has 1 door, 307 2 doors, 321 1 door and 3 windows",
          classes == {"013": ["IfcDoor"], "307": ["IfcDoor", "IfcDoor"],
                      "321": ["IfcDoor", "IfcWindow", "IfcWindow", "IfcWindow"]}, classes)
    # Measured 2026-11-19: the geometric rule agrees on 279 of 291; the 12
    # extra and 12 missed pairs involve 7 doors, 6 of them doors whose
    # boundaries name rooms on two storeys (an export quirk the geometry,
    # which puts each door on one storey, does not reproduce).
    agree = pairs(by_geometry) & pairs(by_boundary)
    check("a0: the geometric rule agrees on 279 of the 291 pairs (12 extra, 12 missed)",
          len(agree) == 279 and len(pairs(by_geometry) - agree) == 12 and len(pairs(by_boundary) - agree) == 12,
          f"{len(agree)} agree, {len(pairs(by_geometry) - agree)} extra, {len(pairs(by_boundary) - agree)} missed")
    geo = {n: sorted(c for _, c in by_geometry.get(room[n], [])) for n in ("013", "307", "321")}
    check("a0: the geometric rule gets rooms 013, 307 and 321 right", geo == classes, geo)

    door_pairs = {tuple(sorted((a, b))) for a, nbrs in sr.door_adjacent_spaces(a0).items() for b in nbrs}
    check("a0: space pairs sharing a door (bi2m-87 counted 89 from boundaries)", len(door_pairs) > 0,
          f"{len(door_pairs)} pairs via AccessGraph")

    p2 = ifcopenshell.open(str(P2))
    p2_walls = sr.space_walls(p2)
    check("p2: 441 (space, wall) pairs from the geometric rule", len(pairs(p2_walls)) == 441, len(pairs(p2_walls)))
    tag = {w.GlobalId: w.Tag for w in p2.by_type("IfcWall")}
    crd2 = {tag[g] for g in p2_walls.get(by_name(p2, "CRD2").GlobalId, [])}
    check("p2: CRD2 is bounded by walls 3151200, 3151208, 3381406", crd2 == {"3151200", "3151208", "3381406"},
          sorted(crd2))
    eco12 = {tag[g] for g in p2_walls.get(by_name(p2, "ECO12").GlobalId, [])}
    check("p2: ECO12 shares wall 3151200 with CRD2", "3151200" in eco12, sorted(eco12))
    # p2 has no boundaries: geometry only. Each of CRD2's 5 doors joins it to
    # exactly one other room (the door/room graph finds 3 of them).
    fillings = sr.space_fillings(p2)
    by_door = {}
    for space, items in fillings.items():
        for guid, _ in items:
            by_door.setdefault(guid, set()).add(p2.by_guid(space).Name)
    crd2_fillings = fillings.get(by_name(p2, "CRD2").GlobalId, [])
    partners = sorted(name for guid, _ in crd2_fillings for name in by_door[guid] - {"CRD2"})
    check("p2: CRD2 reaches 5 doors and no window, to ECO11, PSR1, PSR2, ECO12 and CRD1",
          sorted(c for _, c in crd2_fillings) == ["IfcDoor"] * 5
          and partners == ["CRD1", "ECO11", "ECO12", "PSR1", "PSR2"], partners)
    behind = sorted(p2.by_guid(g).Name for g in sr.rooms_sharing_doors(fillings).get(by_name(p2, "CRD2").GlobalId, []))
    check("p2: CRD2's door-sharing rooms are the 5 rooms behind its doors",
          behind == ["CRD1", "ECO11", "ECO12", "PSR1", "PSR2"], behind)
    report()


def report():
    for name, ok, detail in RESULTS:
        print(f"  [{'PASS' if ok else 'FAIL'}] {name}" + (f" - {detail}" if detail != "" else ""))
    passed = sum(ok for _, ok, _ in RESULTS)
    print(f"\n{passed}/{len(RESULTS)} checks passed")
    sys.exit(0 if passed == len(RESULTS) else 1)


if __name__ == "__main__":
    main()
