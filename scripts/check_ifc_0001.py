"""Build the model-specific checklist fixture from IFC geometry and spatial evidence.

Run from the repository root with IfcOpenShell and NumPy installed:
    python scripts/check_ifc_0001.py
"""
from collections import defaultdict
from hashlib import sha256
import json
from pathlib import Path

import ifcopenshell
import ifcopenshell.geom
from ifcopenshell.util.element import get_aggregate, get_container, get_psets, get_type
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "data/model_ifc4_0001-0370/0001.ifc"
OUTPUT = ROOT / "viewer/public/res/checks/0001.json"
EXPECTED_KEY = "aead491da195f61a"
DOOR_PARAMETERS = (
    "构件名称", "门框内宽", "门框处净开口高度", "结构门洞宽 × 高", "构件外包宽 × 高",
)
STAIR_PARAMETERS = (
    "构件名称", "梯段数量", "踏步数（逐梯段）", "踏步高度（逐梯段）", "踏步进深（逐梯段）",
    "梯段几何宽（外包）", "梯段几何总升高", "连接楼层", "楼层标高差（逐层）", "IFC 聚合平台数",
)
PREFERRED_DOUBLE_OPENINGS = {(1750, 2000), (2000, 2000)}
PREFERRED_OPENINGS = {
    (875, 1875),
    (625, 2000), (750, 2000), (875, 2000), (1000, 2000),
    (750, 2125), (875, 2125), (1000, 2125), (1125, 2125),
} | PREFERRED_DOUBLE_OPENINGS


def triangles(settings, element):
    shape = ifcopenshell.geom.create_shape(settings, element)
    vertices = np.asarray(shape.geometry.verts).reshape(-1, 3)
    return vertices[np.asarray(shape.geometry.faces).reshape(-1, 3)]


def horizontal_faces(mesh):
    normals = np.cross(mesh[:, 1] - mesh[:, 0], mesh[:, 2] - mesh[:, 0])
    flat = (np.ptp(mesh[:, :, 2], axis=1) < 1e-6) & (np.abs(normals[:, 2]) > 1e-8)
    return mesh[flat], normals[flat, 2]


def mm(metres):
    return int(round(float(metres) * 1000))


def check(card_id, status, role, evidence, result, context=(), measurements=()):
    return dict(
        id=card_id, status=status, role=role, evidence=evidence, result=result,
        context=list(dict.fromkeys(element.GlobalId for element in context)),
        measurements=dict(measurements),
    )


def element_record(element, label, checks, parameters):
    storey = get_container(element)
    fields = STAIR_PARAMETERS if element.is_a("IfcStair") else DOOR_PARAMETERS
    values = {"构件名称": element.Name, **parameters}
    if extra := values.keys() - set(fields):
        raise ValueError(f"Unexpected parameters on #{element.id()}: {sorted(extra)}")
    return dict(
        guid=element.GlobalId, step=element.id(), ifcClass=element.is_a(),
        label=label, storey=storey.Name if storey else None,
        parameters={field: values.get(field) or "待核实" for field in fields}, checks=checks,
    )


def check_internal_opening_height(role, residential, interior, opening, height, context=()):
    if interior is False:
        return check("D04a", "na", role, "现有证据支持对外门。", "本项检查室内门洞。", context)
    if residential is False:
        return check("D04a", "na", role, "现有空间用途支持非住宅。",
                     "本实验把 p.113 的 2100 mm 基准用于住宅室内门洞。", context)
    if opening is None or height is None:
        return check("D04a", "unknown", role, "未找到可量测的关联墙体门洞。",
                     "需确认结构门洞的上下边界后再核对 2100 mm。", context)
    evidence = (f"IFC 关联结构门洞 #{opening.id()}。沿竖直方向量取门洞几何上下边界。"
                "p.114 图 7 的 clear opening height 标到墙体洞口上缘。")
    status = "pass" if height >= 2100 else "fail"
    result = f"门洞高 {height} mm，{'达到' if status == 'pass' else '低于'} 2100 mm。"
    if residential is None or interior is None:
        status = "conditional"
        result = "若确认为住宅室内门，" + result
    return check("D04a", status, role, evidence, result, context, (("结构门洞高 (mm)", height),))


