"""Term definitions for the final rule set → rules/definitions.json (user request 2026-10-27).

The final rules lean on terms that IFC does not carry and that the rule text alone leaves vague: 必要楼梯 / 非必要楼梯,
自然采光, 内门 / 无障碍门, 紧急出口, 采暖房间. Each term here has
  - definition: what the term means, in our words, grounded in the quotes below
  - is / is_not: concrete examples (ours) of what does and does not count, so a reader or an LLM can apply the term
  - ifc: how the term should be recognised on the IFC graph
  - scan_now: what match_rules.py does today, stated plainly, so gaps between definition and scan are visible
  - basis: verbatim Neufert sentences, re-checked against data/neufert/embeddings.sqlite before writing
  - rules: the rules whose context or IF uses the term (the site shows the definition on those rule cards)

Examples are our illustrations, not Neufert quotes; only `basis` is the book's text.
"""
import json, os, sqlite3, sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.join(HERE, '..')
OUT = os.path.join(HERE, 'definitions.json')


def q(page, quote):
    return {'book_page': str(int(page[-4:]) - 12), 'page': page, 'quote': quote}


T = []


def term(tid, name, name_en, rules, definition, definition_en, is_, is_not, ifc, scan_now, basis):
    T.append(dict(id=tid, term=name, term_en=name_en, rules=rules, definition=definition, definition_en=definition_en,
                  is_=is_, is_not=is_not, ifc=ifc, scan_now=scan_now, basis=basis))


# ───────────────────────── stairs ─────────────────────────
term('essential_stair', '必要楼梯', 'legally essential stair', ['R04', 'R05', 'R24', 'R25'],
     '建筑法规规定必须有的楼梯，它就是火灾时的疏散路线。不在地面层的每个使用单元，第一条疏散路线必须走必要楼梯；'
     '任一有人停留的房间里任意一点，到最近的必要楼梯间或室外出口不超过 35 m。因为承担疏散，它的尺寸要求最严，'
     '主楼梯还必须放在连续封闭、直通室外的楼梯间里。判断标准是它在疏散上的角色，不是它的样式或位置。',
     'The stair the building regulations require as the fire escape route. Units above ground level escape first via a '
     'legally essential stair; every point of an occupied room is ≤ 35 m from its stairwell or an exit. Strictest '
     'dimensions; main stairs sit in a continuous enclosed stairwell with an exit to the open air.',
     ['办公楼里连通所有楼层、首层直通室外的主楼梯，在封闭楼梯间内。',
      '公寓楼的公共楼梯：各户入户门开向它的楼梯间，上层住户只能经它下楼。',
      '中廊式教学楼走廊两端各一部楼梯：一部是第一疏散路线，另一部是第二疏散路线，两部都是必要楼梯。',
      '独栋住宅里连接首层和楼上卧室的唯一楼梯：它是楼上卧室的疏散路线。住宅（≤ 2 层 / ≤ 2 户）用表中较宽松的第 1 行，即 80 cm、20/23。',
      '开敞在大厅里、却是上层唯一下楼路线的楼梯：它仍然是必要楼梯，只是没有楼梯间，所以 R24 判不满足。'],
     ['跃层住宅户内上下两层之间的楼梯 → 非必要楼梯。',
      '办公楼中庭里的装饰楼梯，楼两端已有两部封闭楼梯负责疏散 → 非必要楼梯。',
      '只通到不住人的阁楼或地下储藏室的楼梯 → 非必要楼梯。'],
     'IFC 没有“必要”这个属性，要推断。一部 IfcStair 是必要楼梯，当它满足任一条：'
     '(1) 它是某个有人停留楼层通往出口层的唯一楼梯；(2) 它被一个楼梯间 IfcSpace 包围，且该楼梯间有门通向室外或首层出口；'
     '(3) 它所在的空间是公共交通空间（走廊、大厅、楼梯间），而不是某一户或某一个房间的内部。',
     '现在的扫描把每一部 IfcStair 都当作必要楼梯（R04、R05、R25 都不区分），所以户内楼梯和中庭楼梯也会被按 1.00 m、19/26 判，可能误判为不满足。',
     [q('page_0132', 'stairs not deemed by building regulations to be legally essential (as fire escape routes) 0.50 m, 21/21 but legally essential stairs 1.00 m, 17/28'),
      q('page_0523', 'If the units are not at ground level, the first escape route must be via a legally essential staircase, if required in its own (legally essential) stairwell'),
      q('page_0133', 'Every location in inhabited rooms and basements must be \\( \\leq 35 \\) m from the stairwell of at least one legally essential stairway or exit.'),
      q('page_0133', 'All main staircases must be enclosed in a continuous stairwell, which is designed and arranged so that, including its access routes and exit to the open air, it can safely be used for escape.'),
      q('page_0133', '4 | other buildings | legally essential stairs | 100 | 19 | 26')])

term('non_essential_stair', '非必要楼梯（附加楼梯）', 'non-essential (additional) stair', ['R56', 'R25'],
     '不承担法定疏散任务的楼梯。它要么是在必要楼梯之外另加的（疏散已经由别的楼梯负责），'
     '要么只通往不住人的地下室、阁楼或附属房间。因为不用于逃生，它可以窄到 0.50 m、踏步 21/21。'
     '一旦它变成某层唯一的下楼路线，它就不再是非必要楼梯，要按必要楼梯判。',
     'A stair that carries no legal escape duty: added on top of the essential stairs, or leading only to cellars, lofts '
     'or subsidiary rooms. May be as narrow as 0.50 m, 21/21. If it becomes the only way down from a storey it is essential.',
     ['跃层公寓户内楼梯：住户下到本户下层后，再经公共楼梯疏散。',
      '办公楼中庭的开敞楼梯，楼两端已有两部封闭的必要楼梯。',
      '通往不住人的储藏阁楼的楼梯（≤ 2 层住宅里 50 cm、21/21 即可）。',
      '只通到地下储藏室、不通往居室的地下室楼梯（≤ 2 层住宅里 80 cm、21/21）。',
      '净宽不到 80 cm 的螺旋楼梯：书中明确它只能作非必要楼梯，用于地下室、阁楼、附属房间，或已有主疏散路线时。',
      '只服务一个房间的夹层或书架廊楼梯。'],
     ['楼里唯一的楼梯，哪怕做得很装饰性 → 必要楼梯。',
      '跃层户内楼梯，但下层没有别的出口、上层也没有别的楼梯 → 实际承担疏散，按必要楼梯判。'],
     '一部 IfcStair 是非必要楼梯，当它同时满足：(1) 同一层已有另一部必要楼梯通到出口；'
     '(2) 它在一户或一个房间的内部，即包含它的 IfcSpace 不是走廊、大厅、楼梯间这类公共交通空间。'
     '或者它只连接地下室或阁楼，且那里没有居室。',
     '现在的扫描还不能区分必要与非必要，R56 只标出“这里有楼梯，情形存在”，不给满足 / 不满足。',
     [q('page_0132', 'stairs not deemed by building regulations to be legally essential (as fire escape routes) 0.50 m, 21/21'),
      q('page_0133', '5 | all buildings | non-essential (additional) stairs | 50 | 21 | 21'),
      q('page_0135', "Spiral staircases with less then 80 cm of usable flight width are permitted only as 'legally non-essential stairs'. They are suitable for cellars, lofts, subsidiary rooms or if a primary escape route is already provided."),
      q('page_0133', '2 | buildings with not more than | cellar stairs, which do not lead to habitable rooms | 80 | 21 | 21'),
      q('page_0133', '3 | two storeys^1 | loft stairs, which do not lead to habitable rooms | 50 | 21 | 21')])

