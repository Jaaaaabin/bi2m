"""Build the checklist audit for model 0002 from its door and stair geometry."""
from collections import defaultdict
from hashlib import sha256
import json
import re

import ifcopenshell
import ifcopenshell.geom
from ifcopenshell.util.element import get_aggregate, get_psets, get_type
import numpy as np

from check_ifc_0001 import (
    ROOT, check, check_door_opening, check_internal_opening_height, element_record,
    horizontal_faces, mm, stride_status, triangles, vertical_distances,
)

MODEL = "0002"
KEY = "7f1323ec04b84cce"
RESIDENTIAL_DOOR_CHECKS = ("D02", "D03a", "D03b", "D03c", "D03d", "D03e", "D07b")
DOOR_NAME = re.compile(r"tür|tuer|\bdoor\b", re.I)


def bounds(mesh):
    vertices = mesh.reshape(-1, 3)
    return vertices.min(axis=0), vertices.max(axis=0)


def audit_door(door, world, local, rooms, surrounding):
    host = get_aggregate(door)
    facade = host and host.is_a("IfcCurtainWall")
    geometry = triangles(world, door)
    lower, upper = bounds(geometry)
    room_names = "、".join(room.LongName or room.Name for room in rooms)
    room_evidence = f"空间图推导邻接为 {room_names}。" if room_names else "未找到可确认的门侧空间。"
    role = "幕墙外门候选" if facade else "办公区内部双扇门"
    checks = [
        check(cid, "na", role, "模型内已命名空间均为办公室。" + room_evidence,
              "本项针对住宅门或住宅走廊。", rooms)
        for cid in RESIDENTIAL_DOOR_CHECKS
    ]
    if facade:
        host_external = get_psets(host).get("Pset_CurtainWallCommon", {}).get("IsExternal")
        own_external = get_psets(door).get("Pset_DoorCommon", {}).get("IsExternal")
        width, height = mm(max((upper - lower)[:2])), mm(upper[2] - lower[2])
        evidence = (
            f"外立面门 {door.Name} 由 IfcRelAggregates 挂在幕墙 #{host.id()} 下。"
            f"门的 IsExternal 为 {str(own_external).lower()}，宿主为 {str(host_external).lower()}。{room_evidence}"
        )
        checks.extend((
            check_internal_opening_height(role, False, False, None, None, surrounding),
            check("D05", "na", role, "幕墙门未关联独立的结构门洞。", "本项检查墙体门洞模数。", surrounding),
            check("D09", "unknown", role, evidence,
                  f"构件外包宽高 {width} × {height} mm。公众使用情况、门框内宽、室外连续无台阶路线和门前活动区待确认。",
                  (*rooms, *surrounding), (("构件外包宽 (mm)", width), ("构件外包高 (mm)", height))),
        ))
        return checks, {"构件外包宽 × 高": f"{width} × {height} mm", "结构门洞宽 × 高": "不适用"}

    opening, = [rel.RelatingOpeningElement for rel in door.FillsVoids]
    wall, = [rel.RelatingBuildingElement for rel in opening.VoidsElements]
    opening_low, opening_high = bounds(triangles(local, opening))
    width, height = mm(max((opening_high - opening_low)[:2])), mm(opening_high[2] - opening_low[2])
    frame = re.search(r"\bDL\s*-\s*(\d+)\s*x\s*(\d+)", door.Name or "")
    frame_width, declared_height = map(int, frame.groups()) if frame else (None, None)
    door_mesh = triangles(local, door)
    extent = np.ptp(door_mesh.reshape(-1, 3), axis=0)
    flat, _ = horizontal_faces(door_mesh)
    floor = flat[:, 0, 2].min()
    heads = flat[np.isclose(np.ptp(flat[:, :, 0], axis=1), frame_width / 1000, atol=.001)
                 & np.isclose(flat[:, 0, 2] - floor, declared_height / 1000, atol=.001)] if frame else []
    clear_height = mm(heads[0, 0, 2] - floor) if len(heads) else None
    checks.extend((
        check_internal_opening_height(role, False, True, opening, height, (wall,)),
        check_door_opening(door, opening, width, height, (wall,)),
        check("D09", "na", role, room_evidence, "本项针对公众可用的无障碍入口。", rooms),
    ))
    return checks, {
        "结构门洞宽 × 高": f"{width} × {height} mm",
        "门框内宽": f"{frame_width} mm" if len(heads) else "待核实",
        "门框处净开口高度": f"{clear_height} mm" if clear_height is not None else "待核实",
        "构件外包宽 × 高": f"{mm(extent[0])} × {mm(extent[2])} mm",
    }