def check_door_opening(door, opening, width, height, context):
    """Check the Neufert Fig. 1 sizes, German module, and study leaf guidance."""
    size = (width, height)
    status = "pass"
    if size in PREFERRED_OPENINGS:
        result = "门洞尺寸属于图 1 的 11 个优选组合。"
    else:
        width_aligned, height_aligned = width % 125 == 0, height % 125 == 0
        status = "pass" if width_aligned and height_aligned else "fail"
        result = (f"门洞尺寸超出图 1 的优选组合。按特殊尺寸核对，宽{'已' if width_aligned else '未'}对齐 "
                  f"125 mm 模数，高{'已' if height_aligned else '未'}对齐。")
    evidence = f"IFC 关联结构门洞 #{opening.id()}，几何宽高 {width} × {height} mm。"
    if size in PREFERRED_DOUBLE_OPENINGS or width > 1750:
        if size in PREFERRED_DOUBLE_OPENINGS:
            result += "本项按图 1 核对该组合是否采用双扇门。"
        else:
            result += "门洞宽度超过 1750 mm，本项核对是否采用双扇门。"
        operation = door.OperationType
        if operation in (None, "NOTDEFINED"):
            operation = getattr(get_type(door), "OperationType", None)
        if operation and operation != "NOTDEFINED":
            evidence += f" IFC 门开启类型为 {operation}。"
        if operation and operation.startswith("DOUBLE_DOOR_"):
            result += "IFC 类型为双扇门。"
        elif operation and operation.startswith(("SINGLE_SWING_", "DOUBLE_SWING_")):
            status = "fail"
            result += "IFC 类型为单扇门，未达到双扇条件。"
        else:
            if status == "pass":
                status = "unknown"
            result += "现有 IFC 开启类型未能确认门扇数量。"
    return check("D05", status, "墙体上的结构门洞", evidence, result, context,
                 (("结构门洞宽 (mm)", width), ("结构门洞高 (mm)", height)))


def stride_status(values, *, complete=True):
    if any(not 590 <= value <= 650 for value in values):
        return "fail"
    return "pass" if values and complete else "unknown"