# ───────────────────────── daylight ─────────────────────────
term('daylight', '自然采光', 'natural lighting (daylight)', ['R10'],
     '房间靠天空的光照亮，而不是靠灯。光从外墙上的窗或幕墙侧面进来，或从屋顶天窗上面进来。'
     'Neufert 按阴天天空的漫射光评价，用采光系数 D 衡量：D = 室内照度 ÷ 同一时刻室外照度 × 100%。'
     '工作房间以最深处为参考点，D_min 至少 2%。侧窗的光大约只能用到 7 m 进深，更深的部分要靠人工照明、光导系统或采光井。',
     'A room lit by sky light rather than lamps, through side windows / curtain walls or through rooflights. Measured by '
     'the daylight factor D = indoor ÷ outdoor illuminance under an overcast sky; in workrooms D_min ≥ 2 % at the deepest '
     'point. Side light reaches about 7 m into a room.',
     ['一面外墙有窗的单间办公室，进深 5 m：整个房间都在天光范围内。',
      '沿幕墙布置的开放办公区里，离幕墙 7 m 以内的工位。',
      '两面外墙都有窗的角部会议室：两侧采光，进深可以更大。',
      '顶层带天窗的房间：光从上方来，也是自然采光；7 m 进深限制只针对侧窗。'],
     ['中廊式办公楼中间的走廊，以及没有外墙的储藏间、卫生间、机房：书中把这种中廊叫“unlit central corridor”。',
      '开放办公区里离窗 10 m 的工位：房间本身有窗，但超出约 7 m 的那部分靠不上天光。',
      '只朝内走廊开玻璃隔断的房间：它得到的是隔壁的二手光，没有自己的采光面。这一条是我们的判读，书中没有直接写。'],
     '采光面 = 房间相邻的外墙上有 IfcWindow 开向室外，或房间贴着 IfcCurtainWall；天窗 = 屋顶 IfcSlab 上的 IfcWindow。'
     '进深从采光面起，沿垂直于它的方向量到对面墙。',
     '现在的扫描只看办公房间：有外窗或贴着外立面就算有采光面，进深按窗的长轴判断方向；天窗没有单独处理。',
     [q('page_0507', 'Daylight entering an interior through a window at the side is measured by the daylight factor D.'),
      q('page_0507', 'The evaluation of the daylight inside buildings is always based on the illuminance of the clouded sky (i.e. diffuse radiation).'),
      q('page_0507', 'windows in workrooms: reference point = deepest point in room'),
      q('page_0253', 'Daylight can mostly be exploited into a room depth of about 7.00 m.'),
      q('page_0253', 'Lightwells can illuminate the centre of three-row buildings naturally'),
      q('page_0509', 'The lighting of interiors with daylight from above is subject to the same basic principles and conditions as for windows at the sides'),
      q('page_0157', 'when the building is deeper, the unlit central corridor can be widened into a central hall.')])

# ───────────────────────── doors ─────────────────────────
term('internal_door', '内门', 'internal door', ['R07'],
     '建筑内部、两个室内空间之间的门。Neufert 列举了房间门、户门（住户入口门）、地下室门、浴室 / WC 门和附属房间门。'
     '与之相对的外门是通向室外的门：房屋正门、后门或院门、阳台门和露台门。R07 的净高 ≥ 2.10 m 只针对内门。',
     'A door between two indoor spaces: room doors, flat entry doors, cellar doors, bathroom / WC and subsidiary-room '
     'doors. External doors (front, back / yard, balcony, patio) are the counterpart. The 2.10 m clear height applies to internal doors.',
     ['办公室通向走廊的房间门。',
      '公寓楼里从公共楼梯间进入一户的户门：它在楼内，所以是内门。',
      '卫生间、WC、浴室门。',
      '地下室门、储藏室门、设备间门。'],
     ['建筑主入口门、后门、院门 → 外门。',
      '阳台门、露台门、落地窗门 → 外门。',
      '橱柜门、管井检修门：不是供人通行的门。'],
     '内 / 外看 Pset_DoorCommon.IsExternal：False 为内门。缺这个属性时，看门是否在外墙上：门所在的 IfcWall 是外墙，或门一侧没有 IfcSpace。'
     '净高、净宽要用门框内侧的净尺寸，不是洞口尺寸。',
     '现在的扫描对所有有高度值的门（含外门）检查 ≥ 2.10 m，用的是 IFC 的 OverallHeight，即名义尺寸而非净尺寸。',
     [q('page_0125', 'Internal doors: Room doors, entry doors of flats, cellar doors, doors for bathroom, WC and subsidiary rooms.'),
      q('page_0125', 'External doors: House front door, back door or yard door, balcony and patio doors.'),
      q('page_0125', 'clear opening height of internal doors\nminimum\t210 cm'),
      q('page_0126', 'In order to determine the door width, the frame detail has to be taken into account in the calculation of the structural opening')])

term('accessible_door', '无障碍门（公众可达建筑中服务公众的门）', 'door in an accessible public building', ['R07'],
     '公众可达的建筑里，凡是服务一般公众的部分，残疾人、老人、带小孩的人都要能不靠旁人帮助进出和使用。'
     '这些部分里的门净通行宽度至少 0.90 m，而且至少一个入口净宽 ≥ 0.90 m、没有台阶。'
     'Neufert 点名的公众可达建筑有：文化、教育、体育、休闲、医疗设施，办公和行政建筑、法院，商店和餐饮，停车场、车库和厕所。'
     '住宅里，电梯可达的户门也要净宽 90 cm、高至少 2.10 m。',
     'In publicly accessible buildings, the parts serving the general public must be usable without help: door clear '
     'width ≥ 0.90 m and at least one step-free entrance ≥ 0.90 m clear. Offices, administration, education, culture, '
     'health, retail, catering, garages and toilets are named. Flat front doors reached by lift: 90 cm, ≥ 2.10 m high.',
     ['办公楼的主入口门：既要 ≥ 0.90 m，又要无台阶。',
      '门厅到走廊、走廊到会议室的门。',
      '公共卫生间门：净宽 ≥ 0.90 m，且必须向外开。',
      '电梯可达的住宅户门：净宽 90 cm，高 ≥ 2.10 m。'],
     ['办公楼里只有员工和维修人员进的设备间、清洁间门：不是服务公众的部分。',
      '独栋住宅户内的房间门：书中住宅房间门约 80 cm、浴室 / WC 门约 70 cm，不按 0.90 m 要求。',
      '净宽 0.88 m 的门：名义宽度可能是 0.90 m，但净宽不够。'],
     '建筑是否公众可达：IFC 里通常没有，按建筑用途推断（办公、学校、商店等 → 是），或看 model card。'
     '门是否服务公众：门两侧的 IfcSpace 是走廊、大厅、会议室、公共卫生间时为是；机房、储藏间为否。',
     '现在的扫描在办公楼里对所有内门（宽度 > 0.5 m）检查名义宽度 ≥ 0.885 m，不区分门是否服务公众，也没有单独检查入口无台阶。',
     [q('page_0037', '(2) Buildings which are publicly accessible, must in their parts serving the general public be capable of being accessed and used, according to their purpose, by disabled people, old people and people with small children, without outside help.'),
      q('page_0037', 'This requirement applies notably to cultural, educational, sport, leisure and health facilities, offices, administration buildings and courts, sales and catering establishments, parking, garages and toilets.'),
      q('page_0034', 'Clear passage width of doors \\( \\geq 0.90 \\) m'),
      q('page_0034', 'Doors to toilets, showers and changing rooms must open outward.'),
      q('page_0037', 'must be accessible through an entrance with a clear opening width of at least 0.90 m without steps.'),
      q('page_0158', 'According to the MBO, front doors of flats which are accessed by lifts must have a clear opening width of 90 cm (for wheelchair access). The door height in this case should be at least 2.10 m.'),
      q('page_0125', 'single-leaf doors\nroom doors      approx. 80 cm\nbath, WC        approx. 70 cm')])

