"""Build the Viewer checklist audits for IFC models 0003–0005."""
from collections import Counter
from functools import cache
from hashlib import sha256
import json
import re

import ifcopenshell
import ifcopenshell.geom
from ifcopenshell.util.element import get_aggregate, get_psets, get_type
from ifcopenshell.util.placement import get_local_placement
import numpy as np

from check_ifc_0001 import (
    ROOT, check, check_door_opening, check_internal_opening_height, element_record,
    horizontal_faces, mm, stride_status, triangles, vertical_distances,
)
from check_ifc_0002 import bounds

KEYS = {"0003": "48612c4f5540e122", "0004": "1232da3bdc45ab49", "0005": "e5000409c3115a4c"}
USES = {
    "0003": "多层住宅，部分房间标明所属住户。",
    "0004": "多层居住／集体住宿候选，空间有卧室、共享厨房和公共活动室。",
    "0005": "模型空间含 Sports Complex、Working Space 和 Manager’s Space，含运动与办公用途。",
}
DOOR_CARDS = ("D02", "D03a", "D03b", "D03c", "D03d", "D03e", "D04a", "D05", "D07b", "D09")
STAIR_CARDS = ("S02d", "S02e", "S04a", "S04b", "S05a", "S05b", "S05c", "S06a", "S06b")
APARTMENT = re.compile(r"\bAp\s*\d+", re.I)


def name(element):
    return getattr(element, "LongName", None) or element.Name or f"#{element.id()}"


def parts(element):
    return [part for rel in element.IsDecomposedBy for part in rel.RelatedObjects]


def mesh_reader(settings):
    @cache
    def mesh(element):
        if element.Representation:
            try:
                return triangles(settings, element)
            except RuntimeError:
                print(f"Geometry unavailable: {element.is_a()} #{element.id()}")
        return np.empty((0, 3, 3))

    return mesh


def spatial_entries(elements, world):
    return [(element, mesh, *bounds(mesh)) for element in elements if len(mesh := world(element))]


def door_rooms(door, base, world, spaces):
    """Sample each side outside the door recess and test against IFC space solids."""
    mesh = world(base)
    if not len(mesh):
        return ((), ())
    low, high = bounds(mesh)
    matrix = get_local_placement(door.ObjectPlacement)
    normal = matrix[:3, 1]
    tangent = matrix[:3, 0]
    projected = mesh.reshape(-1, 3) @ normal
    center = (low + high) / 2
    center[2] = low[2] + .45
    sides = []
    for direction, edge in ((-1, projected.min()), (1, projected.max())):
        for depth in (.06, .18, .32, .55):
            point = center + (edge - center @ normal + direction * depth) * normal
            found = {}
            for offset in (0, -.15, .15):
                probe = point + offset * tangent
                for space, solid, lower, upper in spaces:
                    if np.all(lower < probe) and np.all(probe < upper) and len(vertical_distances(probe, solid)):
                        if len(vertical_distances(probe * (1, 1, -1), solid * (1, 1, -1))):
                            found[space] = None
            if found:
                break
        sides.append(tuple(found))
    return tuple(sides)


def frame_opening(door, local, world, opening):
    """Match modeled jamb heads for the inspected Revit door families."""
    mesh = local(door)
    overall = getattr(door, "OverallWidth", None), getattr(door, "OverallHeight", None)
    if not opening or not len(mesh) or not all(overall) or not len(world(opening)):
        return None, None
    family = name(door).split(":")[0]
    jamb = {
        "Doors_IntSgl": (.04, .04, .15),
        "M_Door-Interior-Single-5_Panel_Vert-Wood": (.0254, .0254, .025),
        "M_Door-Interior-Single-1_Panel-Wood": (.0254, .0254, .025),
        "Door-Interior-Single-Full Glass-Wood": (.0254, .0254, .025),
        "Door-Exterior-Double-Full Glass-Wood_Clad": (.0254, .0254, .025),
    }.get(family)
    if jamb is None:
        return None, None
    side, head, depth = jamb
    target_width = overall[0] - 2 * side
    target_height = overall[1] - head
    flat, normals = horizontal_faces(mesh)
    head_faces = flat[(normals < 0) & np.isclose(np.ptp(flat[:, :, 0], axis=1), target_width, atol=.0015)
                      & np.isclose(flat[:, 0, 2] - mesh[:, :, 2].min(), target_height, atol=.0015)
                      & (np.ptp(flat[:, :, 1], axis=1) >= depth)]
    if not len(head_faces):
        return None, None
    bottom_delta = world(door)[:, :, 2].min() - world(opening)[:, :, 2].min()
    height = mm(head_faces[0, 0, 2] - mesh[:, :, 2].min()) if abs(bottom_delta) < .002 else None
    return mm(np.ptp(head_faces[0, :, 0])), height