def audit_door(door, local, world, spaces):
    opening, = [rel.RelatingOpeningElement for rel in door.FillsVoids]
    wall, = [rel.RelatingBuildingElement for rel in opening.VoidsElements]
    opening_mesh = triangles(world, opening).reshape(-1, 3)
    dimensions = np.ptp(opening_mesh, axis=0)
    width, height = mm(max(dimensions[:2])), mm(dimensions[2])
    # The bottom of the structural aperture and door body coincide in this export.
    # Locate the downward-facing head jamb, spanning the inner width of the frame.
    door_mesh = triangles(local, door)
    flat, _ = horizontal_faces(door_mesh)
    clear_height = None
    frame_width = None
    extent = np.ptp(door_mesh.reshape(-1, 3), axis=0)
    door_bottom = door_mesh[:, :, 2].min()
    psets = get_psets(door)
    lining = psets.get(None, {}).get("LiningThickness")
    heads = (
        flat[np.isclose(flat[:, 0, 2], door_bottom + extent[2] - lining, atol=.001)
             & np.isclose(np.ptp(flat[:, :, 0], axis=1), extent[0] - 2 * lining, atol=.002)]
        if lining else []
    )
    if len(heads):
        frame_width = mm(np.ptp(heads[:, :, 0]))
        body_bottom = triangles(world, door)[:, :, 2].min()
        if abs(body_bottom - opening_mesh[:, 2].min()) < .002:
            clear_height = mm(heads[:, 0, 2].min() - door_bottom)

    space_names = "、".join(s.LongName or s.Name for s in spaces)
    adjacency = f"缓存空间图推导邻接为 {space_names}。" if spaces else "空间图未找到相邻房间。"
    internal = psets.get("Pset_DoorCommon", {}).get("IsExternal") is False
    role = "办公建筑室内门" if internal else "办公建筑门"
    checks = [
        check(cid, "na", role, f"模型的命名空间为办公、会议、走廊与接待等用途。{adjacency}",
              "本项针对住宅门或住宅走廊。", spaces)
        for cid in ("D02", "D03a", "D03b", "D03c", "D03d", "D03e", "D07b")
    ]
    checks.append(check_internal_opening_height(role, False, True if internal else None, opening, height, (wall,)))
    checks.append(check_door_opening(door, opening, width, height, (wall,)))
    # Reception adjacency is a candidate hint, not a visitor entrance designation.
    near_reception = any("empfang" in (s.LongName or s.Name or "").lower() for s in spaces)
    entry_unknown = near_reception or not internal or len(spaces) < 2
    checks.append(check(
        "D09", "unknown" if entry_unknown else "na",
        "访客入口角色待确认" if entry_unknown else role,
        f"IFC 外门属性为 {'false' if internal else '未确认为室内'}。{adjacency}",
        "尚未确认门是否位于室外至公共接待区的入口路径。"
        if entry_unknown else "门标为室内门，且关联到多个室内空间，本项针对访客无障碍入口。",
        (*spaces, wall),
    ))
    parameters = {
        "结构门洞宽 × 高": f"{width} × {height} mm",
        "门框内宽": f"{frame_width} mm" if frame_width is not None else "待核实",
        "门框处净开口高度": f"{clear_height} mm" if clear_height is not None else "待核实",
        "构件外包宽 × 高": f"{mm(extent[0])} × {mm(extent[2])} mm",
    }
    return checks, parameters


def audit_curtain_wall_door(plate, wall, world, candidates):
    vertices = triangles(world, plate).reshape(-1, 3)
    low, high = vertices.min(axis=0), vertices.max(axis=0)
    width = mm(max((high - low)[:2]))
    height = mm(high[2] - low[2])
    mid_height = (low[2] + high[2]) / 2
    rooms = []
    for element, lower, upper in candidates:
        if element.is_a("IfcSpace") and lower[2] <= mid_height <= upper[2]:
            gap = np.maximum(np.maximum(low[:2] - upper[:2], lower[:2] - high[:2]), 0)
            distance = np.linalg.norm(gap)
            if distance <= .5:
                rooms.append((element, mm(distance)))
    nearby = []
    for relation in wall.IsDecomposedBy:
        for part in relation.RelatedObjects:
            if part == plate or not part.is_a("IfcMember") or not part.Representation:
                continue
            mesh = triangles(world, part).reshape(-1, 3)
            if not len(mesh):
                continue
            gap = np.maximum(np.maximum(low - mesh.max(axis=0), mesh.min(axis=0) - high), 0)
            if np.linalg.norm(gap) <= .025:
                nearby.append(part)
    room_text = "、".join(f"{room.LongName or room.Name}（约 {gap} mm）" for room, gap in rooms)
    context = (*nearby, *(room for room, _ in rooms))
    role = "外立面双扇玻璃门候选"
    evidence = (
        f"名称 {plate.Name}，经 IfcRelAggregates 归属幕墙 {wall.Name}，几何位于外立面。"
        f"相近室内空间为 {room_text or '未找到'}。"
        "幕墙的 IsExternal 填为 false，访客路线和门的入口角色需要结合平面核实。"
    )
    checks = [
        check(cid, "na", role, evidence, "本项针对住宅门或住宅走廊。", context)
        for cid in ("D02", "D03a", "D03b", "D03c", "D03d", "D03e", "D07b")
    ]
    checks.extend((
        check_internal_opening_height(role, False, False, None, None, context),
        check("D05", "na", role, "玻璃门以幕墙板建模，没有关联独立的墙体门洞。",
              "本项检查结构门洞的标称尺寸。", nearby),
        check("D09", "unknown", role, evidence,
              f"玻璃门构件外包尺寸为 {width} × {height} mm。"
              "访客入口角色、门框内宽、无台阶路线和门前活动空间待核实。",
              context, (("构件外包宽 (mm)", width), ("构件外包高 (mm)", height))),
    ))
    parameters = {
        "构件外包宽 × 高": f"{width} × {height} mm",
        "结构门洞宽 × 高": "不适用",
    }
    return checks, parameters