# ───────────────────────── emergency exit ─────────────────────────
term('emergency_exit', '紧急出口', 'emergency exit', ['R43'],
     '疏散路线尽头、让人离开危险区域的门：通向室外，或通向必要楼梯间这样的安全区域。'
     '从有人停留的房间里任意一点出发，35 m 内必须到达一个这样的出口。平时的水平和竖向交通路线通常同时就是疏散路线，'
     '所以主入口、楼梯间门往往也是紧急出口。Neufert 区分两种：不对公众开放、使用者熟悉环境的区域叫紧急出口（emergency exit）；'
     '对公众开放、使用者不熟悉环境的区域用防恐慌门（panic door）。两种门的五金都必须作为整套系统检测和认证。'
     '紧急出口不得用普通推拉门或旋转门，因为危险时它们会卡住。',
     'The door at the end of an escape route that leads out of danger: to the open air or into a legally essential stairwell, '
     'reachable within 35 m from any point of an occupied room. Non-public areas with people who know the building: '
     'emergency exits; public areas: panic doors. No sliding or revolving doors.',
     ['办公楼首层楼梯间直通室外的门。',
      '每层从走廊进入封闭必要楼梯间的门。',
      '大楼主入口门：它同时是第一条疏散路线的出口。',
      '通往院子的后门，作为第二条疏散路线的出口。',
      '餐厅或多功能厅通向室外的侧门：宽度按每 150 人 1.0 m 计。'],
     ['办公室、会议室、卫生间的房间门：它们在疏散路线的起点，不是出口。',
      '旋转门本身：可以做主入口，但不算紧急出口。书中旋转门的图示旁边要另配紧急出口。',
      '可作救援路线的窗：它有自己的要求，即净开口 ≥ 0.9 × 1.2 m、窗台 ≤ 1.2 m，不按紧急出口门判。',
      '经检测认证的自动推拉门（带光栅控制）是例外：书中写它适合装在办公楼、公共建筑、超市的紧急出口上。R43 禁的是普通推拉门。'],
     '紧急出口 = 满足任一条的 IfcDoor：(1) IsExternal = True，且门在首层或通向室外地面；'
     '(2) 门的一侧是楼梯间 IfcSpace，另一侧是走廊或大厅。门型看 IfcDoor.OperationType 或类型名中的 sliding / revolving / Schiebe / Karussell。',
     '现在的扫描只把 IsExternal = True 的门当作紧急出口，楼梯间门没有算进去；推拉门和旋转门按类型名关键词识别，不区分认证的自动推拉门。',
     [q('page_0129', 'Emergency exits are provided in buildings and areas which are not open to the public and where people familiar with the location understand the function of the escape doors.'),
      q('page_0129', 'Panic doors are used in buildings and areas which are open to the public and in which people familiar with the location do not understand the function of the escape doors.'),
      q('page_0129', 'These doors must be tested, approved and labelled as a complete system.'),
      q('page_0523', 'From every location in an occupied room, there must be within max. 35 m at least one exit into a legally essential stairwell or into the open air'),
      q('page_0206', 'Horizontal and vertical access routes are normally also emergency escape routes.'),
      q('page_0125', 'Sliding doors and revolving doors are not permissible at emergency exits, which they can block in circumstances of danger.'),
      q('page_0127', '6 Revolving door with additional emergency exits'),
      q('page_0127', 'Unidirectional or reflecting light barriers controlling automatic sliding doors, with six panels up to 8 m wide, are ideal for installation on emergency exits in office blocks, public buildings, and'),
      q('page_0109', 'If the window serves as an escape route, it must have a clear opening of at least 0.9 × 1.2 m and a sill height of max. 1.2 m above floor level.'),
      q('page_0187', 'Emergency exits 1.0 m wide per 150 people using them.')])

# ───────────────────────── heated room ─────────────────────────
term('heated_room', '采暖房间', 'heated room', ['R44', 'R08'],
     '冬天供暖、保持在正常室温的房间，它在建筑的保温外壳之内。Neufert 引用的节能规范按室内温度分两档：'
     '住宅，以及非住宅中室温高于 19 °C 的区域，是正常采暖，要求最严；非住宅中 12–19 °C 的区域是低温采暖，要求较松。'
     '工作场所的室温应在 19–26 °C 之间。采暖房间的外窗和落地窗至少要用中空或双层玻璃。',
     'A room heated to normal room temperature in winter, inside the thermal envelope. The energy-saving tables split zones '
     'into > 19 °C (housing and normal non-residential zones) and 12–19 °C (low-temperature non-residential zones). '
     'Workplaces 19–26 °C. External windows of heated rooms need at least insulating or double glazing.',
     ['办公室、会议室、教室：工作场所，室温 19–26 °C。',
      '住宅的起居室、卧室、厨房、浴室。',
      '办公楼里的员工休息室、WC：书中工厂例子把社交用房、办公室、WC 都定在 20 °C。',
      '带供暖、属于采暖体积的冬季花园：书中说它们常是采暖建筑体积的一部分。',
      '12–19 °C 的低温区，例如部分仓储或生产区：也采暖，但窗的 U 值要求较松（1.90 而非 1.30）。'],
     ['不采暖的地下储藏室、车库。',
      '不住人的冷阁楼。',
      '不采暖的封闭阳光房：书中计面积时把它和“unheated”并列。',
      '室外的阳台、凉廊、露台。'],
     'IFC 通常不直接写“采暖”。可以看 Pset_SpaceThermalRequirements（SpaceTemperatureMin 等），或按空间名称和用途推断：'
     '办公、居室、卫浴为是；车库、储藏、冷阁楼为否。窗属于哪个房间，看 IfcWindow 填充的外墙两侧的 IfcSpace。',
     '现在的扫描不判断房间是否采暖：它对所有外窗读 Pset_WindowCommon.ThermalTransmittance，U ≤ 3.0 视为至少双层玻璃；没有 U 值则为缺数据。',
     [q('page_0111', 'External windows and French windows of heated rooms must be constructed with at least insulating or double glazing.'),
      q('page_0111', 'Residential buildings and zones of non-residential buildings with interior temperatures >19°C | Zones of non-residential buildings with interior temperatures 12–19°C'),
      q('page_0254', 'The room temperature should be min. 19°C and max. 26°C (legal interpretation of the Workplace Regulations).'),
      q('page_0291', 'social rooms, offices, WC, 20°C'),
      q('page_0168', 'In many cases they are part of the heated building volume with corresponding requirements for their outer envelope.'),
      q('page_0148', 'unheated and fully enclosed conservatories')])


