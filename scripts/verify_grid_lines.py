"""Self-checks for src/modality/grid_lines.py and the sidecar merge of
scripts/grid_lines.py, on synthetic grids. The merge checks write into a
temporary folder that is removed afterwards.

    uv run python scripts/verify_grid_lines.py

The lost-grid checks (orphan IfcGridAxis, 2026-11-19) build a small IFC4 model
in memory. One block reads a local model, notes/pp/p1/case1_AR.ifc, and is
skipped with a note when that file is absent, so the script still needs
nothing outside the repository.

Exit code 0 when every check passes, 1 otherwise.
"""

import importlib.util
import json
import math
import random
import sys
import tempfile
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "src"))

import ifcopenshell  # noqa: E402
import ifcopenshell.api  # noqa: E402
import ifcopenshell.guid  # noqa: E402

from modality import declared_grid as dg  # noqa: E402
from modality import grid_lines as gl  # noqa: E402

CASE_1 = REPO_ROOT / "notes" / "pp" / "p1" / "case1_AR.ifc"

RESULTS = []


def check(name, condition, detail=""):
    RESULTS.append((name, bool(condition), detail))


def load_cli():
    spec = importlib.util.spec_from_file_location("grid_lines_cli", REPO_ROOT / "scripts" / "grid_lines.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


XS = [0, 6, 12, 18]
YS = [0, 8]


def grid(guid, storey, extra=(), name="Raster"):
    axes = [dg.make_axis(str(i + 1), "U", guid, [(x, -2), (x, 10)]) for i, x in enumerate(XS)]
    axes += [dg.make_axis("AB"[j], "V", guid, [(-2, y), (20, y)]) for j, y in enumerate(YS)]
    for tag, family, p0, p1 in extra:
        axes.append(dg.make_axis(tag, family, guid, [p0, p1]))
    return {"guid": guid, "name": name, "predefinedType": None, "storey": storey, "axes": axes, "skippedAxes": []}


def storeys(n, z0=0.0, step=3.0):
    return [{"guid": f"S{k}", "name": f"Level {k}", "elevation": z0 + k * step, "z": z0 + k * step} for k in range(n)]


def build(grids, levels, heights=None):
    heights = heights if heights is not None else {g["guid"]: next(s["z"] for s in levels if s["guid"] == g["storey"])
                                                   for g in grids if g["storey"] is not None}
    variants, table = gl.grid_variants(grids, levels, heights)
    return variants, table, gl.line_specs(variants, {g["guid"]: g["name"] for g in grids})


def spec_problems(spec, prefix=None):
    """The subset of views/lineSpec.js normalizeLineSpec these specs rely on."""
    prefix = prefix or gl.GRID_LINE_PREFIX
    problems = []
    n = len(spec["points"])
    if spec["kind"] not in ("segment", "polyline") or (spec["kind"] == "segment") != (n == 2) or n < 2:
        problems.append("kind/points")
    if spec["space"] != "ifcPlan" or not all(len(p) == 2 and all(math.isfinite(v) for v in p) for p in spec["points"]):
        problems.append("points")
    if set(spec["height"]) != {"ifcZ"} or not math.isfinite(spec["height"]["ifcZ"]):
        problems.append("height")
    style = spec["style"]
    if not (isinstance(style["color"], str) and style["width"] >= 1 and 0 <= style["opacity"] <= 1):
        problems.append("style")
    if style.get("dashed") and not (style["width"] > 1 and style["dashSize"] > 0 and style["gapSize"] > 0):
        problems.append("dash")  # only a fat line (width above 1) can be dashed
    if not spec["id"].startswith(prefix) or not isinstance(spec["meta"].get("label"), str):
        problems.append("id/label")
    return problems


ORPHANS = (("A", (0, 0), (10, 0)), ("B", (0, 5), (10, 5)), ("1", (2, -1), (2, 6)))


def ifc_model(prefix=None, orphan_copies=2, with_grid=False, bent=False, storeys=True):
    """A small IFC4 model in memory: `orphan_copies` copies of the three
    ORPHANS axes that no IfcGrid holds, optionally one bent orphan axis "K"
    and an IfcGrid holding axes "X" and "Y". Coordinates are written in the
    model's own length unit (metres, or millimetres with prefix="MILLI").
    The lower storey is created second, so "lowest" cannot mean "first"."""
    model = ifcopenshell.api.run("project.create_file", version="IFC4")
    ifcopenshell.api.run("root.create_entity", model, ifc_class="IfcProject", name="synthetic")
    unit = ifcopenshell.api.run("unit.add_si_unit", model, unit_type="LENGTHUNIT", prefix=prefix)
    ifcopenshell.api.run("unit.assign_unit", model, units=[unit])
    k = 1000.0 if prefix == "MILLI" else 1.0

    def axis(tag, *points):
        curve = model.createIfcPolyline([model.createIfcCartesianPoint((x * k, y * k)) for x, y in points])
        return model.createIfcGridAxis(tag, curve, True)

    if storeys:
        for name, elevation in (("Upper", 3.0), ("Lower", -1.5)):
            model.create_entity("IfcBuildingStorey", GlobalId=ifcopenshell.guid.new(), Name=name, Elevation=elevation * k)
    for _ in range(orphan_copies):
        for tag, p0, p1 in ORPHANS:
            axis(tag, p0, p1)
    if bent:
        axis("K", (0, 8), (5, 8), (5, 12))
    if with_grid:
        model.create_entity("IfcGrid", GlobalId=ifcopenshell.guid.new(), Name="held",
                            UAxes=[axis("X", (0, 9), (10, 9))], VAxes=[axis("Y", (9, -1), (9, 10))])
    return model


def orphan_axis_checks():
    axes = dg.read_orphan_axes(ifc_model())
    check("two identical copies of three orphan axes read as three axes",
          [a["id"] for a in axes] == ["1", "A", "B"] and all(len(a["tags"]) == 1 for a in axes), [a["id"] for a in axes])
    by_id = {a["id"]: a for a in axes}
    check("an orphan axis keeps its points, in plan metres", by_id.get("A", {}).get("points") == [[0.0, 0.0], [10.0, 0.0]]
          and by_id.get("1", {}).get("points") == [[2.0, -1.0], [2.0, 6.0]], {i: a["points"] for i, a in by_id.items()})
    check("an orphan axis names no grid and no declared family",
          all(a["grids"] == [] and a["declaredFamilies"] == [] for a in axes), [(a["grids"], a["declaredFamilies"]) for a in axes])
    milli = dg.read_orphan_axes(ifc_model(prefix="MILLI"))
    check("a millimetre model gives the same axes in metres",
          [(a["id"], a["points"]) for a in milli] == [(a["id"], a["points"]) for a in axes], [(a["id"], a["points"]) for a in milli])
    held = dg.read_orphan_axes(ifc_model(with_grid=True))
    check("an axis held by an IfcGrid is not an orphan", [a["id"] for a in held] == ["1", "A", "B"], [a["id"] for a in held])
    check("a model whose axes all belong to a grid has no orphan axes",
          dg.read_orphan_axes(ifc_model(orphan_copies=0, with_grid=True)) == [])
    bent = {a["id"]: a for a in dg.read_orphan_axes(ifc_model(bent=True))}
    check("a bent orphan axis keeps every point and is not straight",
          len(bent.get("K", {}).get("points", [])) == 3 and bent["K"]["straight"] is False, bent.get("K"))

    if not CASE_1.exists():
        print(f"skip  case 1 orphan axes: {CASE_1} not found")
        return
    axes = dg.read_orphan_axes(ifcopenshell.open(str(CASE_1)))
    # by direction, with a tolerance: the kernel returns E as x -14.313260318460278 .. -14.313260318460161
    vertical = {a["id"]: a["points"][0][0] for a in axes if abs(a["angle"] - 90.0) < 0.01}
    horizontal = {a["id"]: a["points"][0][1] for a in axes if min(a["angle"], 180.0 - a["angle"]) < 0.01}
    check("case 1: 40 orphan axes read as the architect's 20", len(axes) == 20, len(axes))
    check("case 1: eleven axes E..V run along y, nine J..Y along x",
          sorted(vertical) == list("EFGHIOPSTUV") and sorted(horizontal) == list("JKLMNQWXY"), (sorted(vertical), sorted(horizontal)))
    check("case 1: axis E is at x -14.31 and axis V at x 45.69",
          abs(vertical.get("E", 0) + 14.31) < 0.005 and abs(vertical.get("V", 0) - 45.69) < 0.005, (vertical.get("E"), vertical.get("V")))


LOST_STYLE = {"color": "#60a5fa", "width": 2, "opacity": 0.9, "dashed": True, "dashSize": 0.5, "gapSize": 0.25}


def drawn(specs):
    """What a lost-grid line draws, without the storey GUIDs (new in every synthetic model)."""
    return [(s["id"], s["kind"], s["points"], s["height"], s["style"], s["meta"]["family"], s["meta"]["label"]) for s in specs]


def lost_line_checks():
    model = ifc_model()
    lower = next(s for s in model.by_type("IfcBuildingStorey") if s.Name == "Lower")
    specs, summary = gl.model_lost_grid_lines(model, 1.0)
    check("three orphan axes give three lost-grid lines, ids from the axis tags",
          [s["id"] for s in specs] == ["grid-lost:1", "grid-lost:A", "grid-lost:B"], [s["id"] for s in specs])
    check("a lost-grid line is a dashed light-blue segment in plan metres",
          all(s["kind"] == "segment" and s["space"] == "ifcPlan" and s["style"] == LOST_STYLE for s in specs)
          and specs[1]["points"] == [[0.0, 0.0], [10.0, 0.0]], [(s["kind"], s["style"], s["points"]) for s in specs[:2]])
    check("lost-grid lines are drawn at the lowest storey and name it",
          all(s["height"] == {"ifcZ": -1.5} and s["meta"]["storeys"] == [lower.GlobalId] for s in specs),
          [(s["height"], s["meta"]["storeys"]) for s in specs[:1]])
    check("a lost-grid line's family is declared-lost and its label the axis tag",
          [(s["meta"]["family"], s["meta"]["label"]) for s in specs] == [("declared-lost", t) for t in ("1", "A", "B")],
          [(s["meta"]["family"], s["meta"]["label"]) for s in specs])
    check("every lost-grid spec has the shape lineSpec.js accepts", all(not spec_problems(s, gl.LOST_LINE_PREFIX) for s in specs),
          [(s["id"], spec_problems(s, gl.LOST_LINE_PREFIX)) for s in specs])
    check("the summary says how many axes, at which storey and height",
          summary == {"axes": 3, "storey": lower.GlobalId, "z": -1.5}, summary)
    check("lost-grid specs are JSON", json.loads(json.dumps(specs)) == specs)
    check("a millimetre model draws the same lost-grid lines",
          drawn(gl.model_lost_grid_lines(ifc_model(prefix="MILLI"), 0.001)[0]) == drawn(specs))
    bent = {s["id"]: s for s in gl.model_lost_grid_lines(ifc_model(bent=True), 1.0)[0]}
    check("a bent orphan axis is a polyline", bent.get("grid-lost:K", {}).get("kind") == "polyline"
          and len(bent["grid-lost:K"]["points"]) == 3, bent.get("grid-lost:K"))
    specs, summary = gl.model_lost_grid_lines(ifc_model(with_grid=True), 1.0)
    check("a model that declares an IfcGrid gets no lost-grid lines, whatever orphan axes it has",
          specs == [] and summary["axes"] == 0, (len(specs), summary))
    specs, summary = gl.model_lost_grid_lines(ifc_model(orphan_copies=0), 1.0)
    check("a model without orphan axes gets no lost-grid lines", specs == [] and summary["axes"] == 0, (len(specs), summary))
    specs, summary = gl.model_lost_grid_lines(ifc_model(storeys=False), 1.0)
    check("without a storey the lost grid is drawn at z 0 and names none",
          len(specs) == 3 and all(s["height"] == {"ifcZ": 0.0} and s["meta"]["storeys"] == [] for s in specs)
          and summary == {"axes": 3, "storey": None, "z": 0.0}, (len(specs), summary))


def lost_sidecar_checks(cli):
    """The lost grid through scripts/grid_lines.py: the sidecar merge, the index and run()."""
    lost, lost_summary = gl.model_lost_grid_lines(ifc_model(), 1.0)
    no_grid = {"variants": [], "storeys": []}
    lost_ids = ["grid-lost:1", "grid-lost:A", "grid-lost:B"]
    with tempfile.TemporaryDirectory() as tmp:
        out = Path(tmp)
        authored = {"id": "sidecar:circle", "kind": "circle", "radius": 1, "points": [[0, 0, 0]]}
        (out / "k1.json").write_text(json.dumps({"schema": 1, "model": "m.ifc", "lines": [
            authored, {"id": "grid-lost:old", "points": [[0, 0], [1, 1]]}]}))
        total, kept = cli.update_sidecar(out, "k1", "m.ifc", [], no_grid, lost, lost_summary)
        cli.update_index(out, "k1", "m.ifc", total, 0, len(lost))
        doc = json.loads((out / "k1.json").read_text())
        check("lost-grid lines replace the old ones and leave authored lines alone",
              [line["id"] for line in doc["lines"]] == ["sidecar:circle"] + lost_ids and (total, kept) == (4, 1),
              ([line["id"] for line in doc["lines"]], total, kept))
        check("the sidecar says where its lost grid came from, and claims no declared grid",
              doc.get("lostGrid") == {"generator": cli.GENERATOR, **lost_summary} and "grid" not in doc, doc.get("lostGrid"))
        index = json.loads((out / "index.json").read_text())
        check("a model with only a lost grid is indexed with its own note and count",
              index["files"]["k1"] == {"model": "m.ifc", "lines": 4, "gridLines": 0, "lostGridLines": 3,
                                       "note": "lost grid: orphan IfcGridAxis (scripts/grid_lines.py)"}, index["files"]["k1"])
        before = (out / "k1.json").read_bytes()
        cli.update_sidecar(out, "k1", "m.ifc", [], no_grid, lost, lost_summary)
        check("a re-run with the same lost grid gives the same bytes", (out / "k1.json").read_bytes() == before)
        total, kept = cli.update_sidecar(out, "k1", "m.ifc", [], no_grid, [], {"axes": 0, "storey": None, "z": 0.0})
        cli.update_index(out, "k1", "m.ifc", total, 0, 0)
        doc = json.loads((out / "k1.json").read_text())
        index = json.loads((out / "index.json").read_text())
        check("a model whose lost grid is gone keeps only the authored lines",
              doc["lines"] == [authored] and "lostGrid" not in doc and "lostGridLines" not in index["files"]["k1"],
              (doc["lines"], index["files"]["k1"]))

        lines_dir = out / "lines"
        lines_dir.mkdir()
        ifc_model().write(str(out / "orphans.ifc"))
        row = cli.run(out / "orphans.ifc", lines_dir)
        doc = json.loads((lines_dir / f"{row['key']}.json").read_text()) if row["written"] else {"lines": []}
        index = json.loads((lines_dir / "index.json").read_text()) if row["written"] else {"files": {}}
        check("run() on a file with orphan axes and no IfcGrid writes its lost grid",
              (row["lines"], row["lost"]) == (0, 3) and [line["id"] for line in doc["lines"]] == lost_ids, row)
        check("run() lists the lost grid in the index",
              index["files"].get(row["key"], {}).get("lostGridLines") == 3 and index["files"][row["key"]]["gridLines"] == 0,
              index["files"].get(row["key"]))
        ifc_model(with_grid=True).write(str(out / "declared.ifc"))
        row = cli.run(out / "declared.ifc", lines_dir)
        doc = json.loads((lines_dir / f"{row['key']}.json").read_text())
        check("run() on a file that declares an IfcGrid writes the declared grid only",
              (row["lines"], row["lost"]) == (2, 0) and all(line["id"].startswith("grid:") for line in doc["lines"])
              and "lostGrid" not in doc, (row, [line["id"] for line in doc["lines"]]))

        if not CASE_1.exists():
            print(f"skip  case 1 sidecar: {CASE_1} not found")
            return
        row = cli.run(CASE_1, lines_dir)
        doc = json.loads((lines_dir / f"{row['key']}.json").read_text())
        lost_lines = [line for line in doc["lines"] if line["id"].startswith("grid-lost:")]
        check("case 1: the sidecar has 20 lost-grid lines at ifcZ 0.0",
              len(lost_lines) == 20 and len(doc["lines"]) == 20 and {line["height"]["ifcZ"] for line in lost_lines} == {0.0},
              (len(lost_lines), len(doc["lines"]), sorted({line["height"]["ifcZ"] for line in lost_lines})))


def main():
    orphan_axis_checks()
    lost_line_checks()
    lost_sidecar_checks(load_cli())

    # ---- Revit: one identical copy per storey ----
    levels = storeys(3)
    copies = [grid(f"g{k}", f"S{k}") for k in range(3)]
    variants, table, specs = build(copies, levels)
    check("identical copies on three storeys: one variant, one line per axis",
          len(variants) == 1 and len(specs) == 6, (len(variants), len(specs)))
    check("the variant is drawn at its lowest storey and lists all three",
          {s["height"]["ifcZ"] for s in specs} == {0.0} and specs[0]["meta"]["storeys"] == ["S0", "S1", "S2"],
          specs[0]["height"])
    check("every storey row names the variant, source own", all(r["source"] == "own" and r["variant"] == "S0" for r in table), table)
    check("the label names tag, family, grid and storeys",
          specs[0]["meta"]["label"] == "Axis 1 · F2 · Raster · Level 0, Level 1, Level 2", specs[0]["meta"]["label"])
    check("every spec has the shape lineSpec.js accepts", all(not spec_problems(s) for s in specs),
          [(s["id"], spec_problems(s)) for s in specs if spec_problems(s)])
    check("ids are unique and grid-prefixed", len({s["id"] for s in specs}) == len(specs)
          and all(s["id"].startswith("grid:S0:") for s in specs))

    # ---- the grid changes on the top storey ----
    changed = [grid("g0", "S0"), grid("g1", "S1"), grid("g2", "S2", extra=[("5", "U", (24, -2), (24, 10))])]
    variants, table, specs = build(changed, levels)
    check("a storey with an extra axis gets its own variant, at its own height",
          [v["id"] for v in variants] == ["S0", "S2"] and {s["height"]["ifcZ"] for s in specs if s["meta"]["variant"] == "S2"} == {6.0},
          [(v["id"], len(v["axes"])) for v in variants])
    check("the two variants carry 6 and 7 lines", sum(1 for s in specs if s["meta"]["variant"] == "S0") == 6
          and sum(1 for s in specs if s["meta"]["variant"] == "S2") == 7)
    partial_of = {(s["meta"]["variant"], s["meta"]["tags"][0]): s["meta"]["partial"] for s in specs}
    check("the extra axis lies past the V axes' ends, so they are partial there and only there",
          partial_of[("S2", "A")] and partial_of[("S2", "B")] and not partial_of[("S0", "A")], partial_of)

    # ---- a storey without a grid of its own ----
    variants, table, specs = build([grid("g0", "S0")], levels)
    check("borrowed storeys are not drawn", len(specs) == 6 and specs[0]["meta"]["storeys"] == ["S0"],
          [s["meta"]["storeys"] for s in specs[:1]])
    check("borrowed storeys are listed with their source and no variant",
          [(r["source"], r["variant"]) for r in table] == [("own", "S0"), ("borrowed", None), ("borrowed", None)], table)
    variants, table, specs = build([], levels)
    check("a model without a grid gives no lines and storeys of source none",
          specs == [] and all(r["source"] == "none" for r in table), table)

    # ---- a grid contained in no storey ----
    building = grid("gb", None)
    variants, table, specs = build([building], levels, heights={"gb": 99.0})
    check("a building-level grid is one variant at the lowest storey's z, not its own placement z",
          len(variants) == 1 and specs[0]["height"]["ifcZ"] == 0.0 and all(r["source"] == "building" for r in table),
          specs[0]["height"])

    # ---- the grid placement's z wins over the storey's ----
    variants, table, specs = build([grid("g0", "S0")], storeys(1), heights={"g0": -0.8})
    check("the height is the grid placement's z", specs[0]["height"] == {"ifcZ": -0.8}, specs[0]["height"])

    # ---- two grid objects overlapping on one storey ----
    twin = grid("g1", "S0", name="Raster copy")
    variants, table, specs = build([grid("g0", "S0"), twin], storeys(1))
    check("overlapping grid objects merge: one line per axis, both grids and names kept",
          len(specs) == 6 and specs[0]["meta"]["grids"] == ["g0", "g1"] and "Raster, Raster copy" in specs[0]["meta"]["label"],
          [s["meta"]["label"] for s in specs[:1]])

    # ---- families from geometry, not from the declared U/V/W lists ----
    revit_w = grid("g0", "S0", extra=[("7", "W", (3, -2), (3, 10)), ("D1", "W", (0, 0), (18, 8))])
    variants, table, specs = build([revit_w], storeys(1))
    by_tag = {s["meta"]["tags"][0]: s for s in specs}
    check("a W axis parallel to U takes U's family and colour, its declared family kept",
          by_tag["7"]["meta"]["family"] == by_tag["1"]["meta"]["family"]
          and by_tag["7"]["style"]["color"] == by_tag["1"]["style"]["color"]
          and by_tag["7"]["meta"]["declaredFamilies"] == ["W"], (by_tag["7"]["meta"], by_tag["1"]["meta"]["family"]))
    check("a diagonal is a third family with a third colour",
          len({s["style"]["color"] for s in specs}) == 3 and by_tag["D1"]["meta"]["family"] not in
          (by_tag["1"]["meta"]["family"], by_tag["A"]["meta"]["family"]), {t: s["meta"]["family"] for t, s in by_tag.items()})

    # ---- a partial axis ----
    partial = grid("g0", "S0", extra=[("2a", "U", (9, 0), (9, 4))])
    variants, table, specs = build([partial], storeys(1))
    p = next(s for s in specs if s["meta"]["tags"] == ["2a"])
    check("a partial axis is flagged and says so in its label",
          p["meta"]["partial"] is True and p["meta"]["label"].endswith("· partial"), p["meta"])
    check("full axes are not partial", all(s["meta"]["partial"] is False for s in specs if s is not p))

    # ---- a curved axis ----
    arc = grid("g0", "S0")
    arc["axes"].append(dg.make_axis("R", "W", "g0", [(10 + 5 * math.cos(t / 8 * math.pi), 4 + 5 * math.sin(t / 8 * math.pi))
                                                    for t in range(9)]))
    variants, table, specs = build([arc], storeys(1))
    r = next(s for s in specs if s["meta"]["tags"] == ["R"])
    check("a curved axis is a polyline with the ungrouped colour", r["kind"] == "polyline" and len(r["points"]) == 9
          and r["style"]["color"] == gl.UNGROUPED_COLOUR and r["meta"]["family"] is None, r["kind"])

    # ---- labels with many storeys ----
    many = storeys(6)
    variants, table, specs = build([grid(f"g{k}", f"S{k}") for k in range(6)], many)
    check("a label lists three storeys and counts the rest",
          specs[0]["meta"]["label"].endswith("Level 0, Level 1, Level 2 +3"), specs[0]["meta"]["label"])

    # ---- determinism ----
    reference = build(changed, levels)[2]
    shuffled = [dict(g, axes=list(g["axes"])) for g in changed]
    rng = random.Random(4)
    rng.shuffle(shuffled)
    for g in shuffled:
        rng.shuffle(g["axes"])
    check("specs do not depend on grid or axis input order", build(shuffled, levels)[2] == reference)
    check("specs are JSON", json.loads(json.dumps(reference)) == reference)

    # ---- the sidecar merge (scripts/grid_lines.py) ----
    cli = load_cli()
    with tempfile.TemporaryDirectory() as tmp:
        out = Path(tmp)
        authored = {"id": "sidecar:circle", "kind": "circle", "radius": 1, "points": [[0, 0, 0]]}
        (out / "k1.json").write_text(json.dumps({"schema": 1, "model": "m.ifc", "note": "authored",
                                                 "lines": [authored, {"id": "grid:old:1", "points": [[0, 0], [1, 1]]}]}))
        (out / "index.json").write_text(json.dumps({"schema": 1, "files": {"k0": {"model": "other.ifc", "lines": 2, "note": "keep"},
                                                                           "k1": {"model": "m.ifc", "lines": 2, "note": "authored"}}}))
        summary = {"variants": [], "storeys": []}
        total, kept = cli.update_sidecar(out, "k1", "m.ifc", reference, summary)
        cli.update_index(out, "k1", "m.ifc", total, len(reference))
        doc = json.loads((out / "k1.json").read_text())
        check("authored lines and fields are kept, the old grid lines replaced",
              doc["lines"][0] == authored and doc["note"] == "authored" and kept == 1
              and [line["id"] for line in doc["lines"][1:]] == [s["id"] for s in reference], [line["id"] for line in doc["lines"][:3]])
        index = json.loads((out / "index.json").read_text())
        check("the index keeps other models and the note, and counts both kinds of line",
              index["files"]["k0"]["note"] == "keep" and index["files"]["k1"] ==
              {"model": "m.ifc", "lines": len(reference) + 1, "gridLines": len(reference), "note": "authored"}, index["files"]["k1"])
        before = (out / "k1.json").read_bytes()
        cli.update_sidecar(out, "k1", "m.ifc", reference, summary)
        check("a re-run gives the same bytes", (out / "k1.json").read_bytes() == before)
        cli.update_sidecar(out, "k1", "m.ifc", [], summary)
        doc = json.loads((out / "k1.json").read_text())
        check("a model that lost its grid keeps only the authored lines", doc["lines"] == [authored] and "grid" not in doc)
        check("a model without a grid and without a file gets no file",
              cli.update_sidecar(out, "k2", "n.ifc", [], summary) is None and not (out / "k2.json").exists())
        cli.update_sidecar(out, "k3", "new.ifc", reference, summary)
        cli.update_index(out, "k3", "new.ifc", len(reference), len(reference))
        index = json.loads((out / "index.json").read_text())
        check("a new model gets the generator note", index["files"]["k3"]["note"] == f"declared IfcGrid ({cli.GENERATOR})"
              and list(index["files"]) == sorted(index["files"]), index["files"]["k3"])

    failed = [r for r in RESULTS if not r[1]]
    for name, ok, detail in RESULTS:
        print(f"{'ok  ' if ok else 'FAIL'} {name}" + ("" if ok else f"  ->  {detail}"))
    print(f"\n{len(RESULTS) - len(failed)} of {len(RESULTS)} checks passed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
