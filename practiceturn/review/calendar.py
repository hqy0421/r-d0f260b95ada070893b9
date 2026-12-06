"""Printable prep schedule and local iCalendar export."""

from datetime import date, datetime, timedelta, timezone
from html import escape

from practiceturn.review.handouts import _page, _rows


def _escape(text):
    return str(text).replace("\\", "\\\\").replace("\r\n", "\n").replace("\n", "\\n").replace(";", "\\;").replace(",", "\\,")


def _fold(line):
    output = []
    current = ""
    length = 0
    for symbol in line:
        size = len(symbol.encode("utf-8"))
        if length + size > 75:
            output.append(current)
            current, length = " ", 1
        current += symbol
        length += size
    output.append(current)
    return output


def _when(day, minutes):
    value = datetime.combine(date.fromisoformat(day), datetime.min.time()) + timedelta(minutes=minutes)
    return value.strftime("%Y%m%dT%H%M%S")


def calendar_calls(script, items, created=None):
    clock = created if created is not None else datetime.now(timezone.utc)
    stamp = clock.astimezone(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    records = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//PracticeTurn//Local Calls//ZH", "CALSCALE:GREGORIAN"]
    for entry in items:
        event = [
            "BEGIN:VEVENT", "UID:" + entry["id"] + "@practiceturn.local", "DTSTAMP:" + stamp,
            "DTSTART:" + _when(entry["on"], entry["start"]), "DTEND:" + _when(entry["on"], entry["end"]),
            "SUMMARY:" + _escape(script.public["title"] + " · " + entry["scene_name"]),
            "LOCATION:" + _escape(entry["place"]),
            "DESCRIPTION:" + _escape("到场 " + "、".join(entry["cast"]) + "\n" + entry["focus"]),
            "END:VEVENT",
        ]
        records.extend(event)
    records.append("END:VCALENDAR")
    return "\r\n".join(wrapped for entry in records for wrapped in _fold(entry)) + "\r\n"


def load_in_sheet(scene, report):
    board = report["plan"]
    facts = report["summary"]
    header = (
        "<p>" + escape(scene.title) + " · 领班 " + escape(board["lead"] or "待定") + "</p><p>" +
        escape(board["note"]) + "</p><p>共 " + str(facts["piece_total"]) + " 件道具，缺 " +
        str(facts["missing"]) + " 件；完成 " + str(facts["done"]) + " / " + str(facts["checks"]) + " 项检查。</p>"
    )
    table = _rows(
        ("道具", "领用货架", "需备", "可领", "缺量", "上台位置", "包装"),
        ((row["name"], row["shelf"], row["count"], row["available"], row["missing"], row["station"], row["pack"])
         for row in report["demand"]),
    )
    tasks = _rows(
        ("检查", "位置", "负责", "确认"),
        ((row["check"], row["location"], row["owner"], "已核" if row["completed"] else "待核")
         for row in report["steps"]),
    )
    return _page(board["name"], header + "<h2>道具打包需求</h2>" + table + "<h2>现场检查</h2>" + tasks +
                 '<p class="sign">领班与后台签字</p>')