# ═════════════════ round 2 (2026-10-27): concepts of the 40 active rules that IFC does not carry ═════════════════
# Grouped as in the review: (1) not in IFC and not derivable, (2) in the IFC schema but almost never filled,
# (3) derivable only through a convention. Where the book uses a term without defining it, the definition says so and
# names the regulation the threshold comes from; only `basis` is Neufert text.

# ── building-level ──
term('building_use', '建筑用途', 'building use', ['R02', 'R09', 'R11', 'R18', 'R23', 'R25', 'R33', 'R34', 'R36', 'R39', 'R47', 'R58'],
     '建筑按主要使用功能分的类型：住宅、办公、学校、医疗、酒店、商业餐饮等。很多规则的限值随用途变：疏散距离办公 35 m、高层 25 m；'
     '楼梯尺寸住宅和“其他建筑”用不同的表行；办公楼的净高、工位面积、茶水间等规则只对办公楼成立。'
     '看的是整栋楼的主要用途；混合用途的楼按各部分分别判。',
     'The type of the building by its main use (housing, office, school, health, hotel, retail / catering). Many limits '
     'depend on it: escape distance 35 m for ordinary buildings, 25 m for high-rise; stair tables differ for housing and '
     '"other buildings"; office rules apply only to offices. Mixed-use buildings are judged part by part.',
     ['办公楼：大部分房间是办公室、会议室，有成排的工位。',
      '公寓楼：每层几户，每户有起居室、卧室、厨房、卫生间。',
      '首层商店、楼上住宅的混合楼：商店部分按商业判，住宅部分按住宅判。',
      '学校：教室、走廊、行政办公，教室按学校规定，行政部分不按办公楼判。'],
     ['住宅里有一张书桌的书房：仍是住宅，不因为有桌子变成办公楼。',
      '房间全叫“Room 1、Room 2”、也没有家具的模型：用途判不出来，不能默认是办公。'],
     'IFC 有 Pset_BuildingCommon.OccupancyType 可以写用途，但 370 个模型一个都没填。只能从房间名称（office、Büro、Wohnen、bedroom…）'
     '和家具（桌、床、病床）推断，模型的 model card 或任务书是更可靠的来源。',
     '现在的扫描按房间名关键词给住宅、办公、教育、医疗、酒店、商业打分，命中 ≥ 2 取最高；否则看家具：床 ≥ 2 记“住宅?”，桌 ≥ 5 记“办公?”。'
     '370 个里 17 个判不出，40 个带问号；约 15% 的房间名是编号或“Room”这类泛称。',
     [q('page_0133', '- buildings without special status, according to LBO | 35 m'),
      q('page_0133', '- high-rise buildings | 25 m'),
      q('page_0133', '4 | other buildings | legally essential stairs | 100 | 19 | 26'),
      q('page_0251', 'Single-room offices: Single and double rooms are arranged in rows along a mostly artificially lit corridor.')])

term('public_access', '公众可达建筑', 'publicly accessible building', ['R57', 'R71', 'R72', 'R87'],
     '建筑或其中一部分对一般公众开放，访客不需要事先认识这栋楼就会进来。这样的建筑在服务公众的部分要做到无障碍：'
     '残疾人、老人、带小孩的人不靠别人帮助就能进出和使用。Neufert 点名的类型：文化、教育、体育、休闲、医疗设施，'
     '办公和行政建筑、法院，商店和餐饮，停车场、车库和厕所。判断看“服务公众的部分”，不是整栋楼的每个房间。',
     'A building, or part of one, open to the general public. Its parts serving the public must be usable without help '
     'by disabled and elderly people and people with small children. Named types: culture, education, sport, leisure, '
     'health, offices, administration, courts, retail, catering, parking, garages, toilets.',
     ['办公楼的门厅、走廊、会议区、公共卫生间。',
      '学校、图书馆、诊所、餐厅、商店的营业区。',
      '对外开放的地下车库。'],
     ['独栋住宅、联排住宅：不对公众开放。',
      '办公楼里只有员工进的设备间、库房、机房：不是服务公众的部分。',
      '公寓楼：按“住宅无障碍”另有规定，即 2 户以上的楼一层的住户要可达，不按公众可达建筑判。'],
     'IFC 有 Pset_SpaceCommon.PubliclyAccessible，但 370 个模型一个都没填。只能先由建筑用途推断，再按房间判断是否服务公众：'
     '门厅、走廊、会议室、公共卫生间为是；机房、储藏、员工专用区为否。',
     '现在的扫描只看建筑用途：判成办公、办公?、教育、医疗、酒店、商业，整栋楼都当作公众可达，不区分房间。',
     [q('page_0037', '(2) Buildings which are publicly accessible, must in their parts serving the general public be capable of being accessed and used, according to their purpose, by disabled people, old people and people with small children, without outside help.'),
      q('page_0037', 'This requirement applies notably to cultural, educational, sport, leisure and health facilities, offices, administration buildings and courts, sales and catering establishments, parking, garages and toilets.'),
      q('page_0037', '(1) In buildings with more than two flats, the flats on one floor must be accessible.')])

term('workplace', '工作场所', 'workplace', ['R06', 'R11', 'R02'],
     '人为了工作经常停留的地方：办公室、会议室、车间、实验室、商店营业区、厨房等。工作场所受《工作场所条例》约束，'
     '比住宅要求更严：护栏在坠落高度 < 12 m 时要 1.00 m 而不是 0.90 m；室温 19–26 °C；工位超过一定数量要配厕所。'
     '看的是这个空间的使用方式，不是整栋楼的名字。',
     'A place where people regularly stay to work: offices, meeting rooms, workshops, labs, sales floors, kitchens. '
     'Workplace Regulations apply: railings 1.00 m instead of 0.90 m below a 12 m drop, 19–26 °C, toilets by number of workplaces.',
     ['办公楼里的办公室、会议室、前台。',
      '餐厅的后厨、商店的营业区和仓库。',
      '学校里的教师办公室和实验室：对教师来说是工作场所。'],
     ['住宅的起居室、卧室、户内楼梯：护栏按 0.90 m。',
      '住宅里的家庭办公角：不按工作场所条例。',
      '只偶尔有人进去检修的设备间、屋顶机房。'],
     'IFC 没有“工作场所”属性。按房间用途推断：房间名是办公、会议、车间、实验室、厨房、营业区，或房间里有工位家具。'
     '护栏属于哪个工作场所，看它所在楼梯 / 楼层边缘旁的房间。',
     '现在的扫描不按房间判断：R06 在整栋楼被判为公众可达时，所有护栏都按 1.00 m 判，否则按 0.90 m；R11 看办公楼的工位数是否 > 5。',
     [q('page_0134', 'drop <12 m, h = 1.00 m for workplaces and if the stairwell is at least 20 cm wide, also for over 12 m h.'),
      q('page_0132', 'For workplaces, the regulations of the relevant health and safety body are to be observed.'),
      q('page_0254', 'The room temperature should be min. 19°C and max. 26°C (legal interpretation of the Workplace Regulations).'),
      q('page_0247', 'According to the new Workplace Regulations, there are no longer any fixed minimum dimensions for workplaces.')])

