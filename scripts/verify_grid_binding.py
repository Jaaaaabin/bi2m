"""Self-checks for src/recognition/detectors/grid_binding.py.

    uv run python scripts/verify_grid_binding.py

The synthetic checks need nothing outside the repository: hand-written axes
and element primitives for the binding rule itself, and a small IFC4 model
built in memory for the part that reads a model. The checks on case 1 of the
reference-grid study (notes/pp/p1/case1_AR.ifc, local only) are skipped with a
note when that file is absent.

Exit code 0 when every check passes, 1 otherwise.
"""

import copy
import json
import math
import random
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "scripts"))
sys.path.insert(0, str(REPO_ROOT / "src"))

import ifcopenshell  # noqa: E402
import ifcopenshell.api  # noqa: E402
import numpy as np  # noqa: E402

from modality import declared_grid as dg  # noqa: E402
from recognition.detectors import grid_binding as gb  # noqa: E402
from verify_grid_lines import CASE_1, ifc_model  # noqa: E402 - the in-memory model with orphan axes

RESULTS = []
KEY = "0123456789abcdef"


def check(name, condition, detail=""):
    RESULTS.append((name, bool(condition), detail))


# --------------------------------------------------------------------------
# Hand-written axes and primitives (the shape grid_words.element_primitives gives)
# --------------------------------------------------------------------------

def cross_axes():
    """Axis "1" along y at x 0; axes "A" and "B" along x at y 0 and y 4."""
    return dg.merge_axes([
        dg.make_axis("1", "U", "g", [(0, -5), (0, 5)]),
        dg.make_axis("A", "V", "g", [(-5, 0), (5, 0)]),
        dg.make_axis("B", "V", "g", [(-5, 4), (5, 4)]),
    ])


def col(guid, x, y):
    return {"guid": guid, "kind": "C", "storey": None, "z": [0.0, 3.0], "point": [x, y]}


def wall(guid, p0, p1, kind="W"):
    return {"guid": guid, "kind": kind, "storey": None, "z": [0.0, 3.0], "segment": [list(p0), list(p1)], "width": 0.2}


def turned(guid, centre, degrees, half=2.0):
    """A wall of length 2 * half through `centre`, turned by `degrees` from the x direction."""
    dx, dy = half * math.cos(math.radians(degrees)), half * math.sin(math.radians(degrees))
    return wall(guid, (centre[0] - dx, centre[1] - dy), (centre[0] + dx, centre[1] + dy))


def records(primitives, load_bearing=(), source="declared", axes=None, **options):
    return gb.binding_records(KEY, cross_axes() if axes is None else axes, source, primitives, set(load_bearing), **options)


def by_type(found):
    bindings = {r["evidence"]["metrics"]["axisTag"]: r for r in found if r["type"] == "grid_axis_binding"}
    off = [r for r in found if r["type"] == "grid_off_axis"]
    return bindings, off


def guids(record, role=None):
    return [m["guid"] for m in record["members"] if role is None or m["role"] == role]


def undated(found):
    found = copy.deepcopy(found)
    for r in found:
        r["provenance"].pop("generatedAt")
    return found