def audit_stair(stair, flight, rails, world, surroundings):
    mesh = triangles(world, flight)
    low, high = bounds(mesh)
    props = get_psets(flight)["Pset_StairFlightCommon"]
    count = int(props["NumberOfRiser"])
    rise, going = mm(props["RiserHeight"]), mm(props["TreadLength"])
    height = mm(high[2] - low[2])
    width = mm(min((high - low)[:2]))
    stride = 2 * rise + going
    flat, normals = horizontal_faces(mesh)
    tops = flat[(normals > 0) & np.isclose((flat[:, 0, 2] - low[2]) / (rise / 1000),
                                        np.round((flat[:, 0, 2] - low[2]) / (rise / 1000)), atol=.01)]
    samples = tops.mean(axis=1)
    hits = []
    for element, obstacle in surroundings:
        for point in samples:
            distances = vertical_distances(point, obstacle)
            if len(distances):
                hits.append((mm(distances.min()), element))
    shortest = min(hits, key=lambda hit: hit[0], default=None)
    overhead = tuple(element for element, _ in surroundings)
    headroom = (
        f"采样最小净距 {shortest[0]} mm。需复核该点的通行位置及楼板交界。"
        if shortest and shortest[0] < 2000 else "采样点上方 2000 mm 内未命中候选障碍。整个通行带的最小净高仍待核实。"
    )
    role = "办公建筑室内直梯，必要性待确认"
    evidence = (
        f"IfcStair 聚合到梯段 #{flight.id()}。属性为 {count} 级、踏高 {rise} mm、进深 {going} mm，"
        f"几何总升高 {height} mm。现有空间关系不足以确认其必要疏散角色。"
    )
    checks = [
        check("S02d", "conditional", role, evidence,
              f"若按必要楼梯第 4 行，踏高 {rise} mm 超出 190 mm，进深 {going} mm 小于 260 mm。有效净宽及短踏步前缘构造待核实。", (*rails, *overhead)),
        check("S02e", "conditional", role, evidence,
              f"若确认为附加楼梯，踏高 {rise} mm、进深 {going} mm 在表列范围内。有效净宽及短踏步前缘构造待核实。", rails),
        check("S04a", stride_status([stride]), "室内直行梯段", evidence,
              f"按踏步尺寸计算 2r + t = {stride} mm，"
              f"{'落在' if 590 <= stride <= 650 else '超出'} 590–650 mm。",
              measurements=(("直行踏步 2r + t (mm)", [stride]),)),
        check("S04b", "na", "室内楼梯", "IfcStair 的 IsExternal 为 false。", "本项针对室外楼梯。"),
        check("S05a", "conditional", role, evidence,
              f"若按必要楼梯核对，模型记录的 {count} 级在 3–18 级参考范围内。", rails),
        check("S05b", "conditional", role, evidence,
              f"若属必要楼梯，{height} mm 的建模梯段升高触发 2750 mm 的平台条件。模型只有一个连续梯段，未见聚合的中间平台。另建平台和净宽待核实。", overhead),
        check("S05c", "unknown", "平台待确认", "楼梯聚合中未找到独立的中间平台。",
              "需先定位平台并确认行走方向，再检查平台长度。", overhead),
        check("S06a", "unknown", "梯段上方净空", f"在 {len(samples)} 个踏面采样点向上检查邻近楼板、梁、屋面和饰面。", headroom, overhead),
        check("S06b", "unknown", "梯段扶手", f"IFC 聚合关系记录了 {len(rails)} 段栏杆。{evidence}",
              "该梯段不属于免设情形。栏杆上的可抓握扶手及其相对踏步前缘高度待核实。", rails),
    ]
    return checks, {
        "梯段数量": "1",
        "踏步数（逐梯段）": f"{count} 级（IFC）",
        "踏步高度（逐梯段）": f"{rise} mm（IFC 标称）",
        "踏步进深（逐梯段）": f"{going} mm（IFC 标称）",
        "梯段几何宽（外包）": f"{width} mm",
        "梯段几何总升高": f"{height} mm",
        "IFC 聚合平台数": "0",
    }