term('building_class', '建筑等级', 'building class (MBO)', ['R21'],
     '德国示范建筑条例 MBO 按楼高和使用单元的数量、面积把建筑分成 1–5 级，等级越高防火要求越严：'
     '承重墙在 1–2 级只要“防火延缓”，4 级要“高度防火延缓”，5 级要“防火”；非承重外墙在 1–3 级以外必须用不燃材料。'
     'Neufert 在多处引用这些等级，但没有给出分级表。下面的阈值来自 MBO 第 2 条，不是 Neufert 原文：'
     '1 级 = 独立建筑，最高楼面 ≤ 7 m，≤ 2 个单元，合计 ≤ 400 m²；2 级 = 同样条件但非独立；3 级 = 其他最高楼面 ≤ 7 m 的建筑；'
     '4 级 = 最高楼面 ≤ 13 m，每个单元 ≤ 400 m²；5 级 = 其余建筑，包括地下建筑。',
     'Classes 1–5 of the German model building code (MBO) by height of the top floor and number / size of units; '
     'higher classes have stricter fire requirements. Neufert uses the classes but prints no table; the thresholds '
     '(7 m / 13 m, ≤ 2 units, 400 m²) come from MBO §2, not from the book.',
     ['独栋住宅，两层，最高楼面 +2.80 m → 1 级。',
      '联排住宅中间一户 → 2 级。',
      '三层小公寓楼，最高楼面 +5.60 m，6 户 → 3 级。',
      '四层办公楼，最高楼面 +11.1 m，每层一个约 350 m² 的租户 → 4 级。',
      '六层办公楼，最高楼面 +18.5 m → 5 级。'],
     ['高层建筑（最高楼面 > 22 m）：不止是 5 级，还要按高层建筑规定另判。',
      '只看层数不看高度：层高 4.8 m 的三层楼，最高楼面已 > 7 m，不能按“三层以下”归到 1–3 级。'],
     'IFC 没有建筑等级属性。可以推：最高楼面高度 = 最高的有人使用楼层的 Elevation − 室外地坪；单元数和面积要靠使用单元，见“使用单元”。'
     '高度能算，单元数通常算不准，所以等级大多只能给范围。',
     '现在的扫描不算建筑等级：R21 只看外墙材料关键词，木外墙一律判不满足，没有按 1–3 级放宽。',
     [q('page_0526', 'Non-load-bearing external walls and non-load-bearing parts of load-bearing external walls are (except for buildings of building classes 1–3) to be constructed of non-combustible (at least fire-retarding) materials.'),
      q('page_0526', 'Load-bearing and bracing walls and columns must be constructed fireproof in buildings of class 5, highly fire-retarding in buildings of class 4 and fire-retarding in buildings of classes 1 and 2).'),
      q('page_0476', 'Waste can be stored temporarily inside buildings with more than two flats or a usable area of 400 m² (building classes 3–5)'),
      q('page_0076', 'In front of the outside walls of building classes 1 and 2 with not more than three overground storeys, 3 m depth is also sufficient.')])

term('usage_unit', '使用单元', 'usage unit (residential or commercial unit)', ['R30'],
     '由一个使用者独立使用、和别的部分用分隔墙隔开的一块区域：一户住宅、一个租户的办公区、一家诊所。'
     '每个使用单元每层都要有两条独立的疏散路线；单元之间的分隔墙要达到所在楼层承重构件的耐火要求。'
     '使用单元合计 < 400 m² 时，单元里的走廊不按疏散走廊要求；≥ 400 m² 时走廊侧墙要 F 30。',
     'An area used by one occupant and separated from the rest: one flat, one tenant\'s office, one practice. Each needs '
     'two escape routes per storey; separating walls match the storey\'s load-bearing fire rating; below 400 m² its corridors '
     'are not escape-route corridors.',
     ['公寓楼里的每一户。',
      '办公楼里一层租给一家公司，整层就是一个使用单元。',
      '办公楼一层分租给三家公司，用分隔墙隔开：三个使用单元，面积分别计算。'],
     ['一个单元里的单个房间：会议室、卫生间不是单独的单元。',
      '公共走廊、楼梯间、门厅：属于各单元共用的交通部分，不属于任何一个单元。',
      '整栋楼：只有一家使用时，才和单元重合。'],
     'IFC 可以用 IfcZone 把房间编成单元，但只有 36 个模型用了分区，而且分区未必是使用单元。'
     '可以从分隔墙推：被同一圈分隔墙、只经一扇户门 / 单元门连到公共交通空间的那组房间就是一个单元。墙的“分隔墙”身份同样常缺。',
     '现在的扫描把每一层当成一个使用单元：单元面积 = 总楼面面积 ÷ 地上层数。',
     [q('page_0523', 'Residential or commercial units with at least one occupied room must have at least two independent escape routes leading to the open air on each storey.'),
      q('page_0253', 'For combined use units of less than 400 m², the corridors are not subject to the requirements for escape routes.'),
      q('page_0526', 'The fire resistance duration of separating walls between residential or commercial units (or units and rooms used otherwise) must correspond to the quality of the load-bearing components of the storey.')])

term('full_storey', '完整楼层', 'full storey', ['R58', 'R48'],
     '在规划和建筑法规里“算数”的楼层：容积率只计完整楼层的面积，住宅超过 5 个完整楼层要设电梯。'
     'Neufert 用这个词但没有定义。MBO 第 2 条的定义（非 Neufert 原文）：楼面平均高出室外地坪 1.40 m 以上，'
     '且至少 2/3 的面积净高 ≥ 2.30 m 的地上楼层。所以低矮的阁楼、半地下室常常不算完整楼层。',
     'A storey that counts for planning and building law: FAR counts only full storeys; housing over five full storeys needs a lift. '
     'Neufert uses the term without defining it; MBO §2: above ground (> 1.40 m on average) with ≥ 2/3 of its area ≥ 2.30 m clear height.',
     ['正常的标准层，层高 3.0 m。',
      '首层，楼面就在室外地坪附近：它是地上楼层，算。',
      '坡屋顶下的阁楼，2/3 以上面积净高 ≥ 2.30 m：算。'],
     ['坡屋顶下的阁楼，只有中间一条净高够 2.30 m：不算。',
      '地下室，楼面低于室外地坪：不算。',
      'IFC 里的“Roof”“Roof Line”“TO Parapet”“Ceiling”这类参考标高：不是楼层，不算。'],
     'IFC 的 IfcBuildingStorey 只给标高，不说它是不是完整楼层，学生模型还常把参考标高也做成楼层。'
     '可以推：Elevation ≥ 0、且该层 IfcSpace 有居住或工作房间、净高 ≥ 2.30 m 的面积占 2/3 以上。斜屋顶下的净高要从几何算。',
     '现在的扫描数地上 IfcBuildingStorey 的个数，不看层高、不看面积比例，也不剔除参考标高；R48 不算完整楼层面积。',
     [q('page_0075', 'the floor-area ratio (determines the permissible ratio of storey area (external dimensions of all full floors, without subsidiary areas..., balconies, loggias, terraces and structures which are permissible inside setback areas) to the plot area.'),
      q('page_0154', 'Lifts are required for residential buildings of more than five full floors'),
      q('page_0068', 'measures of building use (e.g. floor area ratio, plot coverage ratio, full storeys → p. 63)')])

