"""Self-checks for src/recognition/detectors/issue_import.py.

    uv run python scripts/verify_issue_import.py

Synthetic checks build a tiny in-memory IFC and write issue files into a
temporary folder that is removed afterwards. The checks on the papers' models
(notes/pp/, local only) are skipped with a note when those files are absent.

Exit code 0 when every check passes, 1 otherwise.
"""

import json
import sys
import tempfile
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "src"))

import ifcopenshell  # noqa: E402
import ifcopenshell.guid  # noqa: E402

from recognition.detectors import issue_import  # noqa: E402

RESULTS = []
A0 = REPO_ROOT / "notes/pp/p3/initial/a0.ifc"
A0_KEY = "8a7a45c0dca2b889"
P2 = REPO_ROOT / "notes/pp/p2/p2.ifc"
P2_KEY = "bf9c930ac264316d"
FIXTURES = REPO_ROOT / "notes/pp/issues"


def check(name, condition, detail=""):
    RESULTS.append((name, bool(condition), detail))


def tiny_model():
    model = ifcopenshell.file(schema="IFC4")
    for name in ("S1", "S2"):
        model.create_entity("IfcSpace", GlobalId=ifcopenshell.guid.new(), Name=name, LongName=f"Room {name}")
    model.create_entity("IfcWall", GlobalId=ifcopenshell.guid.new(), Name="W", Tag="4711")
    # Revit writes a door's Tag on its opening too, and a ramp's on its flight.
    model.create_entity("IfcDoor", GlobalId=ifcopenshell.guid.new(), Name="D", Tag="5000")
    model.create_entity("IfcOpeningElement", GlobalId=ifcopenshell.guid.new(), Name="O", Tag="5000")
    ramp = model.create_entity("IfcRamp", GlobalId=ifcopenshell.guid.new(), Name="R", Tag="6000")
    flight = model.create_entity("IfcRampFlight", GlobalId=ifcopenshell.guid.new(), Name="F", Tag="6000")
    model.create_entity("IfcRelAggregates", GlobalId=ifcopenshell.guid.new(), RelatingObject=ramp,
                        RelatedObjects=[flight])
    return model


def write_issues(folder, key, doc):
    path = Path(folder) / f"{key}.json"
    path.write_text(doc if isinstance(doc, str) else json.dumps(doc))
    return path


def issue(target, clause="IBC 1020.2", actual=0.9, required=1.1):
    return {"clause": clause, "variable": "corridor width", "required": required, "actual": actual,
            "unit": "m", "target": target}


def synthetic_checks():
    model = tiny_model()
    with tempfile.TemporaryDirectory() as tmp:
        check("no issues file -> no records", issue_import.detect(model, {}, "k0", issues_dir=tmp) == [])

        bad = write_issues(tmp, "k1", "{not json")
        try:
            issue_import.detect(model, {}, "k1", issues_dir=tmp)
            check("malformed JSON raises ValueError naming the path", False, "no error")
        except ValueError as err:
            check("malformed JSON raises ValueError naming the path", str(bad) in str(err), str(err))

        wrong = write_issues(tmp, "k2", {"schema": 2, "source": "x", "issues": []})
        try:
            issue_import.detect(model, {}, "k2", issues_dir=tmp)
            check("schema 2 raises ValueError naming the path", False, "no error")
        except ValueError as err:
            check("schema 2 raises ValueError naming the path", str(wrong) in str(err), str(err))

        write_issues(tmp, "k3", {"schema": 1, "source": "t", "issues": [
            issue({"spaceName": "S1"}), issue({"spaceName": "NOPE"}), issue({"revitId": "4711"}, clause="IBC 1009.1"),
        ]})
        records = issue_import.detect(model, {}, "k3", issues_dir=tmp)
        names = sorted(r["label"] for r in records)
        check("an unresolvable target is skipped, the others kept", len(records) == 2, names)
        check("revitId resolves an element's Tag", any(r["members"][0]["ifcClass"] == "IfcWall" for r in records))
        check("every record is negative with one 'issue' member",
              all(r["polarity"] == "negative" and [m["role"] for m in r["members"]] == ["issue"] for r in records))
        again = issue_import.detect(model, {}, "k3", issues_dir=tmp)
        check("two runs give identical ids in the same order",
              [r["id"] for r in records] == [r["id"] for r in again])

        # Fix pass F3: a malformed entry names the file; a bad guid is skipped.
        for key, entries in (("k4", ["oops", issue({"spaceName": "S1"})]),
                             ("k5", [dict(issue({"spaceName": "S1"}), target="S1")])):
            bad = write_issues(tmp, key, {"schema": 1, "source": "t", "issues": entries})
            try:
                issue_import.detect(model, {}, key, issues_dir=tmp)
                check(f"a malformed entry raises ValueError naming the path ({key})", False, "no error")
            except ValueError as err:
                check(f"a malformed entry raises ValueError naming the path ({key})", str(bad) in str(err), str(err))
        write_issues(tmp, "k6", {"schema": 1, "source": "t", "issues": [
            issue({"guid": 12345}), issue({"guid": model.by_type("IfcSpace")[0].GlobalId[:10]}),
            issue({"spaceName": "S2"}),
        ]})
        records = issue_import.detect(model, {}, "k6", issues_dir=tmp)
        check("a numeric or malformed guid is skipped, not a crash", len(records) == 1, [r["label"] for r in records])

        # Fix pass F6: a Revit ID shared with an opening or a part resolves the element.
        door = issue_import.resolve_target(model, {"revitId": "5000"})
        ramp = issue_import.resolve_target(model, {"revitId": "6000"})
        check("a revitId shared with the door's opening resolves the door",
              door is not None and door.is_a() == "IfcDoor", door)
        check("a revitId shared with a ramp's flight resolves the ramp",
              ramp is not None and ramp.is_a() == "IfcRamp", ramp)

        # Fix pass F5: one clause, one room, two variables -> two records.
        write_issues(tmp, "k7", {"schema": 1, "source": "t", "issues": [
            dict(issue({"spaceName": "S1"}, clause="IBC 1006.2.1"), variable="number of exits"),
            dict(issue({"spaceName": "S1"}, clause="IBC 1006.2.1"), variable="exit separation"),
            dict(issue({"spaceName": "S1"}, clause="IBC 1006.2.1"), variable="exit separation"),
        ]})
        records = issue_import.detect(model, {}, "k7", issues_dir=tmp)
        check("two variables of one clause on one room stay two records; an exact duplicate is dropped",
              len(records) == 2 and len({r["id"] for r in records}) == 2, [r["id"] for r in records])