def vertical_distances(point, mesh):
    """Distances from a point to triangle hits on a vertical ray."""
    a, b, c = mesh[:, 0], mesh[:, 1], mesh[:, 2]
    ab, ac, ap = b - a, c - a, point - a
    det = ab[:, 0] * ac[:, 1] - ab[:, 1] * ac[:, 0]
    valid = np.abs(det) > 1e-10
    ab, ac, ap, a, det = ab[valid], ac[valid], ap[valid], a[valid], det[valid]
    u = (ap[:, 0] * ac[:, 1] - ap[:, 1] * ac[:, 0]) / det
    v = (ab[:, 0] * ap[:, 1] - ab[:, 1] * ap[:, 0]) / det
    inside = (u >= 0) & (v >= 0) & (u + v <= 1)
    distance = a[:, 2] + u * ab[:, 2] + v * ac[:, 2] - point[2]
    return distance[inside & (distance > .005)]


def audit_stair(stair, world, levels, rooms, nearby):
    mesh = triangles(world, stair)
    flat, normals = horizontal_faces(mesh)
    tops = flat[normals > 0]
    groups = defaultdict(list)
    for face in tops:
        groups[mm(face[0, 2])].append(face)
    surfaces = [(z, np.asarray(faces)) for z, faces in sorted(groups.items())]
    heights = np.diff([z for z, _ in surfaces])
    rises = sorted(set(int(h) for h in heights))
    # This mesh has 20 tread tops, including several winders. Adjacent
    # rectangular tops with matching width share one clear run direction.
    depths = []
    for (z1, a), (z2, b) in zip(surfaces, surfaces[1:]):
        av, bv = a.reshape(-1, 3), b.reshape(-1, 3)
        widths = np.ptp(av[:, :2], axis=0)
        depth_axis = int(np.argmin(widths))
        if len(a) == len(b) == 2 and np.allclose(widths, np.ptp(bv[:, :2], axis=0), atol=.001):
            delta = np.abs(av.mean(axis=0)[:2] - bv.mean(axis=0)[:2])
            if delta[1 - depth_axis] < .001 and abs(delta[depth_axis] - widths[depth_axis]) < .001:
                depths.append((z2 - z1, mm(delta[depth_axis])))
    heights_text = "、".join(str(h) for h in rises)
    straight_depths = sorted({t for _, t in depths})
    level_names = " → ".join(level.Name for level in levels)
    level_gap = mm(max(level.Elevation for level in levels) - min(level.Elevation for level in levels))
    route = f"空间图推导楼梯连接 {level_names}，层高 {level_gap} mm。模型未给出完整通往室外的路线。"
    if rooms:
        route += "邻近候选空间为 " + "、".join(room.LongName or room.Name for room in rooms) + "。"
    role = "办公楼室内楼梯，必要性待确认"
    context = (*rooms, *nearby)
    tread_evidence = f"一体式楼梯网格提取到 {len(surfaces)} 个踏面顶标高，相邻踏面高差 {heights_text} mm，含转弯踏步。"
    examples = "、".join(f"{r}/{t}" for r, t in sorted(set(depths)))
    stride_values = sorted(set(2 * r + t for r, t in depths))
    samples = tops.mean(axis=1)
    hits = []
    for obstacle in nearby:
        mesh = triangles(world, obstacle)
        for point in samples:
            distances = vertical_distances(point, mesh)
            if len(distances):
                hits.append((mm(distances.min()), obstacle))
    short = sorted((height for height, _ in hits if height < 2000))
    overhead_result = (
        f"抽测最小竖向距离 {short[0]} mm。需复核该点是否位于实际通行带。"
        if short else "已抽测点在上方 2000 mm 内未与候选构件相交。通行带边缘和起止平台未完成全范围测量。"
    )
    checks = [
        check(
            "S02d", "conditional", role, route + tread_evidence,
            f"若适用第 4 行，已测踏面间高差 {heights_text} mm 在 140–190 mm 内。"
            f"可测直行段踏步高/进深为 {examples} mm，进深低于 260 mm。"
            "转弯踏步的行走线进深、梯段有效净宽和起止处高差待核实。",
            context, (("踏面间高差 (mm)", rises), ("可测直行踏步进深 (mm)", straight_depths)),
        ),
        check(
            "S02e", "conditional", role, route + tread_evidence,
            f"若确认为附加楼梯，已测踏面间高差在 140–210 mm 内，可测直行踏步进深 {examples} mm（高/进深）落在表列范围。"
            "转弯踏步、短踏步前缘构造和有效净宽待核实。",
            context, (("踏面间高差 (mm)", rises), ("可测直行踏步进深 (mm)", straight_depths)),
        ),
        check(
            "S04a", stride_status(stride_values, complete=False), "室内楼梯的直行踏步",
            tread_evidence + f"比较相邻矩形踏面的高差与行进方向的水平间距，共 {len(depths)} 对。",
            f"直行踏步的 2r + t 约 {', '.join(map(str, stride_values))} mm，低于 590–650 mm 的舒适性参考。"
            "转弯踏步需另沿行走线检查。",
            measurements=(("直行踏步 2r + t (mm)", stride_values),),
        ),
        check("S04b", "na", "室内楼梯", "IFC 楼梯 IsExternal 为 false。", "本项针对室外常规步行楼梯。"),
        check(
            "S05a", "conditional", role, route + tread_evidence,
            f"网格中可见 {len(surfaces)} 个连续上升的踏面。若该连续梯段属必要楼梯，超过 18 级建议。"
            "起止楼面交界仍需复核。",
            context, (("建模踏面数", len(surfaces)),),
        ),
        check(
            "S05b", "conditional", role, route + tread_evidence,
            "楼梯网格的转弯处仍有连续高差，未见一体建模的中间水平平台。若属于必要楼梯，"
            f"{level_gap} mm 层高触发平台要求。邻近楼板是否另形成平台需复核，平台宽度待核实。",
            nearby, (("层高 (mm)", level_gap),),
        ),
        check(
            "S05c", "unknown", "中间平台待确认", tread_evidence,
            "未识别到可独立测量的中间平台。需确认平台和行走方向后再比较长度。", nearby,
        ),
        check(
            "S06a", "unknown", "楼梯通行净空",
            f"从 {len(samples)} 个踏面网格内部采样点向上投射，检测投影相交的楼板、梁、屋面和饰面。",
            overhead_result, nearby, (("踏面采样点数", len(samples)),),
        ),
        check(
            "S06b", "unknown", "常规楼梯，需核查固定扶手", tread_evidence,
            "模型没有独立 IfcRailing。楼梯超过 5 级，直行踏步坡度超过 1:4。"
            "需要核实几何中是否另有扶手及其高度。",
        ),
    ]
    parameters = {
        "踏步数（逐梯段）": f"{len(surfaces)} 个踏面（整梯几何）",
        "踏步高度（逐梯段）": f"{heights_text} mm（相邻踏面实测）",
        "踏步进深（逐梯段）": f"{'、'.join(map(str, straight_depths))} mm（仅直行踏步实测）" if straight_depths else "待核实",
        "梯段几何总升高": f"{mm(np.ptp(mesh[:, :, 2]))} mm",
        "连接楼层": level_names,
        "楼层标高差（逐层）": f"{level_gap} mm",
    }
    return checks, parameters