term('plot_area', '地块面积（容积率与建筑密度的分母）', 'plot area', ['R48'],
     '建筑所在地块按土地登记的面积。建筑密度 = 建筑占地面积 ÷ 地块面积，容积率 = 所有完整楼层面积 ÷ 地块面积，'
     '两个比例都以它为分母。它由规划和产权决定，不由建筑设计决定。',
     'The registered area of the plot the building stands on. Plot coverage ratio = built area ÷ plot area; floor-area '
     'ratio = all full-storey areas ÷ plot area. It comes from planning / land records, not from the building design.',
     ['任务书给出的地块：45 × 30 m = 1,350 m²。',
      '城市规划图上的地块红线围合的面积。'],
     ['IfcSite 的几何如果只是一块随手画的地形或草坪，它的面积不是地块面积。',
      '建筑外轮廓面积：那是分子，不是分母。'],
     'IFC 可以在 IfcSite 上存地块面积或地块边界，但 370 个模型只有 8 个的场地带面积。只能从任务书或 model card 补。',
     '现在的扫描 R48 一律判“缺数据”。',
     [q('page_0149', 'the plot coverage ratio (the built area related to the plot area), and the floor-area ratio (the total area of all floors related to the plot area)'),
      q('page_0075', 'the plot coverage ratio determines the permissible ratio of built area on the plot (plan area of building including garages, parking places and their access, subsidiary areas... and underground facilities beneath the plot)')])

# ── escape and fire ──
term('escape_route', '疏散路线与必要走廊', 'escape route and legally essential corridor', ['R65', 'R87', 'R23', 'R30'],
     '疏散路线是从有人停留的房间走到安全处（室外或必要楼梯间）的路径。平时的水平和竖向交通路线通常同时就是疏散路线。'
     '必要走廊是疏散路线必经的那段走廊，有专门的防火要求：侧墙 F 30、超过 30 m 要用自闭防烟门分段、里面不能放家具。'
     '使用单元 < 400 m² 时，单元内部的走廊不算必要走廊。',
     'The path from an occupied room to safety (open air or an essential stairwell); everyday circulation usually doubles '
     'as escape route. A legally essential corridor is the part every escape passes through: F 30 side walls, divided by '
     'self-closing smoke doors beyond 30 m, no furniture. Corridors inside units < 400 m² are exempt.',
     ['办公楼里连接各办公室和两端楼梯间的中廊。',
      '公寓楼每层从户门到楼梯间的那段公共走廊。',
      '学校教室外的走廊，通往楼梯间和出口。'],
     ['一户住宅内部的过道：在使用单元里面，不是必要走廊。',
      '一家小租户（< 400 m²）办公区里的内部过道。',
      '只通向储藏间的尽端小走道：没有人从这里疏散。',
      '开放办公区里的通行带：没有墙围合，不是走廊，但书中“疏散路线不能放家具”仍然适用。'],
     'IFC 没有“疏散路线”属性。可以从图推：房间 → 门 → 走廊空间 → 门 → 楼梯间或室外，必经的走廊空间就是必要走廊。'
     '走廊空间本身要靠房间名（corridor、Flur、Gang）识别；门连通关系由几何推出。',
     '现在的扫描按房间名找走廊；R65 只看最长走廊是否 > 30 m 及有没有防火 / 防烟门；R87 看走廊里是否有家具；R23 的步行距离还没算。',
     [q('page_0523', 'For legally essential corridors, through which the escape routes from occupied rooms or units lead to legally essential stairwells or to the open air, there are also particular fire protection requirements.'),
      q('page_0206', 'Horizontal and vertical access routes are normally also emergency escape routes.'),
      q('page_0253', 'For combined use units of less than 400 m², the corridors are not subject to the requirements for escape routes.'),
      q('page_0251', 'Jointly used infrastructure occupies expensive window space in occupied rooms, because no furniture is allowed in escape routes.'),
      q('page_0529', 'Closures between stairways and corridors legally essential as escape routes and also for the division of legally essential corridors more than 30 m long must be self-closing and smoke-proof')])

term('fire_resistance', '耐火等级', 'fire resistance class', ['R30', 'R21', 'R65'],
     '构件在标准火灾试验中能坚持多少分钟：F 30、F 60、F 90 等，按 DIN 4102 / DIN EN 13501。'
     '法规用三档说法：防火延缓（F 30）、高度防火延缓（F 60）、防火（F 90）。后缀 A 表示由不燃材料组成，B 表示含可燃材料。'
     '门用 T 30 / T 90，玻璃用 F 或 G。疏散走廊侧墙要 F 30，防火分区墙要 F 90A。',
     'How many minutes a component withstands a standard fire: F 30 / 60 / 90 (DIN 4102, DIN EN 13501). Regulations say '
     'fire-retarding (F 30), highly fire-retarding (F 60), fireproof (F 90); suffix A = non-combustible. Doors T 30 / T 90.',
     ['疏散走廊侧墙，F 30。',
      '防火分区墙，F 90A。',
      '楼梯间通往地下室的门，T 30 自闭门。',
      '走廊墙上的采光玻璃，G 30 或 F 30，玻璃下沿 ≥ 1.80 m。'],
     ['普通办公室之间的轻质隔墙：通常没有耐火要求。',
      '墙的材料是混凝土，不等于它有 F 90：耐火等级还取决于厚度和构造，要标注或计算。'],
     'IFC 有 Pset_WallCommon.FireRating、Pset_DoorCommon.FireRating，标准里就有，但学生模型几乎不填：'
     '70,734 面墙里 816 面有值（集中在 14 个模型），34,966 扇门里 751 扇有值。从材料和厚度只能粗估。',
     '现在的扫描：R30 只要模型里任何一面墙有 FireRating 就判满足，否则判缺数据；R65 把门名里含 T30 / T90 / Brandschutz / fire 的也算作防火门。',
     [q('page_0524', 'The model building regulations (MBO) differentiate requirements for fire resistance into: fire-resistant, highly fire-retarding and fire-retarding building components made of completely non-flammable materials or with just the structural parts made of non-flammable materials'),
      q('page_0528', 'A typical area of application for G-glazing is the openings for lighting installed in corridor walls, which have to be constructed fire-retarding (F 30) as the side walls of escape routes.'),
      q('page_0525', 'Fire compartment walls must be fireproof, structurally stable when exposed to fire and consist of non-combustible materials (F 90A).')])

term('self_closing_door', '自闭防烟门', 'self-closing, smoke-proof door', ['R65'],
     '装有闭门器、开过之后自己关上，关上后烟气不能穿过的门。它把楼梯间和走廊隔开，把超过 30 m 的必要走廊分段，'
     '也用在楼梯间通往地下室、不住人的屋顶空间、车间、商店、储藏间的开口上（T 30 自闭门）。',
     'A door with a closer that shuts itself and stops smoke when closed. Required between stairwells and escape '
     'corridors, to divide escape corridors over 30 m, and on openings from stairwells into cellars, lofts, workshops, stores (T 30).',
     ['楼梯间与每层走廊之间的门。',
      '40 m 长的办公走廊中间那道分段门。',
      '楼梯间通往地下室的 T 30 门。'],
     ['办公室房间门：一般没有自闭要求。',
      '常开的门，没有接火灾报警自动关闭：不满足“自闭”。'],
     'IFC 有 Pset_DoorCommon.SelfClosing 和 SmokeStop，但 34,966 扇门里只有 88 扇填了 SelfClosing。'
     '门的位置可以推（一侧是楼梯间、另一侧是走廊），门本身是否自闭推不出来，只能看属性或类型名。',
     '现在的扫描不读 SelfClosing：R65 在最长走廊 > 30 m 时，只要模型里有一扇带 FireRating 或名字含 Rauch / smoke / Brandschutz / fire / T30 / T90 的门就判满足。',
     [q('page_0529', 'Closures between stairways and corridors legally essential as escape routes and also for the division of legally essential corridors more than 30 m long must be self-closing and smoke-proof'),
      q('page_0133', 'Any openings from stairwells into cellars, uninhabited roof spaces, workshops, shops, storerooms, and similar must be fitted with self-closing doors with a fire resistance rating of 30 minutes.'),
      q('page_0258', 'After 20 m, a smoke-proof self-closing door must be installed.')])