def synthetic_neighbourhood_checks():
    """Fix pass F4: neighbourhoods and clusters on the synthetic two-room model
    of verify_space_relations (rooms A | B, shared wall W1 with door D1, long
    wall W2 with window Wi in front of B), with no papers' files needed."""
    sys.path.insert(0, str(REPO_ROOT / "scripts"))
    from verify_space_relations import synthetic_model
    model, g = synthetic_model(with_boundaries=False)
    names = {v: k for k, v in g.items()}
    with tempfile.TemporaryDirectory() as tmp:
        write_issues(tmp, "syn", {"schema": 1, "source": "t", "issues": [
            issue({"spaceName": "A"}), issue({"spaceName": "B"}, clause="IBC 1207.3")]})
        records = issue_import.detect(model, {}, "syn", issues_dir=tmp)
    issues = {names[r["members"][0]["guid"]]: r for r in records if r["type"] == "imported_issue"}
    roles = {room: sorted((m["role"], names.get(m["guid"], "?")) for m in r["members"][1:] if m["role"] != "adjacent")
             for room, r in issues.items()}
    check("synthetic: A's neighbourhood is W1, W2 and its door; B's adds the window in front of it",
          roles == {"A": [("bounding", "W1"), ("bounding", "W2"), ("hosted", "D1")],
                    "B": [("bounding", "W1"), ("bounding", "W2"), ("hosted", "D1"), ("hosted", "Wi")]}, roles)
    clusters = [r for r in records if r["type"] == "issue_cluster"]
    check("synthetic: A and B form one cluster sharing W1 and W2",
          len(clusters) == 1 and sorted(names[m["guid"]] for m in clusters[0]["members"]) == ["W1", "W2"]
          and sorted(clusters[0]["evidence"]["metrics"]["issueIds"]) == sorted(r["id"] for r in issues.values()),
          [(c["label"], c["evidence"]["metrics"]) for c in clusters])


