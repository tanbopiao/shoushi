#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""授时 shoushi 红蓝自攻：本地假 CalDAV 服务 + 单元 + MCP 往返。"""
import base64
import json
import os
import sys
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import shoushi  # noqa: E402

CAL_XML = """<?xml version="1.0"?>
<d:multistatus xmlns:d="DAV:" xmlns:c="urn:ietf:params:xml:ns:caldav">
 <d:response>
  <d:href>/dav/user/</d:href><d:propstat><d:prop><d:resourcetype><d:collection/></d:resourcetype></d:prop></d:propstat>
 </d:response>
 <d:response>
  <d:href>/dav/user/home/</d:href>
  <d:propstat><d:prop><d:displayname>家庭</d:displayname>
   <d:resourcetype><d:collection/><c:calendar/></d:resourcetype></d:prop></d:propstat>
 </d:response>
</d:multistatus>"""

EVENT_ICS = "BEGIN:VCALENDAR\r\nBEGIN:VEVENT\r\nUID:ev1\r\nSUMMARY:周会\\,例会\r\nDTSTART:20261214T090000Z\r\nDTEND:20261214T100000Z\r\nEND:VEVENT\r\nEND:VCALENDAR\r\n"
ALLDAY_ICS = "BEGIN:VCALENDAR\r\nBEGIN:VEVENT\r\nUID:ev2\r\nSUMMARY:全天\r\nDTSTART;VALUE=DATE:20261220\r\nDTEND;VALUE=DATE:20261221\r\nEND:VEVENT\r\nEND:VCALENDAR\r\n"
TODO_ICS = "BEGIN:VCALENDAR\r\nBEGIN:VTODO\r\nUID:td1\r\nSUMMARY:换证\r\nSTATUS:NEEDS-ACTION\r\nDUE:20261225T170000Z\r\nEND:VTODO\r\nEND:VCALENDAR\r\n"
DONE_TODO_ICS = "BEGIN:VCALENDAR\r\nBEGIN:VTODO\r\nUID:td2\r\nSUMMARY:已完成件\r\nSTATUS:COMPLETED\r\nEND:VTODO\r\nEND:VCALENDAR\r\n"

REPORT_XML = """<?xml version="1.0"?>
<d:multistatus xmlns:d="DAV:" xmlns:c="urn:ietf:params:xml:ns:caldav">
 <d:response><d:href>/dav/user/home/ev1.ics</d:href>
  <d:propstat><d:prop><c:calendar-data>{ical}</c:calendar-data></d:prop></d:propstat></d:response>
</d:multistatus>"""


class FakeDav(BaseHTTPRequestHandler):
    store = {}

    def log_message(self, *a):
        pass

    def _authed(self):
        head = self.headers.get("Authorization", "")
        expect = "Basic " + base64.b64encode(b"u:p").decode()
        return head == expect

    def _reply(self, code, body=b"", ctype="application/xml"):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_PROPFIND(self):
        if not self._authed():
            return self._reply(401)
        self._reply(207, CAL_XML.encode())

    def do_REPORT(self):
        if not self._authed():
            return self._reply(401)
        body = self.rfile.read(int(self.headers.get("Content-Length", 0))).decode()
        if "VTODO" in body:
            ical = TODO_ICS + DONE_TODO_ICS
        elif "allday" in self.path:
            ical = ALLDAY_ICS
        else:
            ical = EVENT_ICS
        xml = REPORT_XML.format(ical=ical)
        self._reply(207, xml.encode())

    def do_PUT(self):
        if not self._authed():
            return self._reply(401)
        body = self.rfile.read(int(self.headers.get("Content-Length", 0))).decode()
        FakeDav.store[self.path] = body
        self._reply(201)

    def do_DELETE(self):
        if not self._authed():
            return self._reply(401)
        if self.path in FakeDav.store:
            del FakeDav.store[self.path]
            self._reply(204)
        else:
            self._reply(404)


class TestParse(unittest.TestCase):
    def test_unfold(self):
        text = "SUMMARY:第一行\r\n 第二行\r\nDTSTART:20260101"
        self.assertEqual(shoushi.unfold_ical(text),
                         ["SUMMARY:第一行第二行", "DTSTART:20260101"])

    def test_parse_dt(self):
        self.assertEqual(shoushi.parse_ical_dt("20260101"), ("2026-01-01", True))
        self.assertEqual(shoushi.parse_ical_dt("20260101T093000Z"),
                         ("2026-01-01T09:30:00Z", False))

    def test_parse_components(self):
        comps = shoushi.parse_components(EVENT_ICS, "VEVENT")
        self.assertEqual(len(comps), 1)
        self.assertEqual(comps[0]["UID"][0], "ev1")

    def test_event_unescape(self):
        ev = shoushi.event_from_comp(shoushi.parse_components(EVENT_ICS, "VEVENT")[0])
        self.assertEqual(ev["summary"], "周会,例会")
        self.assertEqual(ev["dtstart"], "2026-01-01T00:00:00Z"[:0] + "2026-12-14T09:00:00Z")

    def test_allday_flag(self):
        ev = shoushi.event_from_comp(shoushi.parse_components(ALLDAY_ICS, "VEVENT")[0])
        self.assertTrue(ev.get("whole_day"))
        self.assertEqual(ev["dtstart"], "2026-12-20")

    def test_build_and_reparse(self):
        ical = shoushi.build_event("u1", "测试;事项", "2026-12-14T09:00:00Z",
                                   "2026-12-14T10:00:00Z", description="第一行\n第二行")
        comp = shoushi.parse_components(ical, "VEVENT")[0]
        ev = shoushi.event_from_comp(comp)
        self.assertEqual(ev["summary"], "测试;事项")
        self.assertEqual(ev["description"], "第一行\n第二行")
        self.assertEqual(ev["dtstart"], "2026-12-14T09:00:00Z")

    def test_build_allday(self):
        ical = shoushi.build_event("u2", "全天", "2026-12-20", "2026-12-21", allday=True)
        self.assertIn("DTSTART;VALUE=DATE:20261220", ical)

    def test_compact(self):
        self.assertEqual(shoushi._compact("2026-12-14T09:00:00Z"), "20261214T090000Z")
        self.assertEqual(shoushi._compact("2026-12-14T09:00+08:00"), "20261214T010000Z")
        self.assertEqual(shoushi._compact("2026-12-14"), "20261214T000000Z")

    def test_in_range(self):
        self.assertTrue(shoushi._in_range("2026-12-14T09:00:00Z", "2026-12-14", "2026-12-15"))
        self.assertFalse(shoushi._in_range("2026-12-16T09:00:00Z", "2026-12-14", "2026-12-15"))

    def test_guard_url(self):
        with self.assertRaises(ValueError):
            shoushi.dav_request("http://evil.example.com/dav/", "PROPFIND",
                                body="x", base_url="http://cal.example.com/dav")