term('combustibility', '材料的燃烧性能', 'combustibility of building materials', ['R21'],
     '建筑材料遇火时的表现，分为不燃（A1、A2）、难燃（B1）、可燃（B2）、易燃（B3）。'
     '混凝土、砖、石材、玻璃、矿物纤维是不燃 A1；木材是可燃 B2。1–3 级以外的建筑，非承重外墙必须用不燃材料，'
     '外墙饰面连同保温层和龙骨要难燃。',
     'How a material behaves in fire: non-combustible (A1, A2), flame-resistant (B1), normally flammable (B2), readily '
     'flammable (B3). Concrete, brick, stone, glass, mineral fibre are A1; timber is B2. Outside classes 1–3, non-load-bearing external walls must be non-combustible.',
     ['钢筋混凝土外墙 → A1 不燃。',
      '砖砌外墙 → A1 不燃。',
      '岩棉外保温 → A1 或 A2。'],
     ['木框架外墙、木饰面 → B2 可燃。',
      'EPS 聚苯外保温 → 通常 B1，要看产品认证。',
      '材料名只写“Default Wall”“Generic 200 mm” → 无法判断。'],
     '材料名在 99% 的墙上都有，但 IFC 不带燃烧等级。要靠材料名对照表推（Beton / concrete → A1，Holz / timber → B2），'
     '德语、英语、厂商名混用，未知名称只能判缺数据。',
     '现在的扫描按材料名关键词把外墙分成混凝土、砌体、木三类，纯木外墙判不满足，其余判满足，不看建筑等级。',
     [q('page_0524', 'and associated building materials, divided, according to their fire behaviour, into non-combustible, flame-resistant, normally flammable and readily flammable.'),
      q('page_0526', 'mortar, concrete, reinforced and pre-stressed concrete, blocks and building boards of mineral composition | A1'),
      q('page_0526', 'External wall claddings, including insulation and support construction, have to be made of flame-resistant materials.')])

term('occupants', '使用人数', 'number of occupants', ['R43', 'R83'],
     '同一时间在一个房间、一层或一栋楼里的人数。出口和疏散路线的宽度按它算（每 150 人 1.0 m），'
     '会议厅、讲演厅的容积也按它算（每人多少 m³）。对有固定座位的厅，人数 = 座位数；对办公楼，大致等于工位数加访客。',
     'How many people are present at once in a room, storey or building. Exit and escape-route widths are sized by it '
     '(1.0 m per 150 people), and so is hall volume per person. Fixed seating: seats; offices: roughly workplaces plus visitors.',
     ['200 座的报告厅 → 200 人，出口总宽至少 200 ÷ 150 × 1.0 ≈ 1.34 m。',
      '每层 40 个工位的办公楼层 → 约 40 人加访客。',
      '120 座的餐厅 → 120 位客人加员工。'],
     ['房间面积 ÷ 某个默认指标得到的数：只能作估计，不是模型里的事实。',
      '没有家具的会议室：座位数不知道，人数判不出来。'],
     'IFC 有 Pset_SpaceOccupancyRequirements（OccupancyNumber 等），但只有 1 个模型、55 个房间填了。只能用家具数推：椅子数 ≈ 座位，桌子数 ≈ 工位。',
     '现在的扫描：R43 不用人数，只看外门的门型和数量；R83 用房间里的椅子数当座位数。',
     [q('page_0187', 'Emergency exits 1.0 m wide per 150 people using them.'),
      q('page_0206', 'Escape routes must have a clear width of min. 1.00 m/150 people'),
      q('page_0495', 'Guideline values are 4 m³/person for speech and 10 m³/person for (concert) music.')])

term('hall_use', '厅的用途：讲话还是音乐', 'hall use: speech or music', ['R83'],
     '一个厅主要用来听讲话（报告、会议、授课）还是听音乐。两者对房间的要求相反：讲话要清晰，混响短，每人约 4 m³；'
     '音乐要丰满，混响长，每人约 10 m³。多功能厅按主要用途定，或按可调声学设计。',
     'Whether a hall is mainly for speech (lectures, meetings) or music. Speech wants short reverberation, about 4 m³ per '
     'person; music wants long reverberation, about 10 m³ per person. Multi-purpose halls follow their main use.',
     ['公司会议室、报告厅、教室 → 讲话。',
      '音乐厅、排练厅 → 音乐。'],
     ['从房间名“Saal”“Halle”“Hall”看不出用途：可能是体育馆、展厅、多功能厅。',
      '音乐厅兼作会议：书中说也可以，但设计基准仍是音乐。'],
     'IFC 没有声学用途属性。只能从房间名（Konferenz、meeting、lecture → 讲话；concert、music、Probe → 音乐）或任务书判断。',
     '现在的扫描把会议室和集会厅都按讲话 4 m³ / 人判，没有区分音乐厅。',
     [q('page_0495', 'Guideline values are 4 m³/person for speech and 10 m³/person for (concert) music. If the volume is too small, this allows too little reverberation.'),
      q('page_0494', 'Because rooms intended for music should be designed for a longer reverberation time, they are normally regarded as less critical with regard to echoes.'),
      q('page_0231', 'Intended for musical performances, but other uses are also possible (congresses, lectures etc.)')])

# ── structure and envelope ──
term('slab_type', '楼板类型', 'slab type', ['R47'],
     '钢筋混凝土楼板的结构形式，决定它能跨多远：实心板 2.5–5.5 m，肋形板 5.0–7.5 m，两者主梁间距最多 12.5 m；'
     '预应力板可以跨到 25 m。办公楼的楼面活荷载一般按 5 kN/m² 加 2 kN/m² 找平层考虑。',
     'The structural form of a concrete slab, which sets its span: solid 2.5–5.5 m, ribbed 5.0–7.5 m (main beams ≤ 12.5 m '
     'apart), pre-stressed up to 25 m. Office floors: 5 kN/m² plus 2 kN/m² for screed.',
     ['20 cm 实心钢筋混凝土板，柱距 5.4 m → 实心板范围内。',
      '下面带肋的楼板，跨 7.2 m → 肋形板。',
      '跨 16 m 的大空间楼板 → 只能是预应力板或钢结构。'],
     ['只知道楼板是混凝土、厚 30 cm：分不出是实心、肋形还是预应力。',
      '钢梁 + 压型钢板组合楼板：不在这三种钢筋混凝土板型里。'],
     'IFC 的 IfcSlab 有材料层和厚度，材料在 95% 的楼板上都有，能分出混凝土还是钢 / 木；'
     '但实心、肋形、预应力 IFC 不区分，只能看类型名（Rippendecke、ribbed、Spannbeton）。跨度可以从柱或承重墙间距推。',
     '现在的扫描 R47 只标出“办公楼有楼板，情形存在”，不判满足或不满足。',
     [q('page_0257', 'Solid reinforced concrete slabs span 2.5–5.5 m, ribbed slabs 5.0–7.5 m, both with a maximum 12.5 m between main beams. Pre-stressed concrete can span up to 25 m with only 0.75 m structural depth'),
      q('page_0255', 'normal 5 KN/m², additional 2 KN/m² for screed (8 cm for floor duct and supply connections)')])

