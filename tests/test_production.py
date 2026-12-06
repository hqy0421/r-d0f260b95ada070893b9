import unittest

import test_practice


class ProductionTests(unittest.TestCase):
    setUp = test_practice.HttpTests.setUp
    call = test_practice.HttpTests.call
    action = test_practice.HttpTests.action
    api = "/api/production/"

    def post(self, path, revision, data):
        return self.call(self.api + path, {"revision": revision, "data": data})

    def stage(self, revision=0):
        return self.post("stage/jetty", revision, {
            "name": "码头平面", "width": 9, "depth": 6, "audience": "图下方",
            "marks": [
                {"id": "door", "name": "挡台", "x": 4.5, "y": 4, "kind": "站位"},
                {"id": "side", "name": "侧幕", "x": 1.5, "y": 4, "kind": "上场口"},
            ],
            "cues": [{"line": "lamp-in", "mark": "door", "movement": "站定"},
                     {"line": "rope-heard", "mark": "side", "movement": "转身"}],
        })

    def prop(self):
        return self.post("props/add", 0, {
            "id": "rope", "name": "排练绳", "shelf": "侧柜", "quantity": 4, "note": "",
        })

    def test_stage_is_independent_and_rejects_stale_edits(self):
        status, plan = self.stage()
        self.assertEqual(status, 200, plan)
        self.assertEqual(plan["roles"][0]["distance"], 3.0)
        self.assertEqual(self.stage()[0], 409)
        code, sheet = self.call(self.api + "stage/jetty/sheet")
        self.assertEqual(code, 200)
        self.assertIn("<svg", sheet.decode())
        self.assertIn("挡台", sheet.decode())
        self.assertEqual(self.call(self.path)[1]["revision"], self.room["revision"])

    def test_inventory_and_loadin_see_a_partial_return(self):
        self.assertEqual(self.prop()[0], 200)
        status, inventory = self.post("props/loan?day=2026-12-04", 1,
            {"prop": "rope", "person": "宁", "on": "2026-11-30", "due": "2026-12-03", "count": 3})
        self.assertEqual(status, 200, inventory)
        self.assertTrue(inventory["loans"][0]["late"])
        self.assertEqual(self.stage()[0], 200)
        status, plan = self.post("loadin/jetty", 0, {
            "name": "码头开排", "lead": "宁", "note": "先清道", "checks": [],
            "picks": [{"prop": "rope", "count": 3, "station": "door", "pack": "软袋"}],
        })
        self.assertEqual(status, 200, plan)
        self.assertEqual(plan["summary"]["missing"], 2)
        self.assertTrue(plan["demand"][0]["marked"])
        loan = inventory["loans"][0]["id"]
        self.assertEqual(self.post("props/return", 2, {"id": loan, "count": 5})[0], 400)
        self.assertEqual(self.post("props/return", 2, {"id": loan, "count": 2})[0], 200)
        self.assertEqual(self.call(self.api + "loadin/jetty")[1]["summary"]["missing"], 0)
        self.assertIn("排练绳".encode(), self.call(self.api + "loadin/jetty/sheet")[1])

    def test_calls_refuse_overlap_but_accept_adjoining_and_export(self):
        row = {"scene": "jetty", "on": "2026-12-04", "start": 720, "length": 40, "place": "排练厅乙",
               "roles": ["灯塔员"], "focus": "转场台词核对" * 13}
        self.assertEqual(self.post("calls/new", 0, row)[0], 200)
        self.assertEqual(self.post("calls/new", 1, {**row, "start": 759})[0], 400)
        self.assertEqual(self.post("calls/new", 1, {**row, "start": 760})[0], 200)
        status, data = self.call(self.api + "calls/calendar?day=2026-12-04")
        self.assertEqual(status, 200)
        self.assertEqual(data.count(b"BEGIN:VEVENT"), 2)
        self.assertTrue(all(len(line) <= 75 for line in data.split(b"\r\n")))
        self.assertIn(b"20261204T124000", data)

    def test_reading_and_debrief_print_actual_data(self):
        query = {"role": "灯塔员", "rate": 160, "rest": 0.5}
        status, report = self.call(self.api + "reading/jetty", query)
        self.assertEqual(status, 200, report)
        self.assertLess(report["network_seconds"], report["serial_seconds"])
        self.assertIn(b"lamp-in", self.call(self.api + "reading/jetty/sheet", query)[1])
        self.action("manual", line_id="lamp-in", reading="灯还亮吗")
        status, sheet = self.call(self.api + "review/" + self.room["id"] + "/sheet",
            {"number": 1, "title": "首遍", "reviewer": "宁", "note": "回听开场"})
        self.assertEqual(status, 200, sheet)
        self.assertIn("灯还亮吗".encode(), sheet)
        self.assertIn("手选".encode(), sheet)

    def test_camera_handoff_links_to_current_stage_revision(self):
        self.assertEqual(self.stage()[0], 200)
        settings = {"name": "架外 <试拍>", "x": 4.5, "y": 7, "heading": -90, "span": 55, "reach": 9, "near": 1}
        status, plan = self.call(self.api + "stage/jetty/camera", settings)
        self.assertEqual(status, 200, plan)
        self.assertEqual({row["id"]: row["result"] for row in plan["marks"]}, {"door": "可入镜", "side": "角度外"})
        self.assertEqual(plan["roles"][0]["misses"][0]["cue"], "rope-heard")
        params = {"revision": plan["revision"], "camera": settings}
        code, html = self.call(self.api + "stage/jetty/camera-sheet", params)
        self.assertEqual(code, 200, html)
        self.assertIn(b"&lt;", html)
        self.assertIn("侧幕".encode(), html)
        self.assertEqual(self.stage(1)[0], 200)
        self.assertEqual(self.call(self.api + "stage/jetty/camera-sheet", params)[0], 409)