def main():
    source = ROOT / f"data/model_ifc4_0001-0370/{MODEL}.ifc"
    assert sha256(source.read_bytes()).hexdigest()[:16] == KEY
    model = ifcopenshell.open(str(source))
    graph = json.loads((ROOT / f"runs/graphs/ifc4_{MODEL}.json").read_text())
    local = ifcopenshell.geom.settings()
    world = ifcopenshell.geom.settings()
    world.set("use-world-coords", True)
    adjacent = defaultdict(list)
    for edge in graph["edges"]:
        if edge["p"] == "opensTo":
            adjacent[edge["s"]].append(model.by_guid(edge["o"]))
    # Check alternate representations too. In 0002 the curtain-wall plates are
    # fixed glazing, and the only doors in those assemblies are already IfcDoor.
    alternate = [element for entity in ("IfcPlate", "IfcBuildingElementProxy", "IfcMember")
                 for element in model.by_type(entity) if element.Representation
                 and DOOR_NAME.search(" ".join((element.Name or "", (get_type(element).Name or "") if get_type(element) else "")))]
    if alternate:
        raise ValueError(f"Review alternative door candidates: {alternate}")
    obstacles = []
    for entity in ("IfcSlab", "IfcBeam", "IfcRoof", "IfcCovering"):
        for element in model.by_type(entity):
            if element.Representation:
                mesh = triangles(world, element)
                if len(mesh):
                    obstacles.append((element, mesh, *bounds(mesh)))
    elements = []
    for number, door in enumerate(sorted(model.by_type("IfcDoor"), key=lambda element: element.id()), 1):
        host = get_aggregate(door)
        neighbors = []
        if host and host.is_a("IfcCurtainWall"):
            low, high = bounds(triangles(world, door))
            for relation in host.IsDecomposedBy:
                for part in relation.RelatedObjects:
                    if part != door and part.Representation:
                        mesh = triangles(world, part)
                        if not len(mesh):
                            continue
                        a, b = bounds(mesh)
                        if np.linalg.norm(np.maximum(np.maximum(low - b, a - high), 0)) <= .06:
                            neighbors.append(part)
        checks, parameters = audit_door(door, world, local, adjacent[door.GlobalId], neighbors)
        label = f"门 {number:02d}" + (" · 幕墙门" if host and host.is_a("IfcCurtainWall") else "")
        elements.append(element_record(door, label, checks, parameters))
    for number, stair in enumerate(sorted(model.by_type("IfcStair"), key=lambda element: element.id()), 1):
        parts = [element for relation in stair.IsDecomposedBy for element in relation.RelatedObjects]
        flight, = [part for part in parts if part.is_a("IfcStairFlight")]
        rails = [part for part in parts if part.is_a("IfcRailing")]
        low, high = bounds(triangles(world, flight))
        nearby = [(e, mesh) for e, mesh, a, b in obstacles
                  if np.all(a[:2] < high[:2]) and np.all(b[:2] > low[:2]) and low[2] + .3 < b[2] and a[2] < high[2] + 2]
        checks, parameters = audit_stair(stair, flight, rails, world, nearby)
        elements.append(dict(element_record(stair, f"楼梯 {number:02d}", checks, parameters),
                             geometryGuids=[flight.GlobalId]))
    cards = json.loads((ROOT / "site/checklist.json").read_text())
    definitions = {card["id"]: dict(title=card["title"][0], basis=card["basis"][0], sources=card["sources"]) for card in cards}
    output = ROOT / f"viewer/public/res/checks/{MODEL}.json"
    assert len(elements) == 9 and {c["id"] for e in elements for c in e["checks"]} == definitions.keys()
    output.write_text(json.dumps(dict(model=source.name, fileKey=KEY, elements=elements, checks=definitions), ensure_ascii=False, indent=2) + "\n")
    print(f"{len(elements)} elements, {sum(len(e['checks']) for e in elements)} check results in {output.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