def audit_door(door, number, key, local, world, spaces):
    host = get_aggregate(door)
    facade = host is not None and host.is_a("IfcCurtainWall")
    opening = next((rel.RelatingOpeningElement for rel in getattr(door, "FillsVoids", ())), None)
    wall = next((rel.RelatingBuildingElement for rel in opening.VoidsElements), None) if opening else None
    model_name = name(door)
    local_mesh = local(door)
    dims = np.ptp(local_mesh.reshape(-1, 3), axis=0) if len(local_mesh) else None
    opening_mesh = local(opening) if opening else []
    aperture = np.ptp(opening_mesh.reshape(-1, 3), axis=0) if len(opening_mesh) else None
    ow, oh = (mm(max(aperture[:2])), mm(aperture[2])) if aperture is not None else (None, None)
    dw, dh = (mm(dims[0]), mm(dims[2])) if dims is not None else (None, None)
    width, height = frame_opening(door, local, world, opening)
    sides = door_rooms(door, opening or door, world, spaces)
    rooms = tuple(dict.fromkeys(room for side in sides for room in side))
    names = tuple(tuple(name(room) for room in side) for side in sides)
    side_text = "／".join("、".join(side) or "未采到空间" for side in names)
    door_external = get_psets(door).get("Pset_DoorCommon", {}).get("IsExternal")
    exterior = door_external is True or model_name.startswith("Door-Exterior-")
    exterior_candidate = exterior or facade or model_name.startswith(("ESA400", "M_Door-Double-Sliding"))
    interior = not exterior and (all(sides) or (door_external is False and not exterior_candidate))
    double = any(mark in model_name.lower() for mark in ("2-flg", "double"))
    single = any(mark in model_name.lower() for mark in ("1-flg", "single", "intsgl"))
    related = [element for element in (wall, host) if element is not None]
    if facade and len(world(door)):
        low, high = bounds(world(door))
        related.extend(e for e, _, a, b in spatial_entries(parts(host), world)
                       if e != door and np.linalg.norm(np.maximum(np.maximum(low - b, a - high), 0)) < .08)
    role = ("室内幕墙门" if interior else "幕墙门，外部连通待确认") if facade else (
        "对外门候选" if exterior_candidate else "室内门" if interior else "门的室内外角色待确认"
    )
    evidence = f"{USES[key]} 门两侧 IFC 空间采样为「{side_text}」。未采到空间时，室内外关系仍可有遗漏。"
    if facade:
        evidence += f"模型将它聚合到幕墙 #{host.id()}。"
    if exterior_candidate and not exterior and door_external is False:
        evidence += " 门的 IsExternal 为 false，仍需核对是否直接连接室外。"
    context = (*related, *rooms)
    checks = {}

    def add(cid, status, result, details=evidence, entities=context, measurements=()):
        checks[cid] = check(cid, status, role, details, result, entities, measurements)

    residential = key != "0005"
    apartment_sides = [{match.group().lower() for room in side if (match := APARTMENT.search(room))} for side in names]
    same_apartment = bool(apartment_sides[0] & apartment_sides[1])
    named_rooms = " ".join(name(room) for room in rooms).lower()
    bathroom = bool(re.search(r"\b(?:bath(?:room)?|toilet|wc|bad)\b", named_rooms))
    ordinary = bool(re.search(r"bedroom|living|schlaf|wohnen|zimmer|kitchen", named_rooms))
    one_unit_side = bool(apartment_sides[0]) != bool(apartment_sides[1])
    corridor = bool(re.search(r"corridor|hallway|flur", named_rooms))
    width_text = f"门框内宽 {width} mm。" if width is not None else "门框内宽待核实。"
    candidates = {
        "D02": (single and one_unit_side, "一侧采到有户号的空间，先确认另一侧是否为公共通道。"
                + width_text + " 若是单扇入户门，按至少 900 mm 比较。"
                + (f"当前量值{'达到' if width >= 900 else '低于'}该值。" if width is not None else "")),
        "D03a": (single and not bathroom and ordinary and not exterior and (same_apartment or key == "0004"),
                 "先确认门通往住宅内部普通房间。" + width_text + " 与约 800 mm 的设计参考比较。"),
        "D03b": (single and bathroom and not exterior and (same_apartment or key == "0004"),
                 "先确认是普通住宅浴室／WC 的门。" + width_text + " 与约 700 mm 的设计参考比较。"),
        "D03c": (single and exterior_candidate and not interior, "先确认是住宅建筑的主要对外前门。"
                 + width_text + " 单扇前门的书中参考为可达 1150 mm。"),
        "D03d": (double and ordinary and not exterior and (same_apartment or key == "0004"),
                 "先确认是住宅内普通双扇房门。" + width_text + " 与约 1700 mm 的设计参考比较。"),
        "D03e": (double and exterior_candidate and not interior, "先确认是住宅建筑的主要对外前门。"
                 + width_text + " 若两扇均可开启，书中参考为 1400–2250 mm。"),
        "D07b": (corridor and interior, "先核对是否为住宅低人流走廊、是否仅一侧设门且门均向房间内开。"
                 " 若前提成立，走廊净宽参考为 900 mm。"),
    }
    for cid, (candidate, result) in candidates.items():
        if not residential:
            add(cid, "na", "此处识别的建筑用途为运动／办公。本卡针对住宅场景。")
        elif candidate:
            add(cid, "conditional" if width is not None or cid == "D07b" else "unknown", result)
        elif exterior and cid in ("D03a", "D03b", "D03d", "D07b"):
            add(cid, "na", "现有证据支持对外门，本项检查住宅内部的场景。")
        elif (double and cid in ("D02", "D03a", "D03b", "D03c")
              or single and cid in ("D03d", "D03e") or interior and cid in ("D03c", "D03e")):
            add(cid, "na", "门扇形式或室内外关系与该住宅场景不符。")
        elif same_apartment and cid == "D02":
            add(cid, "na", "门两侧均采到同一户号的空间。")
        else:
            add(cid, "unknown", "门的使用角色或两侧空间尚不足以确认此卡适用。")

    internal_role = False if exterior else True if interior else None
    residential_scope = {"0003": True, "0004": None, "0005": False}[key]
    checks["D04a"] = check_internal_opening_height(role, residential_scope, internal_role, opening, oh, context)

    if ow is not None:
        checks["D05"] = check_door_opening(door, opening, ow, oh, related)
    elif facade:
        add("D05", "na", "门由幕墙板位形成，未关联独立的墙体结构门洞。")
    else:
        add("D05", "unknown", "未找到可测的关联结构门洞。")

    if key != "0005":
        add("D09", "na", "已识别为住宅或集体住宿用途。本项针对办公楼的公众入口。")
    elif interior:
        add("D09", "na", "现有证据支持室内门，本项检查办公楼的公众入口。")
    else:
        add("D09", "unknown", f"确认这扇门是否承担办公区公众入口。{width_text}"
            "还需核实连续无台阶路线、门前活动区，以及是否已有另一处符合要求的入口。")

    label = f"门 {number:02d}" + (" · 幕墙推拉门" if door.is_a("IfcPlate") else " · 幕墙门" if facade else "")
    parameters = {"门框内宽": f"{width} mm" if width is not None else "待核实",
                  "门框处净开口高度": f"{height} mm" if height is not None else "待核实"}
    if dw is not None:
        parameters["构件外包宽 × 高"] = f"{dw} × {dh} mm"
    if ow is not None:
        parameters["结构门洞宽 × 高"] = f"{ow} × {oh} mm"
    elif facade and opening is None:
        parameters["结构门洞宽 × 高"] = "不适用"
    return element_record(door, label, [checks[cid] for cid in DOOR_CARDS], parameters)


