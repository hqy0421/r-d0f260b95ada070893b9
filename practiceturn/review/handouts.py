"""Print local tools' source data without advancing a line or changing room state."""

from html import escape
from xml.etree import ElementTree as ET


def _esc(value):
    return escape(str(value), quote=True)


def _rows(headers, rows):
    def line(items, tag):
        return "<tr>" + "".join(f"<{tag}>{_esc(value)}</{tag}>" for value in items) + "</tr>"

    return "<table><thead>" + line(headers, "th") + "</thead><tbody>" + "".join(line(row, "td") for row in rows) + "</tbody></table>"


def _page(title, content):
    style = (
        "body{margin:11mm;color:#243f38;font:11pt system-ui,sans-serif}"
        "h1{font-size:20pt}h2{font-size:13pt}table{border-collapse:collapse;width:100%;margin:5mm 0}"
        "td,th{border:1px solid #b1c1b3;padding:1.6mm 3mm;text-align:left}th{background:#eef1e8}"
        "svg{width:min(100%,168mm);display:block}section{margin-block:5mm}.called td:first-child{font-weight:700}"
        "td:nth-child(1){white-space:nowrap}thead{display:table-header-group}tr{break-inside:avoid}"
        ".sign{padding:2mm 0;border-bottom:1px solid #b1c1b3}@media print{body{margin:0}}"
    )
    return (
        '<!doctype html><html lang="zh-CN"><meta charset="utf-8"><title>' + _esc(title) +
        "</title><style>" + style + "</style><body><h1>" + _esc(title) + "</h1>" + content + "</body></html>"
    )


def stage_svg(report, role=None):
    board = report["blocking"]
    width, height = board["width"], board["depth"]
    root = ET.Element("svg", xmlns="http://www.w3.org/2000/svg",
                      viewBox=f"-1.2 -1.2 {width + 2.4} {height + 2.4}", role="img", attrib={"aria-label": "舞台地标"})
    ET.SubElement(root, "rect", x="0", y="0", width=str(width), height=str(height), fill="#edece0",
                  stroke="#3b5d4c", attrib={"stroke-width": ".05"})
    for x in range(int(width) + 1):
        ET.SubElement(root, "line", x1=str(x), y1="0", x2=str(x), y2=str(height), stroke="#d2dacc",
                      attrib={"stroke-width": ".025"})
    for y in range(int(height) + 1):
        ET.SubElement(root, "line", x1="0", y1=str(y), x2=str(width), y2=str(y), stroke="#d2dacc",
                      attrib={"stroke-width": ".025"})
    by_id = {row["id"]: row for row in board["marks"]}
    palette = ("#3f7961", "#a46752", "#5e7391", "#ab8838", "#8e6c9c")
    colors = {row["role"]: palette[index % len(palette)] for index, row in enumerate(report["roles"])}
    for item in report["lines"]:
        if not item["previous"] or not item["distance"] or role and role != item["role"]:
            continue
        first, last = by_id[item["previous"]], by_id[item["mark_id"]]
        ET.SubElement(root, "line", x1=str(first["x"]), y1=str(first["y"]), x2=str(last["x"]), y2=str(last["y"]),
                      stroke=colors[item["role"]], attrib={"stroke-width": ".09", "stroke-dasharray": ".18 .1"})
    for mark in board["marks"]:
        x, y = mark["x"], mark["y"]
        ET.SubElement(root, "circle", cx=str(x), cy=str(y), r=".16", fill="#32694d")
        ET.SubElement(root, "text", x=str(x + .14), y=str(y - .15),
                      fill="#243f38", attrib={"font-size": ".28", "font-family": "sans-serif"}).text = mark["name"]
    ET.SubElement(root, "text", x="0", y=str(height + .55), fill="#243f38",
                  attrib={"font-size": ".32", "font-family": "sans-serif"}).text = board["audience"] or "观众侧"
    return ET.tostring(root, encoding="unicode")


def blocking_sheet(scene, report, role):
    profile = report["blocking"]
    lines = [row for row in report["lines"] if not role or row["role"] == role]
    header = "<p>" + _esc(scene.title + " · " + (role or "全场")) + "</p>"
    marks = _rows(("位置", "类型", "横向 m", "纵向 m"),
                  ((row["name"], row["kind"], row["x"], row["y"]) for row in profile["marks"]))
    cues = _rows(("台词号", "角色", "原句", "位置", "到此移动 m", "动作备注"),
                 ((row["line"], row["role"], row["cue"], row["mark"], row["distance"], row["movement"]) for row in lines))
    return _page(profile["name"], header + stage_svg(report, role) + "<h2>位置表</h2>" + marks + "<h2>走位事项</h2>" + cues)


def script_sides(scene, role, include_before):
    lines = {item.id: item for item in scene.lines}
    body = []
    for order, row in enumerate(scene.lines, start=1):
        if row.role != role:
            continue
        prior = " / ".join(lines[key].role + "：" + lines[key].text for key in row.after) if include_before else ""
        body.append((order, row.id, row.text, prior))
    label = ("场次 " + scene.title + " · 角色 " + role)
    return _page("PracticeTurn 角色桌读页",
                 "<p>" + _esc(label) + "</p>" + _rows(("序号", "台词号", "出声台词", "剧本前置"), body))


def _time(minutes):
    return f"{minutes // 60:02d}:{minutes % 60:02d}"


def call_sheet(script, entries, on):
    scope = on if on else "全册集合安排"
    header = "<p>" + _esc(script.public["title"] + " · " + scope) + "</p>"
    calls = _rows(("日期", "时段", "场次", "地点", "到场演员", "工作事项"),
                  ((row["on"], _time(row["start"]) + "–" + _time(row["end"]), row["scene_name"], row["place"],
                    "、".join(row["cast"]), row["focus"]) for row in entries))
    return _page("排练集合单", header + calls + '<p class="sign">现场领班与签到</p>')


def props_sheet(report):
    assets = _rows(("道具", "柜位", "库存", "手边可借", "未归还", "备注"),
                   ((item["name"], item["shelf"], item["quantity"], item["available"], item["out"], item["note"])
                    for item in report["props"]))
    now = _rows(("道具", "领取人", "领取日期", "约定回收", "已还 / 领取", "状态"),
                ((item["name"], item["person"], item["on"], item["due"], f"{item['returned']} / {item['count']}",
                  "逾期" if item["late"] else "仍持有" if item["ongoing"] else "已归还") for item in report["loans"]))
    return _page("排练道具核对单", "<p>核对日 " + _esc(report["checked"]) + "</p><h2>物件</h2>" +
                 assets + "<h2>领取与归还</h2>" + now)