def main():
    key = sha256(SOURCE.read_bytes()).hexdigest()[:16]
    if key != EXPECTED_KEY:
        raise ValueError(f"0001.ifc changed: {key}")
    model = ifcopenshell.open(str(SOURCE))
    graph = json.loads((ROOT / "runs/graphs/ifc4_0001.json").read_text())
    world = ifcopenshell.geom.settings()
    world.set("use-world-coords", True)
    local = ifcopenshell.geom.settings()
    edges = defaultdict(list)
    for edge in graph["edges"]:
        edges[(edge["s"], edge["p"])].append(edge["o"])
    candidates = []
    for kind in ("IfcSlab", "IfcBeam", "IfcRoof", "IfcCovering", "IfcSpace"):
        for element in model.by_type(kind):
            if not element.Representation:
                continue
            mesh = triangles(world, element).reshape(-1, 3)
            candidates.append((element, mesh.min(axis=0), mesh.max(axis=0)))
    elements = []
    doors = sorted(model.by_type("IfcDoor"), key=lambda x: x.id())
    for index, door in enumerate(doors, 1):
        spaces = [model.by_guid(guid) for guid in edges[(door.GlobalId, "opensTo")]]
        checks, parameters = audit_door(door, local, world, spaces)
        elements.append(element_record(door, f"门 {index:02d}", checks, parameters))
    for plate in model.by_type("IfcPlate"):
        if "glas-tür" not in (plate.Name or "").casefold() or not plate.Representation:
            continue
        wall = get_aggregate(plate)
        if wall and wall.is_a("IfcCurtainWall"):
            checks, parameters = audit_curtain_wall_door(plate, wall, world, candidates)
            elements.append(element_record(plate, f"门 {len(elements) + 1:02d} · 幕墙玻璃门", checks, parameters))
    for index, stair in enumerate(sorted(model.by_type("IfcStair"), key=lambda x: x.id()), 1):
        levels = sorted((model.by_guid(guid) for guid in edges[(stair.GlobalId, "serves")]), key=lambda level: level.Elevation)
        mesh = triangles(world, stair).reshape(-1, 3)
        low, high = mesh.min(axis=0), mesh.max(axis=0)
        nearby, rooms = [], []
        for element, a, b in candidates:
            if element.is_a("IfcSpace"):
                if np.all(a[:2] <= high[:2] + .3) and np.all(b[:2] >= low[:2] - .3) and a[2] <= high[2] + .15 and b[2] >= low[2]:
                    rooms.append(element)
            elif np.all(a[:2] < high[:2]) and np.all(b[:2] > low[:2]) and low[2] + .3 < b[2] and a[2] < high[2] + 2.5:
                nearby.append(element)
        checks, parameters = audit_stair(stair, world, levels, rooms, nearby)
        elements.append(element_record(stair, f"楼梯 {index:02d}", checks, parameters))
    cards = json.loads((ROOT / "site/checklist.json").read_text())
    definitions = {card["id"]: dict(title=card["title"][0], basis=card["basis"][0], sources=card["sources"]) for card in cards}
    assert len(elements) == 20 and {c["id"] for e in elements for c in e["checks"]} == definitions.keys()
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT.write_text(json.dumps(dict(model=SOURCE.name, fileKey=key, elements=elements, checks=definitions), ensure_ascii=False, indent=2) + "\n")
    print(f"{len(elements)} elements, {sum(len(e['checks']) for e in elements)} check results in {OUTPUT.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