def stair_parts(stair):
    children = parts(stair)
    return ([p for p in children if p.is_a("IfcStairFlight")],
            [p for p in children if p.is_a("IfcSlab") and p.PredefinedType == "LANDING"],
            [p for p in children if p.is_a("IfcRailing")])


def flight_dimensions(flight):
    pset = get_psets(flight).get("Pset_StairFlightCommon", {})
    values = (flight.NumberOfRisers or pset.get("NumberOfRiser"),
              flight.RiserHeight or pset.get("RiserHeight"),
              flight.TreadLength or pset.get("TreadLength"))
    count, rise, tread = values
    return int(count) if count else None, mm(rise) if rise else None, mm(tread) if tread else None


def stair_headroom(flights, obstacles, world):
    smallest = None
    sample_count = 0
    for flight in flights:
        mesh = world(flight)
        if not len(mesh):
            continue
        low, high = bounds(mesh)
        faces, normals = horizontal_faces(mesh)
        samples = faces[normals > 0].mean(axis=1)
        sample_count += len(samples)
        for element, solid, a, b in obstacles:
            if element == flight or np.any(a[:2] >= high[:2]) or np.any(b[:2] <= low[:2]):
                continue
            if b[2] <= low[2] or a[2] > high[2] + 2:
                continue
            candidates = samples[np.all((a[:2] <= samples[:, :2]) & (samples[:, :2] <= b[:2]), axis=1)
                                 & (samples[:, 2] < b[2])]
            for point in candidates:
                distances = vertical_distances(point, solid)
                if len(distances):
                    distance = mm(distances.min())
                    if distance < 2000 and (smallest is None or distance < smallest[0]):
                        smallest = (distance, element)
    return sample_count, smallest