def model_checks():
    if not (A0.exists() and P2.exists() and FIXTURES.exists()):
        print("  [skip] papers' models or fixtures not present (notes/pp/, local only)")
        return
    a0 = ifcopenshell.open(str(A0))
    records = issue_import.detect(a0, {}, A0_KEY, issues_dir=FIXTURES)
    issue_records = [r for r in records if r["type"] == "imported_issue"]
    check("a0: 3 negative issue records", len(issue_records) == 3
          and all(r["polarity"] == "negative" for r in issue_records), len(issue_records))
    issues = [r for r in records if r["type"] == "imported_issue"]
    check("a0: each issue's first member is its room, role 'issue'",
          all(r["members"][0]["role"] == "issue" and r["members"][0]["ifcClass"] == "IfcSpace" for r in issues))
    r013 = next(r for r in issues if r["evidence"]["metrics"]["target"] == {"revitId": "2647976"})
    hosted = [m for m in r013["members"] if m["role"] == "hosted"]
    check("a0: room 013's issue lists exactly its one door as hosted (not every door of its walls)",
          [m["ifcClass"] for m in hosted] == ["IfcDoor"], [m["ifcClass"] for m in hosted])
    m013 = r013["evidence"]["metrics"]
    check("a0: neighbourhood counts match the members",
          all(m013[f"{role}Count"] == sum(1 for m in r013["members"] if m["role"] == role)
              for role in ("bounding", "hosted", "adjacent")),
          {k: m013[k] for k in ("boundingCount", "hostedCount", "adjacentCount")})
    check("a0: no GUID appears twice in one record",
          all(len({m["guid"] for m in r["members"]}) == len(r["members"]) for r in records))
    again = issue_import.detect(a0, {}, A0_KEY, issues_dir=FIXTURES)
    check("a0: ids stable over two runs", [r["id"] for r in records] == [r["id"] for r in again])
    room013 = [r for r in issue_records if r["evidence"]["metrics"]["target"] == {"revitId": "2647976"}]
    check("a0: room 013 carries exits actual 1, required 2",
          len(room013) == 1 and room013[0]["evidence"]["metrics"]["actual"] == 1
          and room013[0]["evidence"]["metrics"]["required"] == 2, room013[0]["label"] if room013 else None)

    doors = [d for d in a0.by_type("IfcDoor") if d.Tag]
    windows = [w for w in a0.by_type("IfcWindow") if w.Tag]
    check("a0: every door and window resolves by its Revit ID",
          all(issue_import.resolve_target(a0, {"revitId": e.Tag}) == e for e in doors + windows),
          f"{sum(issue_import.resolve_target(a0, {'revitId': e.Tag}) == e for e in doors + windows)}"
          f" of {len(doors) + len(windows)}")

    p2 = ifcopenshell.open(str(P2))
    records = issue_import.detect(p2, {}, P2_KEY, issues_dir=FIXTURES)
    issues = [r for r in records if r["type"] == "imported_issue"]
    targets = sorted(r["evidence"]["metrics"]["target"]["spaceName"] for r in issues)
    check("p2: 4 issue records for CRD2, CRD6, CRD9, ECO12", targets == ["CRD2", "CRD6", "CRD9", "ECO12"], targets)
    tag = {w.GlobalId: w.Tag for w in p2.by_type("IfcWall")}
    crd2 = next(r for r in issues if r["evidence"]["metrics"]["target"] == {"spaceName": "CRD2"})
    bounding = {tag[m["guid"]] for m in crd2["members"] if m["role"] == "bounding"}
    check("p2: CRD2's bounding walls are 3151200, 3151208, 3381406", bounding == {"3151200", "3151208", "3381406"},
          sorted(bounding))
    crd2_adjacent = sorted(p2.by_guid(m["guid"]).Name for m in crd2["members"] if m["role"] == "adjacent")
    check("p2: CRD2's adjacent rooms are the rooms behind its 5 doors",
          crd2_adjacent == ["CRD1", "ECO11", "ECO12", "PSR1", "PSR2"], crd2_adjacent)
    crd2_hosted = [m for m in crd2["members"] if m["role"] == "hosted"]
    check("p2: CRD2's hosted members are its 5 doors, none of the west wall's windows",
          [m["ifcClass"] for m in crd2_hosted] == ["IfcDoor"] * 5, [m["ifcClass"] for m in crd2_hosted])
    clusters = [r for r in records if r["type"] == "issue_cluster"]
    eco12 = next(r for r in issues if r["evidence"]["metrics"]["target"] == {"spaceName": "ECO12"})
    joint = [c for c in clusters if {crd2["id"], eco12["id"]} <= set(c["evidence"]["metrics"]["issueIds"])]
    check("p2: CRD2 and ECO12 form one issue_cluster via wall 3151200",
          len(joint) == 1 and joint[0]["polarity"] == "positive"
          and {tag[m["guid"]] for m in joint[0]["members"]} == {"3151200"}
          and all(m["role"] == "bounding" for m in joint[0]["members"]),
          [(c["label"], c["evidence"]["metrics"]["issueIds"]) for c in clusters])


def main():
    synthetic_checks()
    synthetic_neighbourhood_checks()
    model_checks()
    for name, ok, detail in RESULTS:
        print(f"  [{'PASS' if ok else 'FAIL'}] {name}" + (f" - {detail}" if detail != "" else ""))
    passed = sum(ok for _, ok, _ in RESULTS)
    print(f"\n{passed}/{len(RESULTS)} checks passed")
    sys.exit(0 if passed == len(RESULTS) else 1)


if __name__ == "__main__":
    main()