def rule_checks():
    # ---- the plan's case: one column on an axis, one wall 2 m off ----
    found = records([col("c1", 0, 2), wall("w1", (-2, 2), (2, 2))])
    bindings, off = by_type(found)
    check("a column on an axis and a wall 2 m off give one binding and one off-axis record",
          sorted(bindings) == ["1"] and guids(bindings["1"]) == ["c1"] and len(off) == 1 and guids(off[0]) == ["w1"],
          [(r["type"], guids(r)) for r in found])
    check("the off-axis record gives the distance to the nearest parallel axis and names the axes with no element",
          off and off[0]["evidence"]["metrics"] == {"count": 1, "offsetsM": {"w1": 2.0}, "emptyAxes": ["A", "B"]},
          off[0]["evidence"]["metrics"] if off else None)

    # ---- columns ----
    bindings, off = by_type(records([col("c1", 0, 0)]))
    check("a column on an intersection is a member of both axes", sorted(bindings) == ["1", "A"]
          and guids(bindings["1"]) == guids(bindings["A"]) == ["c1"] and off == [], sorted(bindings))
    bindings, off = by_type(records([col("near", 0.005, 3), col("far", 0.02, -3)]))
    check("a column 5 mm from an axis is bound, one 2 cm away is off the grid by that distance",
          guids(bindings.get("1", {"members": []})) == ["near"] and off and off[0]["evidence"]["metrics"]["offsetsM"] == {"far": 0.02},
          (sorted(bindings), off[0]["evidence"]["metrics"] if off else None))
    bindings, off = by_type(records([col("near", 0.005, 3), col("far", 0.02, -3)], tolerance_m=0.05))
    check("the tolerance is a parameter: at 5 cm both columns are bound, and the record says so",
          guids(bindings["1"]) == ["far", "near"] and off == [] and bindings["1"]["evidence"]["metrics"]["toleranceM"] == 0.05,
          (guids(bindings["1"]), bindings["1"]["evidence"]["metrics"]))
    bindings, off = by_type(records([col("beyond", 0, 40)]))
    check("an axis is an infinite line: a column past its drawn end is still on it",
          guids(bindings.get("1", {"members": []})) == ["beyond"] and off == [], (sorted(bindings), off))

    # ---- walls ----
    bindings, off = by_type(records([turned("flat", (1, 0), 0.5), turned("skew", (1, 0), 2.0), turned("shifted", (1, 0.02), 0.5)]))
    check("a wall within 1 degree of an axis with its centre on the line is bound",
          guids(bindings.get("A", {"members": []})) == ["flat"], sorted(bindings))
    check("a wall 2 degrees off has no parallel axis (offset null); one parallel but 2 cm aside is off by 2 cm",
          off and guids(off[0]) == ["shifted", "skew"] and off[0]["evidence"]["metrics"]["offsetsM"] == {"shifted": 0.02, "skew": None},
          off[0]["evidence"]["metrics"] if off else None)
    bindings, off = by_type(records([wall("b1", (-2, 0), (2, 0), kind="B"), wall("b2", (-2, 1), (2, 1), kind="B")]))
    check("beams are ignored: neither bound nor off the grid", bindings == {} and off == [], (sorted(bindings), off))

    # ---- roles ----
    found = records([col("c-lb", 0, 1), col("c-no", 0, 2), wall("w-lb", (-2, 0), (0, 0)), wall("w-no", (1, 0), (3, 0))],
                    load_bearing=["c-lb", "w-lb"])
    bindings, off = by_type(found)
    roles = {m["guid"]: m["role"] for r in bindings.values() for m in r["members"]}
    check("load-bearing columns and walls are principal, the others supplementary",
          roles == {"c-lb": "principal", "c-no": "supplementary", "w-lb": "principal", "w-no": "supplementary"}, roles)
    check("each binding counts its principal and supplementary members",
          [(bindings[t]["evidence"]["metrics"]["principalCount"], bindings[t]["evidence"]["metrics"]["supplementaryCount"])
           for t in ("1", "A")] == [(1, 1), (1, 1)], {t: r["evidence"]["metrics"] for t, r in bindings.items()})

    # ---- record shape ----
    found = records([col("c2", 0, 2), col("c1", 0, 1), wall("w1", (-2, 2), (2, 2))], load_bearing=["c1"],
                    ifc_class={"c1": "IfcColumn", "c2": "IfcColumn", "w1": "IfcWallStandardCase"})
    bindings, off = by_type(found)
    one = bindings["1"]
    check("a binding is a positive grid_axis_binding record of the grid_binding detector",
          (one["type"], one["polarity"], one["provenance"]["detector"]) == ("grid_axis_binding", "positive", "grid_binding"),
          (one["type"], one["polarity"], one["provenance"]))
    check("a binding's id is the content key, the axis and the sorted member GUIDs", one["id"] == f"{KEY}-gridaxis-1-c1-c2", one["id"])
    check("members are sorted by GUID and carry their role and class",
          one["members"] == [{"guid": "c1", "role": "principal", "ifcClass": "IfcColumn"},
                             {"guid": "c2", "role": "supplementary", "ifcClass": "IfcColumn"}], one["members"])
    check("a binding's metrics name the axis, its family, the source and the rule's two tolerances",
          one["evidence"]["metrics"] == {"axisTag": "1", "family": "F2", "source": "declared", "toleranceM": 0.01,
                                         "angleDeg": 1.0, "principalCount": 1, "supplementaryCount": 1}, one["evidence"]["metrics"])
    check("the off-axis record is one negative grid_off_axis record with off-grid members",
          len(off) == 1 and (off[0]["type"], off[0]["polarity"], off[0]["id"]) == ("grid_off_axis", "negative", f"{KEY}-gridoff-declared")
          and off[0]["members"] == [{"guid": "w1", "role": "off-grid", "ifcClass": "IfcWallStandardCase"}],
          off[0] if off else None)
    check("without a class map a column is an IfcColumn and a wall an IfcWall",
          [m["ifcClass"] for r in records([col("c1", 0, 1), wall("w1", (-2, 0), (2, 0))]) for m in r["members"]]
          == ["IfcColumn", "IfcWall"])
    lost = records([col("c1", 0, 1), wall("w1", (-2, 2), (2, 2))], source="declared-lost")
    check("the source of the axes is in every record and in the off-axis id",
          {r["evidence"]["metrics"].get("source") for r in lost if r["type"] == "grid_axis_binding"} == {"declared-lost"}
          and [r["id"] for r in lost if r["type"] == "grid_off_axis"] == [f"{KEY}-gridoff-declared-lost"], [r["id"] for r in lost])

    # ---- what is not a record ----
    bindings, off = by_type(records([col("c1", 0, 1)]))
    check("an axis with no member gets no record, and with nothing off the grid there is no off-axis record",
          sorted(bindings) == ["1"] and off == [], (sorted(bindings), off))
    check("no axes, or no columns and walls, give no records",
          records([col("c1", 0, 1)], axes=[]) == [] and records([]) == [] and records([wall("b", (0, 0), (1, 0), kind="B")]) == [])
    arc = dg.merge_axes([dg.make_axis("R", "W", "g", [(0, 0), (3, 1), (6, 0)]), dg.make_axis("A", "V", "g", [(-5, 4), (5, 4)])])
    bindings, off = by_type(records([col("on-arc", 3, 1), col("c1", 1, 4)], axes=arc))
    check("a curved axis binds nothing and is not called empty: the rule is defined for straight axes",
          sorted(bindings) == ["A"] and off and off[0]["evidence"]["metrics"]["emptyAxes"] == []
          and guids(off[0]) == ["on-arc"], (sorted(bindings), off[0]["evidence"]["metrics"] if off else None))

    # ---- determinism ----
    primitives = [col("c1", 0, 0), col("c2", 0, 2), col("c3", 3, 3), wall("w1", (-2, 0), (2, 0)), wall("w2", (-2, 2), (2, 2))]
    reference = records(primitives, load_bearing=["c1", "w1"])
    rng = random.Random(7)
    shuffled_primitives, shuffled_axes = list(primitives), cross_axes()
    rng.shuffle(shuffled_primitives)
    rng.shuffle(shuffled_axes)
    check("records do not depend on the order of the primitives or of the axes",
          undated(records(shuffled_primitives, load_bearing=["c1", "w1"], axes=shuffled_axes)) == undated(reference))
    check("records are JSON", json.loads(json.dumps(reference)) == reference)