def audit_stair(stair, number, key, world, obstacles, levels):
    flights, landings, rails = stair_parts(stair)
    stairs_geometry = [e for e in (*flights, *landings) if len(world(e))]
    dims = [flight_dimensions(flight) for flight in flights]
    external = get_psets(stair).get("Pset_StairCommon", {}).get("IsExternal")
    environment = {True: "属性标记为室外", False: "属性标记为室内"}.get(external, "室内外待确认")
    role = f"{environment}，必要性待确认"
    dim_text = "；".join(
        f"#{f.id()} {'直行' if f.PredefinedType == 'STRAIGHT' else '含转弯踏步'}，"
        f"{count or '未知'} 级，踏高 {rise or '未知'} mm，标称踏深 {tread or '未知'} mm"
        for f, (count, rise, tread) in zip(flights, dims)
    )
    evidence = f"{USES[key]} {dim_text}。{environment}。"
    related = (*landings, *rails)
    result = {}

    def add(cid, status, message, context=related, measurements=()):
        result[cid] = check(cid, status, role, evidence, message, context, measurements)

    storey_heights = []
    if stairs_geometry:
        low, high = bounds(np.concatenate([world(e) for e in stairs_geometry]))
        rise_total = mm(high[2] - low[2])
        lower_level = min(levels, key=lambda z: abs(z - low[2]))
        upper_level = min(levels, key=lambda z: abs(z - high[2]))
        if abs(lower_level - low[2]) < .2 and abs(upper_level - high[2]) < .2 and upper_level > lower_level:
            matched = [level for level in levels if lower_level <= level <= upper_level]
            storey_heights = [mm(height) for height in np.diff(matched)]
    else:
        rise_total = None

    for cid, limits, premise in (
        ("S02d", (190, 260, 1000), "若它是建筑通往安全出口所需的跨层路线，并满足本条的建筑类别"),
        ("S02e", (210, 210, 500), "若同一批服务空间另有独立、可用的必要疏散路线，且本梯只作附加联系"),
    ):
        max_rise, min_tread, min_width = limits
        outside = []
        for f, (_, r, t) in zip(flights, dims):
            if r is not None and not 140 <= r <= max_rise:
                outside.append(f"梯段 #{f.id()} 踏高 {r} mm 超出 140–{max_rise} mm")
            if t is not None and f.PredefinedType == "STRAIGHT" and not min_tread <= t <= 370:
                outside.append(f"直行梯段 #{f.id()} 标称踏深 {t} mm 超出 {min_tread}–370 mm")
        findings = "；".join(outside) or "已读取的踏高及直行梯段标称踏深未见超出参考范围"
        add(cid, "conditional", f"{premise}，按本卡核对。{findings}。"
            f"再核对至少 {min_width} mm 可用净宽、转弯踏步行走线及适用的前缘条件。IFC 中未确认疏散角色。")

    strides = [(f, 2 * r + t) for f, (_, r, t) in zip(flights, dims) if f.PredefinedType == "STRAIGHT" and r and t]
    stride_text = "；".join(f"梯段 #{f.id()} 的 2r + t 为 {value} mm，"
                            f"{'落在' if 590 <= value <= 650 else '偏离'} 590–650 mm 参考范围" for f, value in strides)
    if any(f.PredefinedType != "STRAIGHT" for f in flights):
        stride_text += ("。" if stride_text else "") + "转弯踏步须先沿实际行走线核实进深"
    if external is True:
        add("S04a", "conditional", f"模型标记室外。若实际为室内，{stride_text or '舒适步长仍需测量'}。")
    else:
        stride_values = [value for _, value in strides]
        status = stride_status(stride_values, complete=len(strides) == len(flights)) if external is False else "unknown"
        add("S04a", status, f"{stride_text or '踏步参数待核实'}。",
            measurements=(("直行踏步 2r + t (mm)", stride_values),) if stride_values else ())
    if external is False:
        add("S04b", "na", "楼梯属性标记为室内，本项针对室外楼梯。")
    else:
        add("S04b", "conditional", "若在室外，按书中低踏高、深踏面组合比较。"
            " 可用 120/410 mm 到 160/300 mm 作设计参考，转弯处仍需确认实际行走线。")

    count_text = "；".join(f"梯段 #{f.id()} 为 {count} 级"
                           f"（{'低于 3 级' if count < 3 else '超过 18 级建议' if count > 18 else '在 3–18 级范围内'}）"
                           for f, (count, _, _) in zip(flights, dims) if count is not None)
    add("S05a", "conditional", f"若为必要楼梯，{count_text or '需确认每个连续梯段的级数'}。"
        " 18 级是书中建议，先复核 IFC 梯段是否与两处可停留平面之间的连续梯段一致。")
    height_values = "／".join(f"{height} mm" for height in storey_heights)
    if not storey_heights:
        height_text = "楼梯两端尚未与相邻楼层标高对应，2.75 m 的层高条件待确认。"
    elif max(storey_heights) >= 2750:
        height_text = f"楼梯跨越各层的标高差约 {height_values}。若为必要楼梯，达到 2750 mm 的层间须设平台。"
    else:
        height_text = f"楼梯跨越各层的标高差约 {height_values}，低于该图 2750 mm 的层高触发值。"
    landing_text = f"聚合中找到 {len(landings)} 个平台，平台及梯段的可用宽度待比较。" if landings else (
        "聚合中没有独立平台，还需检查是否建在梯段或相邻楼板内。")
    add("S05b", "conditional", height_text + landing_text)
    if landings:
        add("S05c", "unknown", "已定位平台。先确认行走方向和计划迈几步，再用平台长度与 n × (2r + t) + t 比较。", landings)
    else:
        add("S05c", "unknown", "待定位可作为中间平台的平面；若存在，再量沿行走方向的可用长度。", ())

    samples, hit = stair_headroom(flights, [entry for entry in obstacles if entry[0] not in stairs_geometry], world)
    if hit:
        distance, element = hit
        add("S06a", "unknown", f"从梯段上向水平面取 {samples} 个采样点，最小命中净距 {distance} mm。"
            "先复核该点是否位于实际通行带，以及命中的构件是否遮挡通行。", (element,), (("最小采样净距 (mm)", distance),))
    else:
        add("S06a", "unknown", f"在 {samples} 个向上采样点未命中 2000 mm 内的候选障碍。仍需核实整条通行带。"
            if samples else "缺少可用于净高采样的梯段几何。", ())
    exempt = all(n is not None and (n < 5 or (f.PredefinedType == "STRAIGHT" and r and t and 4 * r < t))
                 for f, (n, r, t) in zip(flights, dims)) and bool(flights)
    add("S06b", "na" if exempt else "unknown",
        "按建模级数或坡度落入书中图示免设情形，应用前需核实实际梯段。"
        if exempt else f"已定位 {len(rails)} 段关联栏杆。复核是否形成可抓握的固定扶手，并从踏步前缘量至扶手顶，"
        "书中参考至少 900 mm。无关联栏杆时仍需检查附近是否独立建模。", rails)

    parameters = {
        "梯段数量": str(len(flights)),
        "踏步数（逐梯段）": "／".join(f"{n} 级" if n is not None else "待核实" for n, _, _ in dims) + "（IFC）",
        "踏步高度（逐梯段）": "／".join(f"{r} mm" if r is not None else "待核实" for _, r, _ in dims) + "（IFC 标称）",
        "踏步进深（逐梯段）": "／".join(f"{t} mm" if t is not None else "待核实" for _, _, t in dims) + "（IFC 标称）",
        "IFC 聚合平台数": str(len(landings)),
    }
    if rise_total is not None:
        parameters["梯段几何总升高"] = f"{rise_total} mm"
    if storey_heights:
        parameters["楼层标高差（逐层）"] = height_values
    record = element_record(stair, f"楼梯 {number:02d}", [result[cid] for cid in STAIR_CARDS], parameters)
    if stairs_geometry:
        record["geometryGuids"] = [e.GlobalId for e in stairs_geometry]
    return record


