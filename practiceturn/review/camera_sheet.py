"""Render the stage camera check as a print-ready rehearsal handoff."""

from xml.etree import ElementTree as ET

from practiceturn.review.handouts import _page, _rows


def _point(group, x, y, caption, ink):
    ET.SubElement(group, "circle", cx=str(x), cy=str(y), r=".16", fill=ink)
    text = ET.SubElement(group, "text", x=str(x + .22), y=str(y - .08),
                         fill=ink, attrib={"font-size": ".24", "font-family": "sans-serif"})
    text.text = caption


def _camera_diagram(plan):
    width, depth = plan["floor"]
    camera = plan["camera"]
    root = ET.Element("svg", xmlns="http://www.w3.org/2000/svg",
                      viewBox=" ".join(map(str, plan["bounds"])),
                      role="img", attrib={"aria-label": "试拍交接用舞台平面图"})
    ET.SubElement(root, "rect", x="0", y="0", width=str(width), height=str(depth),
                  fill="#f2f0e3", stroke="#405c4d", attrib={"stroke-width": ".055"})
    grid = ET.SubElement(root, "g", attrib={"stroke": "#c6cdbf", "stroke-width": ".025"})
    for x in range(1, int(width) + 1):
        ET.SubElement(grid, "line", x1=str(x), y1="0", x2=str(x), y2=str(depth))
    for y in range(1, int(depth) + 1):
        ET.SubElement(grid, "line", x1="0", y1=str(y), x2=str(width), y2=str(y))
    ET.SubElement(root, "polygon", points=" ".join(f"{x},{y}" for x, y in plan["cover"]),
                  fill="#95baa2", stroke="#44735b", attrib={"fill-opacity": ".5", "stroke-width": ".04"})
    _point(root, camera["x"], camera["y"], camera["name"], "#724532")
    for index, mark in enumerate(plan["marks"], 1):
        _point(root, mark["x"], mark["y"], str(index),
               "#245239" if mark["result"] == "可入镜" else "#7d3828")
    return ET.tostring(root, encoding="unicode")


def _cues_by_role(scene, plan):
    lines = {line.id: line for line in scene.lines}
    for role in plan["roles"]:
        if not role["misses"]:
            yield role["role"], f"{role['visible']} / {role['count']}", "—", "—"
        for mark in role["misses"]:
            line = lines[mark["cue"]]
            message = line.text
            if len(message) > 70:
                message = message[:67] + "…"
            yield role["role"], f"{role['visible']} / {role['count']}", mark["spot"], message + " · " + mark["reason"]


def camera_handoff(scene, plan, revision):
    camera = plan["camera"]
    width, depth = plan["floor"]
    visible = sum(mark["result"] == "可入镜" for mark in plan["marks"])
    heading = f"{camera['heading']:g}° / {camera['span']:g}°"
    distance = f"{camera['near']:g}–{camera['reach']:g} m"
    setup = _rows(("走位版", "场地", "坐标 m", "朝向 / 水平角", "取景距离"), (
        (revision, f"{width:g} × {depth:g} m", f"{camera['x']:g}, {camera['y']:g}", heading, distance),
    ))
    points = _rows(("编号", "地标", "距离 m", "偏角 °", "判定"), (
        (index, point["mark"], point["distance"], point["bearing"], point["result"])
        for index, point in enumerate(plan["marks"], 1)
    ))
    missed = _rows(("角色", "覆盖 / 走位", "漏拍地标", "台词与原因"), _cues_by_role(scene, plan))
    content = "<h2>架设参数</h2>" + setup + _camera_diagram(plan)
    content += "<h2>地标覆盖</h2>"
    if plan["marks"]:
        content += f"<p>{visible} / {len(plan['marks'])} 个地标可入镜。</p>" + points
    else:
        content += "<p>当前走位图没有地标，需到场后补记。</p>"
    content += "<h2>需要现场复核的走位</h2>"
    content += missed if plan["roles"] else "<p>当前走位图没有关联台词。</p>"
    content += "<p class=sign>摄像确认 ____________________　　排练负责人确认 ____________________</p>"
    return _page(f"{scene.title} · {camera['name']}试拍交接单", content)