# --------------------------------------------------------------------------
# A model: where the axes come from, and detect() on real elements
# --------------------------------------------------------------------------

def model_with_elements(prefix=None):
    """The orphan-axis model (A at y 0, B at y 5, "1" at x 2) plus four
    elements with a body: a load-bearing wall on A, a partition 2 m beside
    it, a column without a LoadBearing value on A x 1 and a load-bearing
    column on B x 1. ifcopenshell.api takes metres whatever the model's unit."""
    model = ifc_model(prefix=prefix, orphan_copies=1)
    context = ifcopenshell.api.run("context.add_context", model, context_type="Model")
    body = ifcopenshell.api.run("context.add_context", model, context_type="Model", context_identifier="Body",
                                target_view="MODEL_VIEW", parent=context)

    def box(ifc_class, name, x, y, length, thickness, pset=None, load_bearing=None):
        element = ifcopenshell.api.run("root.create_entity", model, ifc_class=ifc_class, name=name)
        shape = ifcopenshell.api.run("geometry.add_wall_representation", model, context=body, length=length, height=3.0,
                                     thickness=thickness)
        ifcopenshell.api.run("geometry.assign_representation", model, product=element, representation=shape)
        matrix = np.eye(4)
        matrix[0][3], matrix[1][3] = x, y  # the body runs from this corner: +length in x, +thickness in y
        ifcopenshell.api.run("geometry.edit_object_placement", model, product=element, matrix=matrix)
        if pset:
            properties = ifcopenshell.api.run("pset.add_pset", model, product=element, name=pset)
            ifcopenshell.api.run("pset.edit_pset", model, pset=properties, properties={"LoadBearing": load_bearing})

    box("IfcWall", "w-lb", -2.0, -0.1, 4.0, 0.2, "Pset_WallCommon", True)
    box("IfcWall", "w-part", -2.0, 1.9, 4.0, 0.2, "Pset_WallCommon", False)
    box("IfcColumn", "c-plain", 1.85, -0.15, 0.3, 0.3)
    box("IfcColumn", "c-lb", 1.85, 4.85, 0.3, 0.3, "Pset_ColumnCommon", True)
    return model


