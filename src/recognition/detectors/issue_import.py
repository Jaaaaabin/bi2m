"""Imported compliance issues - one negative record per issue an external
checker reported for this model (2026-11-19, the papers round: notes/pp/
VIS_PLAN.md decision c1).

bi2m does not judge building-code clauses itself here. A checker (Solibri,
a Dynamo script, a hand-picked dev fixture) writes one JSON file per model,
named by the model's content key, into BI2M_ISSUES_DIR:

    {"schema": 1, "source": "<who checked>",
     "issues": [{"clause": "IBC 1020.2", "variable": "corridor width",
                 "required": 1.12 | null, "actual": 0.918, "unit": "m",
                 "target": {"revitId": "2647976"} | {"spaceName": "CRD2"}
                           | {"guid": "<IfcGloballyUniqueId>"}}]}

`target` is joined to the model: `guid` by GlobalId; `revitId` by an
element's `Tag` (Revit writes its ElementId there) or, for a room, by the
`Tag` of the IfcSpaceType the space is typed by (Revit gives every room its
own type; checked on the papers' a0.ifc: 'Conference Room 013:2647976');
`spaceName` by `IfcSpace.Name`, and only when exactly one space has it.
An issue whose target does not resolve is skipped and named on stderr; the
others still become records. No file for the model means no records; a file
that is not JSON or not schema 1 raises ValueError naming the path.

Record: type `imported_issue`, polarity negative, the target as the one
member with role `issue`, metrics {clause, variable, required, actual, unit,
source, target}. The id is content key + clause + variable + target GUID, so
the same issue keeps its verdict across re-imports. A file whose entries are
not objects with a `target` object raises ValueError naming the path; a
`guid` that is not a 22-character string or names no IfcProduct is skipped.

Neighbourhood (the papers' "issue association"): when the target is a room,
the record also lists the walls bounding it (role `bounding`), the doors and
windows that reach it (`hosted`, space_relations.space_fillings) and the rooms
it shares a door with
(`adjacent`), from space_relations.py, with their counts in the metrics.
Issues whose rooms share a bounding wall form an `issue_cluster` (positive):
one record per connected group of at least two issues, its members the walls
they share, `metrics.issueIds` the issues. A wall move that fixes one issue of
a cluster changes the others.
"""

import json
import re
import sys
from pathlib import Path

import ifcopenshell.util.element

from local_env import env_path

from ..intent import make_intent, make_member
from ..space_relations import rooms_sharing_doors, space_fillings, space_walls

CATEGORY = "issue_import"
SCHEMA = 1
REPO_ROOT = Path(__file__).resolve().parents[3]


def issues_folder(issues_dir=None):
    """The folder holding <content key>.json issue files, or None."""
    folder = Path(issues_dir) if issues_dir is not None else env_path("BI2M_ISSUES_DIR")
    if folder is None:
        return None
    return folder if folder.is_absolute() else REPO_ROOT / folder


def load_issues(path):
    """The parsed issue file, or ValueError naming the path."""
    try:
        doc = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as err:
        raise ValueError(f"{path}: not a readable issues file ({err})") from err
    if not isinstance(doc, dict) or doc.get("schema") != SCHEMA or not isinstance(doc.get("issues"), list):
        raise ValueError(f"{path}: expected {{'schema': {SCHEMA}, 'issues': [...]}}")
    for index, issue in enumerate(doc["issues"]):
        if not isinstance(issue, dict) or not isinstance(issue.get("target"), dict):
            raise ValueError(f"{path}: issue {index} is not an object with a 'target' object")
    return doc


def resolve_target(model, target):
    """The model entity an issue's target names, or None."""
    if not isinstance(target, dict):
        return None
    if target.get("guid") is not None:
        guid = target["guid"]
        # A number would be read as a STEP id (by_guid(12345) is #12345).
        if not isinstance(guid, str) or len(guid) != 22:
            return None
        try:
            entity = model.by_guid(guid)
        except RuntimeError:
            return None
        return entity if entity.is_a("IfcProduct") else None
    if target.get("revitId"):
        tag = str(target["revitId"])
        # Revit writes a door's or window's Tag on its IfcOpeningElement too,
        # and a ramp's or stair's on its flights: openings are skipped, and a
        # part yields to the element it is part of.
        hits = {e.GlobalId: e for e in model.by_type("IfcElement")
                if getattr(e, "Tag", None) == tag and not e.is_a("IfcFeatureElement")}
        parts = {g for g, e in hits.items()
                 if (whole := ifcopenshell.util.element.get_aggregate(e)) is not None and whole.GlobalId in hits}
        hits = {g: e for g, e in hits.items() if g not in parts}
        if not hits:
            for space in model.by_type("IfcSpace"):
                space_type = ifcopenshell.util.element.get_type(space)
                if space_type is not None and getattr(space_type, "Tag", None) == tag:
                    hits[space.GlobalId] = space
        return next(iter(hits.values())) if len(hits) == 1 else None
    if target.get("spaceName"):
        spaces = {s.GlobalId: s for s in model.by_type("IfcSpace") if s.Name == target["spaceName"]}
        return next(iter(spaces.values())) if len(spaces) == 1 else None
    return None


def _slug(text):
    return re.sub(r"[^A-Za-z0-9.]+", "_", str(text)).strip("_")


def _with_unit(value, unit):
    if value is None:
        return "—"
    return f"{value} {unit}".strip()