class TestAgainstMock(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = HTTPServer(("127.0.0.1", 0), FakeDav)
        cls.port = cls.server.server_address[1]
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()
        cls.base = "http://127.0.0.1:%d/dav/user/" % cls.port
        os.environ.update({"CALDAV_BASE_URL": cls.base,
                           "CALDAV_USERNAME": "u", "CALDAV_PASSWORD": "p"})
        cls.cal = cls.base + "home/"

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()

    def test_01_list_calendars(self):
        cals = shoushi.list_calendars()
        self.assertEqual(len(cals), 1)
        self.assertEqual(cals[0]["name"], "家庭")
        self.assertTrue(cals[0]["url"].endswith("/home/"))

    def test_02_list_events(self):
        events = shoushi.list_events(self.cal, "2026-12-14", "2026-12-15")
        self.assertEqual(len(events), 1)
        self.assertEqual(events[0]["uid"], "ev1")
        self.assertEqual(events[0]["summary"], "周会,例会")

    def test_03_create_roundtrip(self):
        res = shoushi.create_event(self.cal, "牙医", "2026-12-15T09:00:00Z",
                                   "2026-12-15T10:00:00Z")
        uid = res["uid"]
        stored = FakeDav.store["/dav/user/home/%s.ics" % uid]
        self.assertIn("SUMMARY:牙医", stored)
        self.assertIn("UID:%s" % uid, stored)

    def test_04_delete(self):
        res = shoushi.create_event(self.cal, "临时", "2026-12-16T09:00:00Z", "2026-12-16T10:00:00Z")
        out = shoushi.delete_event(self.cal, res["uid"])
        self.assertEqual(out["deleted"], res["uid"])
        self.assertNotIn("/dav/user/home/%s.ics" % res["uid"], FakeDav.store)

    def test_05_todos(self):
        todos = shoushi.list_todos(self.cal)
        self.assertEqual([t["uid"] for t in todos], ["td1"])
        alltd = shoushi.list_todos(self.cal, include_completed=True)
        self.assertEqual(len(alltd), 2)

    def test_06_create_bad_time(self):
        with self.assertRaises(ValueError):
            shoushi.create_event(self.cal, "坏", "不是时间", "2026-12-16T10:00:00Z")


class TestMCP(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.environ.update({"CALDAV_BASE_URL": "http://127.0.0.1:1/dav/",
                           "CALDAV_USERNAME": "u", "CALDAV_PASSWORD": "p"})

    def _rpc(self, proc, payload):
        proc.stdin.write(json.dumps(payload) + "\n")
        proc.stdin.flush()
        line = proc.stdout.readline()
        return json.loads(line)

    def test_mcp_roundtrip(self):
        import subprocess
        proc = subprocess.Popen([sys.executable, shoushi.__file__, "--mcp"],
                                stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                stderr=subprocess.DEVNULL, text=True)
        try:
            init = self._rpc(proc, {"jsonrpc": "2.0", "id": 1, "method": "initialize",
                                    "params": {}})
            self.assertEqual(init["result"]["serverInfo"]["name"], "shoushi")
            tools = self._rpc(proc, {"jsonrpc": "2.0", "id": 2, "method": "tools/list"})
            names = [t["name"] for t in tools["result"]["tools"]]
            self.assertEqual(len(names), 6)
            self.assertTrue(all(n.startswith("shoushi_") for n in names))
            ref = self._rpc(proc, {"jsonrpc": "2.0", "id": 3, "method": "tools/call",
                                   "params": {"name": "shoushi_reference", "arguments": {}}})
            self.assertIn("shoushi_calendars", ref["result"]["content"][0]["text"])
            bad = self._rpc(proc, {"jsonrpc": "2.0", "id": 4, "method": "tools/call",
                                   "params": {"name": "shoushi_events",
                                              "arguments": {"calendar_url": "http://127.0.0.1:1/x",
                                                            "start": "2026-12-14", "end": "2026-12-15"}}})
            self.assertTrue(bad["result"].get("isError"))
            unknown = self._rpc(proc, {"jsonrpc": "2.0", "id": 5, "method": "tools/call",
                                       "params": {"name": "nope", "arguments": {}}})
            self.assertTrue(unknown["result"].get("isError"))
        finally:
            proc.kill()


if __name__ == "__main__":
    unittest.main(verbosity=2)