def named(model, found):
    """{axis tag or "off": [(element name, role, class)]}: records by element name, as GUIDs are new in every model."""
    name = {e.GlobalId: e.Name for e in model.by_type("IfcElement")}
    return {(r["evidence"]["metrics"].get("axisTag") or "off"): [(name[m["guid"]], m["role"], m["ifcClass"]) for m in r["members"]]
            for r in found}


def model_checks():
    axes, source = gb.model_axes(ifc_model(with_grid=True), 1.0)
    check("a model with an IfcGrid and orphan axes binds to the declared axes only",
          source == "declared" and [a["id"] for a in axes] == ["X", "Y"], (source, [a["id"] for a in axes]))
    axes, source = gb.model_axes(ifc_model(), 1.0)
    check("a model with orphan axes and no IfcGrid binds to its lost grid",
          source == "declared-lost" and [a["id"] for a in axes] == ["1", "A", "B"], (source, [a["id"] for a in axes]))
    axes, source = gb.model_axes(ifc_model(orphan_copies=0), 1.0)
    check("a model with neither has no axes, and detect() gives no records",
          (axes, source) == ([], None) and gb.detect(ifc_model(orphan_copies=0), None, KEY) == [], (axes, source))
    check("axes without a column or wall give no records", gb.detect(ifc_model(), None, KEY) == [])

    model = model_with_elements()
    found = gb.detect(model, None, KEY)
    expected = {"1": [("c-lb", "principal", "IfcColumn"), ("c-plain", "supplementary", "IfcColumn")],
                "A": [("c-plain", "supplementary", "IfcColumn"), ("w-lb", "principal", "IfcWall")],
                "B": [("c-lb", "principal", "IfcColumn")],
                "off": [("w-part", "off-grid", "IfcWall")]}
    by_name = {tag: sorted(members) for tag, members in named(model, found).items()}
    check("detect() reads columns and walls from the model: who is on which axis, with LoadBearing as the role",
          by_name == expected, by_name)
    off = [r for r in found if r["type"] == "grid_off_axis"]
    check("detect() says the partition is 2 m from the nearest parallel axis, on the lost grid",
          len(off) == 1 and list(off[0]["evidence"]["metrics"]["offsetsM"].values()) == [2.0]
          and off[0]["evidence"]["metrics"]["emptyAxes"] == [] and off[0]["id"] == f"{KEY}-gridoff-declared-lost",
          off[0]["evidence"]["metrics"] if off else None)
    milli = model_with_elements(prefix="MILLI")
    check("a millimetre model gives the same bindings",
          {tag: sorted(members) for tag, members in named(milli, gb.detect(milli, None, KEY)).items()} == expected)
    check("detect() twice on one model gives the same records", undated(gb.detect(model, None, KEY)) == undated(found))
    wide = named(model, gb.detect(model, None, KEY, tolerance_m=2.5))
    check("detect() passes its tolerance on: at 2.5 m the partition is bound to axis A",
          "off" not in wide and ("w-part", "supplementary", "IfcWall") in wide["A"], wide)