def _neighbourhood(model, space, walls_of, fillings_of, adjacent_of):
    """[(guid, role, class)] for a room's bounding walls, its own doors and
    windows (not every filling of those walls: a corridor wall carries every
    office door along it) and door-sharing rooms, each sorted by GUID, no
    GUID twice."""
    classes = {}
    walls = walls_of.get(space.GlobalId, [])
    for guid in walls:
        classes[guid] = model.by_guid(guid).is_a()
    hosted = fillings_of.get(space.GlobalId, [])
    adjacent = adjacent_of.get(space.GlobalId, [])
    seen = {space.GlobalId}
    out = []
    for role, items in (("bounding", [(g, classes[g]) for g in walls]),
                        ("hosted", hosted),
                        ("adjacent", [(g, "IfcSpace") for g in adjacent])):
        for guid, cls in items:
            if guid not in seen:
                seen.add(guid)
                out.append((guid, role, cls))
    return out


def _clusters(file_key, issues):
    """issue_cluster records: connected groups (>= 2) of issues sharing a
    bounding wall; members are the walls shared within the group."""
    walls_of = {r["id"]: {m["guid"]: m["ifcClass"] for m in r["members"] if m["role"] == "bounding"}
                for r in issues}
    parent = {i: i for i in walls_of}

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    ids = sorted(walls_of)
    for a_index, a in enumerate(ids):
        for b in ids[a_index + 1:]:
            if walls_of[a].keys() & walls_of[b].keys():
                parent[find(b)] = find(a)
    groups = {}
    for i in ids:
        groups.setdefault(find(i), []).append(i)
    records = []
    for group in groups.values():
        if len(group) < 2:
            continue
        shared = {}
        for a_index, a in enumerate(group):
            for b in group[a_index + 1:]:
                for guid in walls_of[a].keys() & walls_of[b].keys():
                    shared[guid] = walls_of[a][guid]
        wall_ids = sorted(shared)
        records.append(make_intent(
            intent_id=f"{file_key}-issuecluster-" + "-".join(wall_ids),
            intent_type="issue_cluster",
            label=f"Issue cluster: {len(group)} issues share {len(wall_ids)} wall{'s' if len(wall_ids) != 1 else ''}",
            members=[make_member(g, "bounding", shared[g]) for g in wall_ids],
            detector=CATEGORY,
            summary=(f"{len(group)} imported issues are bounded by the same wall(s): changing one "
                     f"of these walls affects all of them"),
            metrics={"issueIds": sorted(group), "sharedWallCount": len(wall_ids)},
        ))
    return records


def detect(model, extracted, file_key, issues_dir=None, graph=None):
    folder = issues_folder(issues_dir)
    if folder is None:
        return []
    path = folder / f"{file_key}.json"
    if not path.is_file():
        return []
    doc = load_issues(path)
    source = str(doc.get("source") or "")
    walls_of = space_walls(model)
    fillings_of = space_fillings(model)
    # Neighbours are the rooms behind the room's own doors, consistent with
    # `hosted`; `graph` stays accepted so the pipeline's shared door/room
    # graph signature is unchanged, but it is not needed here.
    adjacent_of = rooms_sharing_doors(fillings_of)

    records = {}
    for issue in doc["issues"]:
        entity = resolve_target(model, issue.get("target"))
        if entity is None:
            print(f"{CATEGORY}: {path.name}: target not found or ambiguous: {issue.get('target')}", file=sys.stderr)
            continue
        clause = str(issue.get("clause") or "")
        variable = str(issue.get("variable") or "")
        unit = str(issue.get("unit") or "")
        required, actual = issue.get("required"), issue.get("actual")
        # "Conference Room 013": LongName alone repeats across rooms of one kind.
        name = " ".join(x for x in (getattr(entity, "LongName", None), entity.Name) if x) or entity.GlobalId
        # The variable is part of the id: one clause can raise several issues
        # on one room (number of exits, exit separation); only an exact
        # duplicate (clause, variable, target) is dropped.
        intent_id = f"{file_key}-issue-{_slug(clause)}-{_slug(variable)}-{entity.GlobalId}"
        if intent_id in records:
            print(f"{CATEGORY}: {path.name}: duplicate issue {clause} / {variable} on {entity.GlobalId}, first kept",
                  file=sys.stderr)
            continue
        neighbours = (_neighbourhood(model, entity, walls_of, fillings_of, adjacent_of)
                      if entity.is_a("IfcSpace") else [])
        records[intent_id] = make_intent(
            intent_id=intent_id,
            intent_type="imported_issue",
            label=f"{clause}: {variable} ({name})",
            members=[make_member(entity.GlobalId, "issue", entity.is_a())]
            + [make_member(guid, role, cls) for guid, role, cls in neighbours],
            detector=CATEGORY,
            summary=(f"{variable} {_with_unit(actual, unit)}, required {_with_unit(required, unit)} "
                     f"({clause}; {source})"),
            rule=clause,
            metrics={"clause": clause, "variable": variable, "required": required, "actual": actual,
                     "unit": unit, "source": source, "target": issue.get("target"),
                     **{f"{role}Count": sum(1 for _, r, _ in neighbours if r == role)
                        for role in ("bounding", "hosted", "adjacent")}},
            polarity="negative",
        )
    issues = [records[k] for k in sorted(records)]
    return issues + _clusters(file_key, issues)
