"""Generates the design documents from one source: docs/transitions.md, the UML state
diagram (Graphviz source + PNG) and the BPMN process (.bpmn + PNG).

Run from the repository root:  python docs/tools/build_docs.py
Requires: Graphviz `dot` and matplotlib (development tools, not needed by the service).
"""

import subprocess
import textwrap
from pathlib import Path
from xml.sax.saxutils import escape

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import Circle, FancyBboxPatch, Polygon, Rectangle

ROOT = Path(__file__).resolve().parents[2]
DOCS = ROOT / "docs"

# ---------------------------------------------------------------- states
STATES = [
    ("new", "Новое", "Обращение зарегистрировано и ждёт проверки диспетчером.", "initial"),
    ("returned", "Возвращено", "Обращение возвращено жителю для дополнения.", ""),
    ("assigned", "Назначено", "Назначены мастер и подрядчик; выполняются осмотр и подтверждение выезда.", ""),
    ("awaiting_approval", "Ожидает согласования", "Смета выше 30 000 ₽ ждёт решения диспетчера.", ""),
    ("awaiting_confirmation", "Ожидает подтверждения", "План работ отправлен жителю; действует срок 3 дня.", ""),
    ("in_progress", "В работе", "Житель подтвердил план, подрядчик выполняет работы.", ""),
    ("completed", "Выполнено", "Работы выполнены; обращение закрыто (успешное завершение).", "final"),
    ("rejected", "Отклонено", "Обращение или смета отклонены диспетчером (отказ).", "final"),
    ("cancelled", "Отменено", "Житель отменил обращение (отмена).", "final"),
    ("expired", "Закрыто по сроку", "Житель не подтвердил план за 3 дня (закрытие по сроку).", "final"),
]

# (from, action, role, condition, to). Condition "true" means no guard.
TRANSITIONS = [
    ("new", "assign", "dispatcher", "переданы master и contractor", "assigned"),
    ("new", "return", "dispatcher", "указан comment", "returned"),
    ("new", "reject", "dispatcher", "указан comment", "rejected"),
    ("new", "cancel", "resident", "true", "cancelled"),
    ("returned", "resubmit", "resident", "true", "new"),
    ("returned", "cancel", "resident", "true", "cancelled"),
    ("assigned", "inspect", "master", "contractor_confirmed = false", "assigned"),
    ("assigned", "inspect", "master", "contractor_confirmed = true AND estimate ≤ 30000", "awaiting_confirmation"),
    ("assigned", "inspect", "master", "contractor_confirmed = true AND estimate > 30000", "awaiting_approval"),
    ("assigned", "confirm_visit", "contractor", "inspection_result не заполнен", "assigned"),
    ("assigned", "confirm_visit", "contractor", "inspection_result заполнен AND estimate ≤ 30000", "awaiting_confirmation"),
    ("assigned", "confirm_visit", "contractor", "inspection_result заполнен AND estimate > 30000", "awaiting_approval"),
    ("assigned", "cancel", "resident", "true", "cancelled"),
    ("awaiting_approval", "approve", "dispatcher", "true", "awaiting_confirmation"),
    ("awaiting_approval", "reject_estimate", "dispatcher", "указан comment", "rejected"),
    ("awaiting_approval", "cancel", "resident", "true", "cancelled"),
    ("awaiting_confirmation", "confirm", "resident", "true", "in_progress"),
    ("awaiting_confirmation", "expire", "system", "таймер: 3 дня истёк", "expired"),
    ("awaiting_confirmation", "cancel", "resident", "true", "cancelled"),
    ("in_progress", "complete_work", "contractor", "true", "completed"),
]


