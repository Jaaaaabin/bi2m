"""Grid binding: which columns and walls sit on which grid axis, and which
sit on none.

One positive record per axis that carries at least one element
(`grid_axis_binding`), and one negative record per model for the elements on
no axis (`grid_off_axis`, the negative companion docs/detectors.md rule 12
asks for).

Axes. A model that declares an IfcGrid is bound to its declared axes, merged
over the per-storey copies (declared_grid.read_declared_grids, merge_axes):
source "declared". A model with no IfcGrid but with grid axes that no grid
holds is bound to that lost grid (declared_grid.read_orphan_axes): source
"declared-lost". A model with neither gets no record. Measured 2026-11-19: 25
of the 45 local uploads declare an IfcGrid; five of the eight local test
models of the reference-grid study carry orphan axes and no IfcGrid. Only
straight axes take part, since the rule is a distance and an angle to a line:
a curved axis binds nothing and is not reported as empty.

Elements. Columns as the centre of their plan box and walls as the centre
line of their footprint, from the mesh in world metres
(grid_words.element_primitives), never from placements (rule 10). Beams and
curtain walls are left out.

Rule. A column is bound to an axis when its point lies within `tolerance_m`
of the infinite line through the axis: how far an axis is drawn is a drawing
choice. A wall is bound when its direction is within ANGLE_DEG of the axis
and its centre within `tolerance_m` of that line. An element can be bound to
several axes; a column on an intersection is on two.

Roles. `principal` for a bound element whose LoadBearing is True
(properties.py), `supplementary` for every other bound element, which
includes a column whose LoadBearing is False or unset. Members of the
off-axis record are `off-grid`; its metrics give each one's distance to the
nearest parallel axis (the nearest axis for a column, null for a wall
parallel to none) and name the axes that carry nothing.

Thresholds. Both are conventions, not corpus measurements, which is why the
distance is a parameter (rule 2). What 0.01 m and 1 degree do, measured
2026-11-19:
  - Case 1 of the reference-grid study, a lost grid of 20 axes: 148 of 152
    columns, all 30 load-bearing walls and 70 of 118 partitions are bound,
    and 19 axes carry something (F does not). The column count is 148 for
    any tolerance below 0.014 m and 150 above it: two columns on OG1 miss
    axes W and Q by 1.4 cm. The other two are 1.38 m off, the 48 unbound
    partitions 1.48 to 3.76 m.
  - The 25 local uploads that declare an IfcGrid: 2694 of 3389 columns and
    1249 of 5115 walls are bound. Seven of those models have no column
    within 1 cm of any axis, because their axes are drawn on element faces
    (grid_words.CORNER_TOL_M is 0.35 m for that reason; at 0.35 m 3097
    columns are bound). On such a model the off-axis record holds most
    columns and walls. That is accepted while the category is a draft;
    whether "bound" should mean "the axis passes through the element's
    body" is an open question.

Determinism (rule 1): axes in id order, members sorted by GUID, ids built
from the content key, the axis id and the member GUIDs. That is the house
convention even where it is long: an axis with 45 members has an id of about
1 kB.
"""

from collections import defaultdict
import math

from ifc_units import length_scale
from modality import declared_grid as dg
from modality import grid_words as gw

from ..intent import make_intent, make_member
from ..properties import property_value

TOLERANCE_M = 0.01
ANGLE_DEG = 1.0
ROLE_PRINCIPAL, ROLE_SUPPLEMENTARY, ROLE_OFF = "principal", "supplementary", "off-grid"
# The primitive kinds that are bound (grid_words.CLASSES letters); beams are not.
DEFAULT_CLASS = {"C": "IfcColumn", "W": "IfcWall"}


def _line_distance(axis, point):
    """Perpendicular distance from `point` to the infinite line through a straight axis."""
    (x0, y0), (x1, y1) = axis["points"][0], axis["points"][-1]
    dx, dy = x1 - x0, y1 - y0
    return abs(dx * (point[1] - y0) - dy * (point[0] - x0)) / math.hypot(dx, dy)


def _angle_between(a, b):
    d = abs(a - b) % 180.0
    return min(d, 180.0 - d)


def _distances(primitive, axes, angle_deg):
    """{axis id: distance} to every axis the primitive could be bound to:
    all of them for a column, those within `angle_deg` of its direction for
    a wall (measured from the wall's centre)."""
    if primitive["kind"] == "C":
        return {a["id"]: _line_distance(a, primitive["point"]) for a in axes}
    (x0, y0), (x1, y1) = primitive["segment"]
    angle = math.degrees(math.atan2(y1 - y0, x1 - x0)) % 180.0
    centre = ((x0 + x1) / 2, (y0 + y1) / 2)
    return {a["id"]: _line_distance(a, centre) for a in axes if _angle_between(angle, a["angle"]) <= angle_deg}