def case_1_checks():
    if not CASE_1.exists():
        print(f"skip  case 1 binding: {CASE_1} not found")
        return
    model = ifcopenshell.open(str(CASE_1))
    found = gb.detect(model, None, KEY)
    bindings = [r for r in found if r["type"] == "grid_axis_binding"]
    off = [r for r in found if r["type"] == "grid_off_axis"]
    cls = {m["guid"]: m["ifcClass"] for r in found for m in r["members"]}
    role = {m["guid"]: m["role"] for r in bindings for m in r["members"]}
    bound_columns = {g for g in role if cls[g] == "IfcColumn"}
    bound_walls = {g for g in role if cls[g] == "IfcWall"}
    check("case 1: 19 axis records and one off-axis record, on the lost grid",
          len(bindings) == 19 and len(off) == 1 and {r["evidence"]["metrics"]["source"] for r in bindings} == {"declared-lost"}
          and off[0]["id"] == f"{KEY}-gridoff-declared-lost", (len(bindings), len(off)))
    check("case 1: 148 of 152 columns are bound, all of them principal",
          len(bound_columns) == 148 and {role[g] for g in bound_columns} == {"principal"}, len(bound_columns))
    check("case 1: all 30 load-bearing walls and 70 of the 118 partitions are bound",
          sum(1 for g in bound_walls if role[g] == "principal") == 30 and sum(1 for g in bound_walls if role[g] == "supplementary") == 70,
          (sum(1 for g in bound_walls if role[g] == "principal"), sum(1 for g in bound_walls if role[g] == "supplementary")))
    metrics = off[0]["evidence"]["metrics"] if off else {"offsetsM": {}, "emptyAxes": None, "count": None}
    off_columns = sorted(v for g, v in metrics["offsetsM"].items() if cls[g] == "IfcColumn")
    off_walls = sorted(v for g, v in metrics["offsetsM"].items() if cls[g] == "IfcWall")
    check("case 1: 48 partitions and 4 columns are off the grid", (len(off_walls), len(off_columns), metrics["count"]) == (48, 4, 52),
          (len(off_walls), len(off_columns), metrics["count"]))
    check("case 1: the partitions are 1.48 to 3.76 m from the nearest parallel axis",
          bool(off_walls) and 1.475 <= off_walls[0] <= 1.485 and 3.755 <= off_walls[-1] <= 3.765, (off_walls[:1], off_walls[-1:]))
    check("case 1: two columns miss an axis by 1.4 cm, two by 1.38 m", off_columns == [0.014, 0.014, 1.38, 1.38], off_columns)
    check("case 1: axis F carries no column or wall", metrics["emptyAxes"] == ["F"], metrics["emptyAxes"])
    check("case 1: the records carry the default tolerances",
          {(r["evidence"]["metrics"]["toleranceM"], r["evidence"]["metrics"]["angleDeg"]) for r in bindings} == {(0.01, 1.0)})
    e = next((r for r in bindings if r["evidence"]["metrics"]["axisTag"] == "E"), None)
    check("case 1: axis E's id is the key, the axis and its member GUIDs",
          e is not None and e["id"] == f"{KEY}-gridaxis-E-" + "-".join(m["guid"] for m in e["members"])
          and [m["guid"] for m in e["members"]] == sorted(m["guid"] for m in e["members"]), e["id"][:60] if e else None)
    check("case 1: two runs give identical records", undated(gb.detect(model, None, KEY)) == undated(found))
    loose = {m["guid"] for r in gb.detect(model, None, KEY, tolerance_m=0.02) if r["type"] == "grid_axis_binding"
             for m in r["members"] if m["ifcClass"] == "IfcColumn"}
    check("case 1: at 2 cm the two near columns are bound too (150)", len(loose) == 150, len(loose))


def main():
    rule_checks()
    model_checks()
    case_1_checks()

    failed = [r for r in RESULTS if not r[1]]
    for name, ok, detail in RESULTS:
        print(f"{'ok  ' if ok else 'FAIL'} {name}" + ("" if ok else f"  ->  {detail}"))
    print(f"\n{len(RESULTS) - len(failed)} of {len(RESULTS)} checks passed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