def write_transitions_markdown() -> None:
    lines = [
        "# Таблица переходов обращения",
        "",
        "Условия вычисляются по значениям полей **после** записи данных действия.",
        "Порог сметы: 30 000 ₽. Срок подтверждения: 3 дня (таймер обрабатывается ролью system).",
        "",
        "| Текущее состояние | Действие | Роль | Условие перехода | Новое состояние |",
        "|---|---|---|---|---|",
    ]
    for src, action, role, cond, dst in TRANSITIONS:
        lines.append(f"| {src} | {action} | {role} | {cond} | {dst} |")
    lines += ["", "## Состояния", "", "| Код | Название | Описание |", "|---|---|---|"]
    for code, name, desc, _ in STATES:
        lines.append(f"| {code} | {name} | {desc} |")
    (DOCS / "transitions.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


def write_state_diagram() -> None:
    out = ["digraph appeal_states {",
           '  rankdir=LR; fontname="DejaVu Sans"; node [fontname="DejaVu Sans" fontsize=11];',
           '  edge [fontname="DejaVu Sans" fontsize=9];',
           '  __start [shape=circle, style=filled, fillcolor=black, width=0.25, label=""];']
    for code, name, _, kind in STATES:
        if kind == "final":
            out.append(f'  {code} [shape=doublecircle, width=1.2, label="{name}\\n({code})"];')
        else:
            out.append(f'  {code} [shape=box, style="rounded,filled", fillcolor="#EEF4FB", label="{name}\\n({code})"];')
    out.append("  __start -> new;")
    for src, action, _, cond, dst in TRANSITIONS:
        label = f"{action} [{cond}]".replace('"', "'")
        out.append(f'  {src} -> {dst} [label="{label}"];')
    out.append("}")
    src_path = DOCS / "states" / "state_diagram.dot"
    src_path.write_text("\n".join(out) + "\n", encoding="utf-8")
    subprocess.run(["dot", "-Tpng", "-Gdpi=130", str(src_path), "-o",
                    str(DOCS / "states" / "state_diagram.png")], check=True)


# ---------------------------------------------------------------- BPMN
# Pools and lanes (y grows downwards, as in the picture)
POOLS = {
    "resident": {"name": "Житель", "y0": 30, "y1": 180},
    "org": {"name": "Управляющая компания", "y0": 200, "y1": 740},
    "contractor": {"name": "Подрядчик", "y0": 790, "y1": 940},
}
LANES = [
    ("lane_dispatcher", "Диспетчер", "org", 200, 470),
    ("lane_master", "Мастер", "org", 470, 580),
    ("lane_system", "Система", "org", 580, 740),
]
POOL_X0, POOL_X1 = 30, 2600
LANE_X0 = 110

# node: id, kind, name, x, y, container (lane id or pool id), extra
NODES = [
    # resident pool
    ("rStart1", "startEvent", "Возникла проблема", 120, 105, "resident", {}),
    ("rSubmit", "userTask", "Подать обращение", 230, 105, "resident", {}),
    ("rEnd1", "endEvent", "Обращение передано", 360, 105, "resident", {}),
    ("rMs2", "msgStart", "Запрос дополнений", 490, 105, "resident", {}),
    ("rResubmit", "userTask", "Дополнить обращение", 610, 105, "resident", {}),
    ("rEnd2", "endEvent", "Дополнение передано", 740, 105, "resident", {}),
    ("rMs3", "msgStart", "План работ", 870, 105, "resident", {}),
    ("rConfirm", "userTask", "Подтвердить план работ", 990, 105, "resident", {}),
    ("rEnd3", "endEvent", "Подтверждение передано", 1120, 105, "resident", {}),
    ("rStart4", "startEvent", "Житель решил отменить", 1250, 105, "resident", {}),
    ("rCancel", "userTask", "Отменить обращение", 1370, 105, "resident", {}),
    ("rEnd4", "endEvent", "Отмена передана", 1500, 105, "resident", {}),
    # organisation: dispatcher lane
    ("oStart", "msgStart", "Получено обращение", 300, 330, "lane_dispatcher", {}),
    ("oResubStart", "msgStart", "Дополнения получены", 300, 410, "lane_dispatcher", {}),
    ("M1", "xor", "", 420, 330, "lane_dispatcher", {}),
    ("oCheck", "userTask", "Проверить обращение", 540, 330, "lane_dispatcher", {}),
    ("X1", "xor", "", 660, 330, "lane_dispatcher", {}),
    ("oReject", "userTask", "Отклонить обращение", 790, 262, "lane_dispatcher", {}),
    ("eRej1", "endEvent", "Отклонено", 930, 262, "lane_dispatcher", {}),
    ("oReturn", "sendTask", "Вернуть обращение на доработку", 790, 410, "lane_dispatcher", {}),
    ("eRet", "endEvent", "Возвращено", 930, 410, "lane_dispatcher", {}),
    ("oAssign", "userTask", "Назначить мастера и подрядчика", 830, 330, "lane_dispatcher", {}),
    ("F1", "and", "", 960, 330, "lane_dispatcher", {}),
    ("oReqVisit", "sendTask", "Запросить выезд подрядчика", 1080, 410, "lane_dispatcher", {}),
    ("oWaitVisit", "msgCatch", "Подтверждение выезда", 1200, 410, "lane_dispatcher", {}),
    ("J1", "and", "", 1320, 330, "lane_dispatcher", {}),
    ("X2", "xor", "", 1420, 330, "lane_dispatcher", {}),
    ("oApprove", "userTask", "Согласовать смету", 1540, 410, "lane_dispatcher", {}),
    ("X3", "xor", "", 1660, 410, "lane_dispatcher", {}),
    ("oRejectEst", "userTask", "Отклонить смету", 1660, 262, "lane_dispatcher", {}),
    ("eRej2", "endEvent", "Отклонено", 1790, 262, "lane_dispatcher", {}),
    ("M2", "xor", "", 1760, 330, "lane_dispatcher", {}),
    ("oSendPlan", "sendTask", "Отправить план работ жителю", 1880, 330, "lane_dispatcher", {}),
    # organisation: master lane
    ("oInspect", "userTask", "Провести осмотр", 1160, 530, "lane_master", {}),
    # organisation: system lane
    ("EG", "evGateway", "", 1990, 660, "lane_system", {}),
    ("eCatchConfirm", "msgCatch", "Подтверждение жителя", 2110, 610, "lane_system", {}),
    ("eTimer", "timer", "3 дня", 2110, 670, "lane_system", {}),
    ("eCatchCancel", "msgCatch", "Отмена жителем", 2110, 725, "lane_system", {}),
    ("oTransfer", "serviceTask", "Передать работы подрядчику", 2250, 610, "lane_system", {}),
    ("oWaitDone", "msgCatch", "Работы выполнены", 2390, 610, "lane_system", {}),
    ("eCompleted", "endEvent", "Выполнено", 2510, 610, "lane_system", {}),
    ("sTimerClose", "serviceTask", "Закрыть обращение по сроку", 2250, 690, "lane_system", {}),
    ("eExpired", "endEvent", "Закрыто по сроку", 2510, 690, "lane_system", {}),
    ("eCancelled", "endEvent", "Отменено", 2510, 725, "lane_system", {}),
    # contractor pool
    ("cMs1", "msgStart", "Запрос на выезд", 300, 865, "contractor", {}),
    ("cConfirm", "userTask", "Подтвердить выезд", 430, 865, "contractor", {}),
    ("cEnd1", "endEvent", "Выезд подтверждён", 560, 865, "contractor", {}),
    ("cMs2", "msgStart", "Передача работ", 700, 865, "contractor", {}),
    ("cWork", "userTask", "Выполнить работы", 830, 865, "contractor", {}),
    ("cEnd2", "endEvent", "Работы выполнены", 960, 865, "contractor", {}),
]

# sequence flow: id, source, target, name, waypoints (None = automatic elbow)
SEQ = [
    ("f1", "oStart", "M1", "", None),
    ("f2", "oResubStart", "M1", "", [(318, 410), (420, 410), (420, 348)]),
    ("f3", "M1", "oCheck", "", None),
    ("f4", "oCheck", "X1", "", None),
    ("f5", "X1", "oReject", "Нет: вне компетенции", [(685, 330), (710, 330), (710, 262), (735, 262)]),
    ("f6", "X1", "oReturn", "Нет: не хватает данных", [(660, 355), (660, 410), (735, 410)]),
    ("f7", "X1", "oAssign", "Да", None),
    ("f8", "oReject", "eRej1", "", None),
    ("f9", "oReturn", "eRet", "", None),
    ("f10", "oAssign", "F1", "", None),
    ("f11", "F1", "oReqVisit", "", None),
    ("f12", "F1", "oInspect", "", None),
    ("f13", "oReqVisit", "oWaitVisit", "", None),
    ("f14", "oWaitVisit", "J1", "", None),
    ("f15", "oInspect", "J1", "", [(1215, 530), (1320, 530), (1320, 355)]),
    ("f16", "J1", "X2", "", None),
    ("f17", "X2", "M2", "Смета ≤ 30 000 ₽", None),
    ("f18", "X2", "oApprove", "Смета > 30 000 ₽", [(1420, 355), (1420, 410), (1515, 410)]),
    ("f19", "oApprove", "X3", "", None),
    ("f20", "X3", "M2", "Да", [(1685, 410), (1760, 410), (1760, 355)]),
    ("f21", "X3", "oRejectEst", "Нет", [(1660, 385), (1660, 292)]),
    ("f22", "oRejectEst", "eRej2", "", None),
    ("f23", "M2", "oSendPlan", "", None),
    ("f24", "oSendPlan", "EG", "", [(1880, 360), (1880, 660), (1972, 660)]),
    ("f25", "EG", "eCatchConfirm", "Подтвердил", [(2015, 660), (2060, 660), (2060, 610), (2092, 610)]),
    ("f26", "EG", "eTimer", "Срок 3 дня", [(2015, 660), (2060, 660), (2060, 670), (2092, 670)]),
    ("f27", "EG", "eCatchCancel", "Отменил", [(2015, 660), (2060, 660), (2060, 725), (2092, 725)]),
    ("f28", "eCatchConfirm", "oTransfer", "", None),
    ("f29", "oTransfer", "oWaitDone", "", None),
    ("f30", "oWaitDone", "eCompleted", "", None),
    ("f31", "eTimer", "sTimerClose", "", None),
    ("f32", "sTimerClose", "eExpired", "", None),
    ("f33", "eCatchCancel", "eCancelled", "", None),
    ("f34", "rStart1", "rSubmit", "", None),
    ("f35", "rSubmit", "rEnd1", "", None),
    ("f36", "rMs2", "rResubmit", "", None),
    ("f37", "rResubmit", "rEnd2", "", None),
    ("f38", "rMs3", "rConfirm", "", None),
    ("f39", "rConfirm", "rEnd3", "", None),
    ("f40", "rStart4", "rCancel", "", None),
    ("f41", "rCancel", "rEnd4", "", None),
    ("f42", "cMs1", "cConfirm", "", None),
    ("f43", "cConfirm", "cEnd1", "", None),
    ("f44", "cMs2", "cWork", "", None),
    ("f45", "cWork", "cEnd2", "", None),
]
# message flow: id, source, target, name, waypoints
MSG = [
    ("m1", "rSubmit", "oStart", [(230, 123), (230, 330), (282, 330)]),
    ("m2", "oReturn", "rMs2", [(765, 380), (490, 123)]),
    ("m3", "rResubmit", "oResubStart", [(610, 123), (300, 410)]),
    ("m4", "oReqVisit", "cMs1", [(1080, 440), (1080, 765), (300, 765), (300, 847)]),
    ("m5", "cConfirm", "oWaitVisit", [(430, 847), (430, 775), (1240, 775), (1240, 410), (1218, 410)]),
    ("m6", "oSendPlan", "rMs3", [(1880, 300), (1880, 190), (870, 190), (870, 123)]),
    ("m7", "rConfirm", "eCatchConfirm", [(990, 123), (990, 182), (2080, 182), (2080, 610), (2092, 610)]),
    ("m8", "rCancel", "eCatchCancel", [(1370, 123), (1370, 160), (2050, 160), (2050, 725), (2092, 725)]),
    ("m9", "oTransfer", "cMs2", [(2250, 580), (2250, 570), (700, 570), (700, 847)]),
    ("m10", "cWork", "oWaitDone", [(830, 847), (830, 755), (2390, 755), (2390, 628)]),
]


SEQ_LABELS = {
    "f5": (560, 250, "left"),
    "f6": (560, 425, "left"),
    "f7": (690, 322, "left"),
    "f17": (1450, 318, "left"),
    "f18": (1412, 398, "right"),
    "f20": (1700, 402, "left"),
    "f21": (1668, 330, "left"),
    "f25": (1998, 596, "left"),
    "f26": (1998, 705, "left"),
    "f27": (1998, 738, "left"),
}
# system-lane catch events: labels are drawn above the symbol to keep them apart
LABEL_ABOVE = {"eCatchConfirm", "eTimer", "eCatchCancel"}


def _node_index() -> dict:
    return {n[0]: n for n in NODES}


def _size(kind: str) -> tuple[float, float]:
    if kind in ("userTask", "sendTask", "serviceTask"):
        return 110, 60
    if kind in ("xor", "and"):
        return 50, 50
    if kind == "evGateway":
        return 50, 50
    return 36, 36


def _auto_points(src: tuple, tgt: tuple) -> list[tuple[float, float]]:
    sw, sh = _size(src[1])
    tw, th = _size(tgt[1])
    sx, sy, tx, ty = src[3], src[4], tgt[3], tgt[4]
    if abs(sy - ty) < 2 and tx >= sx:
        return [(sx + sw / 2, sy), (tx - tw / 2, ty)]
    mx = (sx + sw / 2 + tx - tw / 2) / 2
    if tx < sx:  # backward flow: leave downwards and come back from below
        return [(sx, sy + sh / 2), (sx, sy + sh / 2 + 25), (tx, sy + sh / 2 + 25), (tx, ty + th / 2)]
    return [(sx + sw / 2, sy), (mx, sy), (mx, ty), (tx - tw / 2, ty)]


def _points_for_seq(index: dict) -> list[tuple[str, str, str, str, list]]:
    out = []
    for fid, src, tgt, name, pts in SEQ:
        pts = pts or _auto_points(index[src], index[tgt])
        out.append((fid, src, tgt, name, pts))
    return out


def _bpmn_element(node: tuple, incoming: dict, outgoing: dict) -> str:
    nid, kind, name, *_ = node
    inc = "".join(f"<bpmn:incoming>{f}</bpmn:incoming>" for f in incoming.get(nid, []))
    out = "".join(f"<bpmn:outgoing>{f}</bpmn:outgoing>" for f in outgoing.get(nid, []))
    label = escape(name)
    name_attr = f' name="{label}"' if label else ""
    if kind == "startEvent":
        return f'<bpmn:startEvent id="{nid}"{name_attr}>{out}</bpmn:startEvent>'
    if kind == "msgStart":
        return (f'<bpmn:startEvent id="{nid}"{name_attr}>{out}'
                f'<bpmn:messageEventDefinition id="{nid}_def"/></bpmn:startEvent>')
    if kind == "endEvent":
        return f'<bpmn:endEvent id="{nid}"{name_attr}>{inc}</bpmn:endEvent>'
    if kind == "msgCatch":
        return (f'<bpmn:intermediateCatchEvent id="{nid}"{name_attr}>{inc}{out}'
                f'<bpmn:messageEventDefinition id="{nid}_def"/></bpmn:intermediateCatchEvent>')
    if kind == "timer":
        return (f'<bpmn:intermediateCatchEvent id="{nid}"{name_attr}>{inc}{out}'
                f'<bpmn:timerEventDefinition id="{nid}_def"><bpmn:timeDuration>P3D</bpmn:timeDuration>'
                f'</bpmn:timerEventDefinition></bpmn:intermediateCatchEvent>')
    if kind in ("userTask", "sendTask", "serviceTask"):
        tag = {"userTask": "userTask", "sendTask": "sendTask", "serviceTask": "serviceTask"}[kind]
        return f'<bpmn:{tag} id="{nid}"{name_attr}>{inc}{out}</bpmn:{tag}>'
    if kind == "xor":
        return f'<bpmn:exclusiveGateway id="{nid}"{name_attr}>{inc}{out}</bpmn:exclusiveGateway>'
    if kind == "and":
        return f'<bpmn:parallelGateway id="{nid}"{name_attr}>{inc}{out}</bpmn:parallelGateway>'
    if kind == "evGateway":
        return f'<bpmn:eventBasedGateway id="{nid}"{name_attr}>{inc}{out}</bpmn:eventBasedGateway>'
    raise ValueError(kind)


def _bpmn_xml() -> str:
    index = _node_index()
    seq = _points_for_seq(index)
    incoming: dict = {}
    outgoing: dict = {}
    for fid, src, tgt, _, _ in seq:
        outgoing.setdefault(src, []).append(fid)
        incoming.setdefault(tgt, []).append(fid)
    process_ids = {"resident": "procResident", "org": "procOrg", "contractor": "procContractor"}

    def nodes_of(container: str) -> list:
        return [n for n in NODES if n[5] == container]

    procs = []
    for pool_key, proc_id in process_ids.items():
        body = []
        if pool_key == "org":
            lane_xml = []
            for lid, lname, _, _, _ in LANES:
                refs = "".join(f"<bpmn:flowNodeRef>{n[0]}</bpmn:flowNodeRef>" for n in nodes_of(lid))
                lane_xml.append(f'<bpmn:lane id="{lid}" name="{escape(lname)}">{refs}</bpmn:lane>')
            body.append(f'<bpmn:laneSet id="laneSet_org">{"".join(lane_xml)}</bpmn:laneSet>')
            members = [n for n in NODES if n[5].startswith("lane_")]
        else:
            members = nodes_of(pool_key)
        for n in members:
            body.append(_bpmn_element(n, incoming, outgoing))
        member_ids = {m[0] for m in members}
        for fid, src, tgt, name, _ in seq:
            if src in member_ids and tgt in member_ids:
                nm = f' name="{escape(name)}"' if name else ""
                body.append(f'<bpmn:sequenceFlow id="{fid}" sourceRef="{src}" targetRef="{tgt}"{nm}/>')
        procs.append(f'<bpmn:process id="{proc_id}" isExecutable="false">{"".join(body)}</bpmn:process>')

    participants = (
        '<bpmn:participant id="pResident" name="Житель" processRef="procResident"/>'
        '<bpmn:participant id="pOrg" name="Управляющая компания" processRef="procOrg"/>'
        '<bpmn:participant id="pContractor" name="Подрядчик" processRef="procContractor"/>'
    )
    msg_xml = "".join(
        f'<bpmn:messageFlow id="{mid}" sourceRef="{s}" targetRef="{t}"/>' for mid, s, t, _ in MSG
    )
    collab = f'<bpmn:collaboration id="collab">{participants}{msg_xml}</bpmn:collaboration>'
    return _wrap_definitions(collab, "".join(procs), seq, index)


def _shape(id_: str, el: str, x: float, y: float, w: float, h: float, extra: str = "") -> str:
    return (f'<bpmndi:BPMNShape id="{id_}_di" bpmnElement="{el}"{extra}>'
            f'<dc:Bounds x="{x:.0f}" y="{y:.0f}" width="{w:.0f}" height="{h:.0f}"/></bpmndi:BPMNShape>')


def _edge(id_: str, el: str, pts: list) -> str:
    wp = "".join(f'<di:waypoint x="{x:.0f}" y="{y:.0f}"/>' for x, y in pts)
    return f'<bpmndi:BPMNEdge id="{id_}_di" bpmnElement="{el}">{wp}</bpmndi:BPMNEdge>'


def _wrap_definitions(collab: str, procs: str, seq: list, index: dict) -> str:
    shapes = []
    for key, pool in POOLS.items():
        pid = {"resident": "pResident", "org": "pOrg", "contractor": "pContractor"}[key]
        shapes.append(_shape(pid, pid, POOL_X0, pool["y0"], POOL_X1 - POOL_X0,
                             pool["y1"] - pool["y0"], ' isHorizontal="true"'))
    for lid, _, _, y0, y1 in LANES:
        shapes.append(_shape(lid, lid, LANE_X0, y0, POOL_X1 - LANE_X0, y1 - y0,
                             ' isHorizontal="true"'))
    for n in NODES:
        w, h = _size(n[1])
        shapes.append(_shape(n[0], n[0], n[3] - w / 2, n[4] - h / 2, w, h))
    edges = [_edge(fid, fid, pts) for fid, _, _, _, pts in seq]
    for mid, s, t, pts in MSG:
        edges.append(_edge(mid, mid, pts))
    diagram = (f'<bpmndi:BPMNDiagram id="diagram"><bpmndi:BPMNPlane id="plane" bpmnElement="collab">'
               f'{"".join(shapes)}{"".join(edges)}</bpmndi:BPMNPlane></bpmndi:BPMNDiagram>')
    return ('<?xml version="1.0" encoding="UTF-8"?>\n'
            '<bpmn:definitions xmlns:bpmn="http://www.omg.org/spec/BPMN/20100524/MODEL" '
            'xmlns:bpmndi="http://www.omg.org/spec/BPMN/20100524/DI" '
            'xmlns:dc="http://www.omg.org/spec/DD/20100524/DC" '
            'xmlns:di="http://www.omg.org/spec/DD/20100524/DI" '
            'id="definitions" targetNamespace="http://example.org/appeal" '
            'exporter="build_docs.py">'
            f'{collab}{procs}{diagram}</bpmn:definitions>\n')


def write_bpmn() -> None:
    (DOCS / "bpmn" / "process.bpmn").write_text(_bpmn_xml(), encoding="utf-8")


# --------------------------------------------------------------- BPMN picture
def draw_bpmn_png() -> None:
    fig = plt.figure(figsize=(26.4, 9.6), dpi=100)
    ax = fig.add_axes([0, 0, 1, 1])
    ax.set_xlim(0, 2640)
    ax.set_ylim(960, 0)
    ax.axis("off")
    for pool in POOLS.values():
        ax.add_patch(Rectangle((POOL_X0, pool["y0"]), POOL_X1 - POOL_X0, pool["y1"] - pool["y0"],
                               fill=False, lw=1.6, ec="#333"))
        ax.add_patch(Rectangle((POOL_X0, pool["y0"]), 80, pool["y1"] - pool["y0"],
                               fc="#DDE3EA", ec="#333", lw=1.6))
        ax.text(POOL_X0 + 40, (pool["y0"] + pool["y1"]) / 2, pool["name"], rotation=90,
                ha="center", va="center", fontsize=12, weight="bold")
    for _, lname, _, y0, y1 in LANES:
        ax.add_patch(Rectangle((LANE_X0, y0), POOL_X1 - LANE_X0, y1 - y0, fill=False, ec="#666", lw=1))
        ax.text(LANE_X0 + 40, (y0 + y1) / 2, lname, rotation=90, ha="center", va="center",
                fontsize=10, color="#222")
    index = _node_index()
    seq = _points_for_seq(index)

    for fid, src, tgt, name, pts in seq:
        xs, ys = zip(*pts)
        ax.plot(xs, ys, color="#222", lw=1.2, zorder=2)
        ax.annotate("", xy=pts[-1], xytext=pts[-2],
                    arrowprops={"arrowstyle": "-|>", "color": "#222", "lw": 1.2}, zorder=3)
        if name:
            lx, ly, ha = SEQ_LABELS.get(fid, (*pts[len(pts) // 2], "left"))
            ax.text(lx, ly, name, fontsize=8, color="#111", zorder=5, ha=ha, va="center",
                    bbox={"fc": "white", "ec": "none", "pad": 0.5})
    for mid, s, t, pts in MSG:
        xs, ys = zip(*pts)
        ax.plot(xs, ys, color="#1f5fa8", lw=1.2, ls=(0, (6, 4)), zorder=2)
        ax.annotate("", xy=pts[-1], xytext=pts[-2],
                    arrowprops={"arrowstyle": "-|>", "color": "#1f5fa8", "lw": 1.2, "ls": (0, (6, 4))},
                    zorder=3)
        ax.add_patch(Circle(pts[0], 4, fc="white", ec="#1f5fa8", lw=1.2, zorder=4))

    for nid, kind, name, x, y, _, _ in NODES:
        _draw_node(ax, kind, name, x, y)
    fig.savefig(DOCS / "bpmn" / "process.png", dpi=100)
    plt.close(fig)


def diamond(x: float, y: float, half: float = 25) -> Polygon:
    pts = [(x, y - half), (x + half, y), (x, y + half), (x - half, y)]
    return Polygon(pts, closed=True, fc="#FFF", ec="#222", lw=1.4, zorder=4)


LABEL_NODE_NAMES = {"Подтверждение жителя", "3 дня", "Отмена жителем"}


def _draw_node(ax, kind: str, name: str, x: float, y: float) -> None:
    if kind in ("userTask", "sendTask", "serviceTask"):
        face = {"userTask": "#FFFFFF", "sendTask": "#E3F0FF", "serviceTask": "#FFF6DB"}[kind]
        ax.add_patch(FancyBboxPatch((x - 55, y - 30), 110, 60, boxstyle="round,pad=0,rounding_size=8",
                                    fc=face, ec="#222", lw=1.3, zorder=4))
        ax.text(x, y, textwrap.fill(name, 17), ha="center", va="center", fontsize=8.2, zorder=5)
        return
    if kind in ("startEvent", "msgStart"):
        ax.add_patch(Circle((x, y), 18, fc="white", ec="#222", lw=1.5, zorder=4))
    elif kind == "endEvent":
        ax.add_patch(Circle((x, y), 18, fc="white", ec="#222", lw=4, zorder=4))
    elif kind == "msgCatch":
        ax.add_patch(Circle((x, y), 18, fc="white", ec="#222", lw=1.5, zorder=4))
        ax.add_patch(Circle((x, y), 14, fc="none", ec="#222", lw=0.8, zorder=4))
    elif kind == "timer":
        ax.add_patch(Circle((x, y), 18, fc="white", ec="#222", lw=1.5, zorder=4))
        ax.plot([x, x], [y, y - 10], color="#222", lw=1.2, zorder=5)
        ax.plot([x, x + 7], [y, y], color="#222", lw=1.2, zorder=5)
    elif kind in ("xor", "and", "evGateway"):
        ax.add_patch(diamond(x, y))
        symbol = {"xor": "X", "and": "+", "evGateway": "o"}[kind]
        if kind == "evGateway":
            ax.add_patch(Circle((x, y), 12, fc="none", ec="#222", lw=1, zorder=5))
        else:
            ax.text(x, y, symbol, ha="center", va="center", fontsize=14, weight="bold", zorder=5)
    if name and name in LABEL_NODE_NAMES:
        ax.text(x, y - 24, textwrap.fill(name, 16), ha="center", va="bottom", fontsize=7.8, zorder=5,
                bbox={"fc": "white", "ec": "none", "pad": 0.6, "alpha": 0.85})
    elif name:
        ax.text(x, y + 30, textwrap.fill(name, 16), ha="center", va="top", fontsize=7.8, zorder=5,
                bbox={"fc": "white", "ec": "none", "pad": 0.6, "alpha": 0.85})


def main() -> None:
    (DOCS / "bpmn").mkdir(parents=True, exist_ok=True)
    (DOCS / "states").mkdir(parents=True, exist_ok=True)
    write_transitions_markdown()
    write_state_diagram()
    write_bpmn()
    draw_bpmn_png()
    print("docs generated")


if __name__ == "__main__":
    main()