def binding_records(file_key, axes, source, primitives, load_bearing, ifc_class=None,
                    tolerance_m=TOLERANCE_M, angle_deg=ANGLE_DEG):
    """The records for one model's axes and element primitives.

    `axes` are merged axis dicts (declared_grid.merge_axes), `primitives` the
    dicts grid_words.element_primitives gives, `load_bearing` the GUIDs whose
    LoadBearing is True, `ifc_class` an optional {guid: class}."""
    axes = sorted((dict(axis) for axis in axes), key=lambda axis: axis["id"])  # copies: assign_families writes into them
    dg.assign_families(axes)
    straight = [axis for axis in axes if axis["straight"]]
    if not straight:
        return []
    ifc_class = ifc_class or {}
    members, off = defaultdict(list), {}
    for primitive in sorted((p for p in primitives if p["kind"] in DEFAULT_CLASS), key=lambda p: p["guid"]):
        guid = primitive["guid"]
        cls = ifc_class.get(guid) or DEFAULT_CLASS[primitive["kind"]]
        distances = _distances(primitive, straight, angle_deg)
        on = [axis_id for axis_id, distance in distances.items() if distance <= tolerance_m]
        if not on:
            off[guid] = (round(min(distances.values()), 3) if distances else None, cls)
            continue
        role = ROLE_PRINCIPAL if guid in load_bearing else ROLE_SUPPLEMENTARY
        for axis_id in on:
            members[axis_id].append(make_member(guid, role, cls))

    records = []
    for axis in straight:
        bound = members.get(axis["id"])
        if not bound:
            continue
        principal = sum(1 for member in bound if member["role"] == ROLE_PRINCIPAL)
        records.append(make_intent(
            intent_id=f"{file_key}-gridaxis-{axis['id']}-" + "-".join(member["guid"] for member in bound),
            intent_type="grid_axis_binding",
            label=f"Grid axis {axis['id']}: {len(bound)} elements on the line",
            members=bound,
            detector="grid_binding",
            rule="element_on_axis",
            summary=(f"{principal} load-bearing and {len(bound) - principal} other columns and walls lie on axis "
                     f"{axis['id']} within {tolerance_m} m (walls within {angle_deg} degrees of its direction)."),
            metrics={"axisTag": axis["id"], "family": axis["family"], "source": source, "toleranceM": tolerance_m,
                     "angleDeg": angle_deg, "principalCount": principal, "supplementaryCount": len(bound) - principal},
        ))
    if off:
        empty = [axis["id"] for axis in straight if not members.get(axis["id"])]
        records.append(make_intent(
            intent_id=f"{file_key}-gridoff-{source}",
            intent_type="grid_off_axis",
            label=f"{len(off)} columns and walls on no grid axis",
            members=[make_member(guid, ROLE_OFF, off[guid][1]) for guid in sorted(off)],
            detector="grid_binding",
            rule="element_off_axis",
            summary=(f"{len(off)} columns and walls lie on no axis within {tolerance_m} m; "
                     f"{len(empty)} of {len(straight)} axes carry no column or wall."),
            metrics={"count": len(off), "offsetsM": {guid: off[guid][0] for guid in sorted(off)}, "emptyAxes": empty},
            polarity="negative",
        ))
    return records


def model_axes(model, scale):
    """(merged axes, source): the declared axes when the model has an IfcGrid,
    else its orphan axes, else ([], None). A declared grid wins whatever
    orphan axes the model also carries."""
    grids = dg.read_declared_grids(model, scale)
    if grids:
        return dg.merge_axes([axis for grid in grids for axis in grid["axes"]]), "declared"
    orphans = dg.read_orphan_axes(model, scale)
    return (orphans, "declared-lost") if orphans else ([], None)


def detect(model, extracted, file_key, tolerance_m=TOLERANCE_M):
    """Works off the open model; `extracted` is accepted and unused."""
    axes, source = model_axes(model, length_scale(model))
    if not axes:
        return []
    primitives, _report = gw.element_primitives(model)
    elements = {}
    for ifc_class in ("IfcColumn", "IfcWall"):  # by_type returns subtypes: one entry per GUID (rule 3)
        for element in model.by_type(ifc_class):
            elements.setdefault(element.GlobalId, element)
    load_bearing = {guid for guid, element in elements.items() if property_value(element, ("LoadBearing",)) is True}
    ifc_class = {guid: element.is_a() for guid, element in elements.items()}
    return binding_records(file_key, axes, source, primitives, load_bearing, ifc_class, tolerance_m)