term('insulating_glazing', '中空玻璃 / 双层玻璃', 'insulating or double glazing', ['R44'],
     '两层或更多层玻璃之间隔一层空气或惰性气体的玻璃。双层玻璃单元由两片玻璃在边缘用气密的间隔条连接而成；'
     '三层玻璃更好。采暖房间的外窗至少要用这种玻璃。保温效果用 U 值衡量，新建建筑的窗 U 值上限：'
     '住宅及 > 19 °C 的区域 1.30，12–19 °C 的区域 1.90 W/(m²·K)。',
     'Two or more panes separated by air or gas, sealed at the edge by a spacer; triple glazing is better. Required at '
     'least for external windows of heated rooms. Performance is the U-value: new windows ≤ 1.30 (housing, > 19 °C) or 1.90 (12–19 °C).',
     ['4-16-4 中空玻璃，充氩气，U ≈ 1.1。',
      '三层玻璃，U ≈ 0.7。',
      '两扇窗扇前后叠合的“双层窗”。'],
     ['单层玻璃，U ≈ 5.8。',
      '车库、不采暖楼梯间的单层玻璃窗：不在要求范围内。'],
     'IFC 有 Pset_WindowCommon.ThermalTransmittance（U 值）和 GlazingAreaFraction，35,461 扇窗里约三成填了 U 值。'
     '玻璃层数可能写在材料或类型名里（Isolierverglasung、Zweifach、double）。',
     '现在的扫描读 U 值，U ≤ 3.0 视为至少双层玻璃；没有 U 值的窗判缺数据，不看材料名。',
     [q('page_0111', 'External windows and French windows of heated rooms must be constructed with at least insulating or double glazing.'),
      q('page_0117', 'Double-glazed units normally consist of two panes. These are connected at the edge with an air-tight and gas-tight spacer.'),
      q('page_0111', '2a | external windows, French windows | 1.30 2) | 1.90 2)')])

term('insulation_material', '保温层与高保温材料', 'insulation layer and high-insulation material', ['R95', 'R08'],
     '保温层是专门用来减少传热的材料层，例如矿棉、聚苯板、木纤维板。高保温材料是本身就保温好的砌块，例如加气混凝土砌块、'
     '多孔砖、轻骨料混凝土。混凝土外墙本身不保温，必须加保温层；单层砌体外墙要么用高保温砌块，要么也加保温层。',
     'An insulation layer is a layer made to cut heat flow (mineral wool, EPS, wood fibre). A high-insulation material '
     'insulates by itself (aerated blocks, porous brick, lightweight concrete). Concrete external walls need an added layer; '
     'single-leaf masonry needs high-insulation blocks or an added layer.',
     ['混凝土墙 + 16 cm 外保温（ETICS）。',
      '36.5 cm 加气混凝土砌块单层外墙。',
      '夹心墙：内叶砌体 + 保温层 + 空气层 + 外叶砖。'],
     ['普通实心砖或灰砂砖单层外墙，没有保温层。',
      '20 cm 混凝土外墙，只有内外抹灰。',
      '材料层叫“Default Wall”“Basic Wall 300”：看不出有没有保温。'],
     'IFC 有材料层（IfcMaterialLayerSet），99% 的墙都带材料名，但没有导热系数，也不标哪一层是保温层。'
     '要靠材料名推：Dämmung、insulation、Mineralwolle、EPS → 保温层；Porenbeton、Ytong、aerated、Poroton → 高保温砌块。',
     '现在的扫描按材料名关键词判断：R08 看混凝土外墙有没有保温层；R95 看单层砌体外墙的材料名是否属于高保温砌块，不属于判缺数据。',
     [q('page_0090', 'Solid concrete walls can be used as external walls only with an additional thermal insulation layer.'),
      q('page_0087', 'can only be built with materials with high thermal insulation value (e.g. aerated blocks) and special thermally insulated mortars and plasters.'),
      q('page_0087', 'Single-leaf walls with additional insulation layers → ③ – ⑥ (external, internal insulation → Building physics, p. 471 ff.) are therefore a common alternative.')])

term('door_clear_width', '门的净宽与洞口宽度', 'clear opening width vs. wall opening', ['R07', 'R42'],
     '门洞宽度是墙上留的洞，按 125 mm 的模数，例如 875、1000 mm；净宽是门扇开到 90° 后门框之间人真正能通过的宽度，'
     '要扣掉门框和门扇厚度，通常比洞口小 3–5 cm。无障碍的 0.90 m、最小通行宽度 55 cm 都指净宽。',
     'The wall opening is the hole in the wall on a 125 mm module (875, 1000 mm); the clear width is what a person can '
     'pass between the frames with the leaf at 90°, typically 3–5 cm less. Accessibility (0.90 m) and the 55 cm minimum refer to clear width.',
     ['洞口 875 mm 的标准门：净宽约 841 mm，达不到无障碍 0.90 m。',
      '洞口 1000 mm 的门：净宽约 966 mm，满足 0.90 m。'],
     ['IFC 里 OverallWidth = 0.90 m 的门：这通常是名义宽度或洞口宽度，净宽可能只有 0.86 m。',
      '双扇门两扇的总宽：无障碍要求看的是常用的那一扇能开出的净宽。'],
     'IFC 的 IfcDoor 有 OverallWidth / OverallHeight，指的是洞口或门的外框尺寸。净宽要扣掉门框（IfcDoorLiningProperties 的厚度），'
     '而门框参数学生模型基本没有。实际做法是按 DIN 18100 表从洞口宽度推净宽。',
     '现在的扫描用 OverallWidth 当净宽：R07 要求 ≥ 0.885 m；R42 看 OverallWidth 是否接近 125 mm 的整数倍。',
     [q('page_0126', 'In order to determine the door width, the frame detail has to be taken into account in the calculation of the structural opening'),
      q('page_0126', '4 | 875 | 2000 | 860 | 1985 | 834 | 1972 | 841 | 1983'),
      q('page_0126', '5 | 1000 | 2000 | 985 | 1985 | 959 | 1972 | 966 | 1983'),
      q('page_0125', 'Minimum clear width for walking through is 55 cm.')])


# ───────────────────────── verify + write ─────────────────────────
def main():
    db = sqlite3.connect(os.path.join(ROOT, 'data', 'neufert', 'embeddings.sqlite'))
    bad, n = [], 0
    for t in T:
        for b in t['basis']:
            n += 1
            rows = [c for (c,) in db.execute('select content from embeddings where page=?', (b['page'],))]
            if not any(b['quote'] in c for c in rows):
                bad.append((t['id'], b['page'], b['quote'][:90]))
    if bad:
        for x in bad:
            print('NOT VERBATIM:', x)
        sys.exit(1)
    ids = [t['id'] for t in T]
    assert len(ids) == len(set(ids))
    json.dump({'terms': T}, open(OUT, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    print(f'{len(T)} terms, {n} quotes all verbatim → {OUT}')


if __name__ == '__main__':
    main()