def main():
    settings = ifcopenshell.geom.settings()
    world_settings = ifcopenshell.geom.settings()
    world_settings.set("use-world-coords", True)
    cards = json.loads((ROOT / "site/checklist.json").read_text())
    definitions = {c["id"]: dict(title=c["title"][0], basis=c["basis"][0], sources=c["sources"]) for c in cards}
    for key, file_key in KEYS.items():
        source = ROOT / f"data/model_ifc4_0001-0370/{key}.ifc"
        assert sha256(source.read_bytes()).hexdigest()[:16] == file_key
        model = ifcopenshell.open(str(source))
        local, world = mesh_reader(settings), mesh_reader(world_settings)
        doors = model.by_type("IfcDoor")
        sidelights = [e for e in doors if "Side_Lite" in name(e)]
        candidates = []
        lifts = []
        for entity in ("IfcPlate", "IfcBuildingElementProxy", "IfcMember"):
            for element in model.by_type(entity):
                element_type = get_type(element)
                label = f"{name(element)} {name(element_type) if element_type else ''}"
                if not element.Representation or not re.search(r"tür|tuer|\bdoor\b", label, re.I):
                    continue
                if label.startswith("Lift - Centre door"):
                    lifts.append(element)
                elif element.is_a("IfcPlate") and label.startswith("Türelement"):
                    candidates.append(element)
                else:
                    raise ValueError(f"Review additional door candidate {element}")
        openings = model.by_type("IfcOpeningElement")
        opening_types = Counter(
            "+".join(rel.RelatedBuildingElement.is_a() for rel in o.HasFillings)
            or "unfilled:" + "+".join(rel.RelatingBuildingElement.is_a() for rel in o.VoidsElements)
            for o in openings
        )
        selected = sorted([e for e in doors if e not in sidelights] + candidates, key=lambda e: e.id())
        spaces = spatial_entries(model.by_type("IfcSpace"), world)
        records = [audit_door(door, i, key, local, world, spaces) for i, door in enumerate(selected, 1)]

        stairs = model.by_type("IfcStair")
        spirals = [s for s in stairs if s.PredefinedType == "SPIRAL_STAIR"
                   or any(f.PredefinedType == "SPIRAL" for f in stair_parts(s)[0])]
        stair_targets = [stair for stair in stairs if stair not in spirals]
        obstacles = spatial_entries(
            [e for entity in ("IfcSlab", "IfcBeam", "IfcRoof", "IfcCovering", "IfcStairFlight")
             for e in model.by_type(entity)], world)
        levels = sorted({get_local_placement(e.ObjectPlacement)[2, 3] for e in model.by_type("IfcBuildingStorey")})
        records.extend(audit_stair(stair, i, key, world, obstacles, levels) for i, stair in enumerate(stair_targets, 1))
        output = ROOT / f"viewer/public/res/checks/{key}.json"
        output.write_text(json.dumps(dict(model=source.name, fileKey=file_key, elements=records, checks=definitions),
                                     ensure_ascii=False, indent=2) + "\n")
        print(f"{key}: {len(selected)} doors ({len(candidates)} alternate, {len(sidelights)} fixed sidelights excluded), "
              f"{len(stair_targets)} stair targets ({len(stairs)} raw, {len(spirals)} spiral excluded), "
              f"{len(lifts)} lift proxies, {dict(opening_types)} openings")
        print(Counter(c["status"] for e in records for c in e["checks"]))


if __name__ == "__main__":
    main()
