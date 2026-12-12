#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""授时 shoushi 0.1.0 — 单文件 CalDAV 日历闸（纯标准库）。

轻量化复刻自 langmail/caldav-mcp（MIT，© Dominik Grusemann）。
提炼子集：CalDAV 客户端（PROPFIND/REPORT/PUT/DELETE + Basic 认证）
＋ iCalendar 最小解析（VEVENT/VTODO）＋ MCP stdio 六工具。
上游取舍：多账户、循环事件展开、提醒、与会者调度、HTTP 传输均不保留；
Google Calendar 需 OAuth，不支持（与上游口径一致）。

用法：
  python shoushi.py calendars            # 列出日历
  python shoushi.py events <url> <start> <end>
  python shoushi.py create <url> <summary> <start> <end> [--allday]
  python shoushi.py delete <url> <uid>
  python shoushi.py todos <url> [--all]
  python shoushi.py reference
  python shoushi.py --mcp                # JSON-RPC 2.0 stdio 服务

环境变量：CALDAV_BASE_URL / CALDAV_USERNAME / CALDAV_PASSWORD
"""
import base64
import json
import os
import re
import sys
import urllib.request
import urllib.error
import uuid
import xml.etree.ElementTree as ET
from datetime import datetime, timezone

__version__ = "0.1.0"

DAV_NS = "DAV:"
CALDAV_NS = "urn:ietf:params:xml:ns:caldav"
CS_NS = "http://calendarserver.org/ns/"
MAX_BODY = 8 * 1024 * 1024          # 单响应上限
TIMEOUT = 30                        # HTTP 超时秒
MAX_EVENTS = 500                    # 单次列举上限

# ---------------------------------------------------------------- HTTP 层

def _basic_auth(username, password):
    token = base64.b64encode(("%s:%s" % (username, password)).encode("utf-8")).decode("ascii")
    return "Basic " + token


def dav_request(url, method, body=None, content_type=None, base_url=None,
                username=None, password=None):
    """发起 DAV 请求，返回 (status, headers, body_bytes)。"""
    base_url = base_url or os.environ.get("CALDAV_BASE_URL", "")
    username = username if username is not None else os.environ.get("CALDAV_USERNAME", "")
    password = password if password is not None else os.environ.get("CALDAV_PASSWORD", "")
    if not base_url:
        raise ValueError("未配置 CALDAV_BASE_URL")
    _guard_url(url, base_url)
    req = urllib.request.Request(url, data=body.encode("utf-8") if body else None, method=method)
    req.add_header("Authorization", _basic_auth(username, password))
    if content_type:
        req.add_header("Content-Type", content_type)
    if method in ("PROPFIND", "REPORT"):
        req.add_header("Depth", "1" if method == "PROPFIND" else "0")
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:
            data = resp.read(MAX_BODY + 1)
            if len(data) > MAX_BODY:
                raise ValueError("响应超过 %d 字节上限" % MAX_BODY)
            return resp.status, dict(resp.headers), data
    except urllib.error.HTTPError as exc:
        return exc.code, dict(exc.headers or {}), exc.read(MAX_BODY + 1)


def _guard_url(url, base_url):
    """凭据只发给配置的主机：拒绝把请求发往其他主机。"""
    from urllib.parse import urlsplit
    host = urlsplit(url).hostname
    roots = {urlsplit(base_url).hostname}
    if host not in roots or not url.lower().startswith("http"):
        raise ValueError("拒绝访问配置之外的日历地址: %s" % host)


# ---------------------------------------------------------------- XML 层

PROPFIND_BODY = (
    '<?xml version="1.0" encoding="utf-8"?>'
    '<d:propfind xmlns:d="DAV:" xmlns:c="urn:ietf:params:xml:ns:caldav" '
    'xmlns:cs="http://calendarserver.org/ns/">'
    "<d:prop><d:displayname/>"
    "<d:resourcetype/>"
    "<c:calendar-description/>"
    "<cs:getctag/>"
    "</d:prop></d:propfind>"
)

REPORT_BODY = (
    '<?xml version="1.0" encoding="utf-8"?>'
    '<c:calendar-query xmlns:d="DAV:" xmlns:c="urn:ietf:params:xml:ns:caldav">'
    "<d:prop><d:getetag/><c:calendar-data/></d:prop>"
    "<c:filter><c:comp-filter name='VCALENDAR'>"
    "<c:comp-filter name='{comp}'>"
    "{range}"
    "</c:comp-filter></c:comp-filter></c:filter></c:calendar-query>"
)

RANGE_TMPL = ("<c:time-range start='{start}' end='{end}'/>")


def _tag(el):
    q = el.tag
    if q.startswith("{"):
        ns, local = q[1:].split("}", 1)
        return "{%s}%s" % (ns, local)
    return q


def parse_calendars(xml_bytes):
    """从 PROPFIND 响应提取日历集合：[(href, displayname)]。"""
    root = ET.fromstring(xml_bytes)
    out = []
    for resp in root.iter("{%s}response" % DAV_NS):
        href = resp.findtext("{%s}href" % DAV_NS) or ""
        props = resp.find("{%s}propstat/{%s}prop" % (DAV_NS, DAV_NS))
        if props is None:
            continue
        rtypes = props.findall("{%s}resourcetype/{%s}collection" % (DAV_NS, DAV_NS))
        is_cal = any(_tag(rt).endswith("calendar") for rt in
                     [c for rt in props.findall("{%s}resourcetype" % DAV_NS)
                      for c in rt])
        if not is_cal:
            continue
        name = props.findtext("{%s}displayname" % DAV_NS) or href.rstrip("/").split("/")[-1]
        out.append({"href": href, "name": name})
    return out


def parse_resources(xml_bytes, comp):
    """从 REPORT 响应提取资源：[{href, uid, ical}]。"""
    root = ET.fromstring(xml_bytes)
    out = []
    for resp in root.iter("{%s}response" % DAV_NS):
        href = resp.findtext("{%s}href" % DAV_NS) or ""
        for cal in resp.iter("{%s}calendar-data" % CALDAV_NS):
            text = (cal.text or "").strip()
            if text:
                out.append({"href": href, "ical": text})
    return out


# ---------------------------------------------------------------- iCalendar 层

def unfold_ical(text):
    """RFC 5545 折行展开：CRLF 后跟空格/制表符为续行。"""
    lines = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    out = []
    for line in lines:
        if line[:1] in (" ", "\t") and out:
            out[-1] += line[1:]
        else:
            out.append(line)
    return [ln for ln in out if ln.strip()]


def parse_components(text, kind):
    """提取指定组件（VEVENT/VTODO）的属性列表。"""
    comps, current = [], None
    for line in unfold_ical(text):
        if line.upper() == "BEGIN:" + kind:
            current = {}
        elif line.upper() == "END:" + kind:
            if current is not None:
                comps.append(current)
            current = None
        elif current is not None and ":" in line:
            name, value = line.split(":", 1)
            base = name.split(";", 1)[0].split("[", 1)[0].strip().upper()
            params = dict(
                p.split("=", 1) for p in
                (name.split(";", 1)[1].split(";") if ";" in name else [])
                if "=" in p)
            current[base] = (value.strip(), params)
    return comps


def parse_ical_dt(raw, params=None):
    """解析 iCalendar 日期/日期时间 → (iso_str, whole_day)。
    支持 20260101 / 20260101T093000 / 带Z。"""
    raw = raw.strip()
    if re.fullmatch(r"\d{8}", raw):
        return "%s-%s-%s" % (raw[:4], raw[4:6], raw[6:8]), True
    m = re.fullmatch(r"(\d{8})T(\d{6})(Z?)", raw)
    if m:
        d, t, z = m.groups()
        iso = "%s-%s-%sT%s:%s:%s" % (d[:4], d[4:6], d[6:8], t[:2], t[2:4], t[4:6])
        return iso + ("Z" if z else ""), False
    return raw, False


def event_from_comp(comp):
    """VEVENT/VTODO 属性 → 简洁 dict。"""
    out = {}
    for key in ("UID", "SUMMARY", "STATUS", "DESCRIPTION", "LOCATION"):
        if key in comp:
            out[key.lower()] = _unescape(comp[key][0])
    for key in ("DTSTART", "DTEND", "DUE", "COMPLETED"):
        if key in comp:
            iso, whole = parse_ical_dt(comp[key][0])
            out[key.lower()] = iso
            if key == "DTSTART" and whole:
                out["whole_day"] = True
    return out


def _unescape(text):
    return (text.replace("\\n", "\n").replace("\\,", ",").
            replace("\\;", ";").replace("\\\\", "\\"))


def _escape(text):
    return (text.replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,")
            .replace("\n", "\\n"))


def build_event(uid, summary, start, end, description=None, allday=False):
    """构造最小 VCALENDAR 文本。start/end 传 ISO 或纯日期。"""
    now = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    if allday:
        ds, de = start.replace("-", ""), end.replace("-", "")
        if "T" not in ds:
            ds += ""  # 纯日期
        dtstart, dtend = ds, de
    else:
        dtstart = _to_ical_dt(start)
        dtend = _to_ical_dt(end)
    lines = [
        "BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//shoushi//CN",
        "BEGIN:VEVENT",
        "UID:%s" % uid,
        "DTSTAMP:%s" % now,
        "DTSTART%s" % (":%s" % dtstart if not allday else (";VALUE=DATE:" + dtstart)),
    ]
    if dtend:
        lines.append("DTEND%s" % (":%s" % dtend if not allday else (";VALUE=DATE:" + dtend)))
    lines.append("SUMMARY:%s" % _escape(summary))
    if description:
        lines.append("DESCRIPTION:%s" % _escape(description))
    lines += ["END:VEVENT", "END:VCALENDAR"]
    return "\r\n".join(lines) + "\r\n"


def _to_ical_dt(iso):
    iso = iso.strip()
    if re.fullmatch(r"\d{8}", iso):
        return iso
    m = re.fullmatch(r"(\d{4})-(\d{2})-(\d{2})[T ](\d{2}):(\d{2})(?::(\d{2}))?(Z|[+-]\d{2}:?\d{2})?", iso)
    if not m:
        raise ValueError("无法解析时间: %s" % iso)
    y, mo, d, h, mi, s, z = m.groups()
    return "%s%s%sT%s%s%s%s" % (y, mo, d, h, mi, s or "00", "Z" if z == "Z" else "")


# ---------------------------------------------------------------- 业务层

def list_calendars(base_url=None, username=None, password=None):
    status, _, body = dav_request(_base_collection_url(base_url), "PROPFIND",
                                  body=PROPFIND_BODY,
                                  content_type="application/xml",
                                  base_url=base_url, username=username, password=password)
    if status not in (207, 200):
        raise RuntimeError("PROPFIND 失败: HTTP %d" % status)
    cals = parse_calendars(body)
    from urllib.parse import urljoin
    for cal in cals:
        cal["url"] = urljoin(_base_collection_url(base_url), cal["href"])
    return cals


def _base_collection_url(base_url):
    base = (base_url or os.environ.get("CALDAV_BASE_URL", "")).rstrip("/")
    return base + "/"


def _comp_url(calendar_url, uid=None):
    if uid:
        return calendar_url.rstrip("/") + "/" + uid + ".ics"
    return calendar_url


def list_events(calendar_url, start, end, base_url=None, username=None, password=None):
    body = REPORT_BODY.format(comp="VEVENT",
                              range=RANGE_TMPL.format(start=_compact(start), end=_compact(end)))
    status, _, data = dav_request(calendar_url, "REPORT", body=body,
                                  content_type="application/xml",
                                  base_url=base_url, username=username, password=password)
    if status != 207:
        raise RuntimeError("REPORT 失败: HTTP %d" % status)
    events = []
    for res in parse_resources(data, "VEVENT"):
        for comp in parse_components(res["ical"], "VEVENT"):
            ev = event_from_comp(comp)
            if _in_range(ev.get("dtstart", ""), start, end):
                events.append(ev)
    events.sort(key=lambda e: e.get("dtstart", ""))
    return events[:MAX_EVENTS]


def list_todos(calendar_url, include_completed=False, base_url=None, username=None, password=None):
    body = REPORT_BODY.format(comp="VTODO", range="")
    status, _, data = dav_request(calendar_url, "REPORT", body=body,
                                  content_type="application/xml",
                                  base_url=base_url, username=username, password=password)
    if status != 207:
        raise RuntimeError("REPORT 失败: HTTP %d" % status)
    todos = []
    for res in parse_resources(data, "VTODO"):
        for comp in parse_components(res["ical"], "VTODO"):
            td = event_from_comp(comp)
            if not include_completed and td.get("status", "").upper() == "COMPLETED":
                continue
            todos.append(td)
    return todos[:MAX_EVENTS]


def create_event(calendar_url, summary, start, end, description=None,
                 allday=False, base_url=None, username=None, password=None):
    uid = str(uuid.uuid4())
    ical = build_event(uid, summary, start, end, description=description, allday=allday)
    status, _, _ = dav_request(_comp_url(calendar_url, uid), "PUT", body=ical,
                               content_type="text/calendar; charset=utf-8",
                               base_url=base_url, username=username, password=password)
    if status not in (201, 204, 200):
        raise RuntimeError("PUT 失败: HTTP %d" % status)
    return {"uid": uid}


def delete_event(calendar_url, uid, base_url=None, username=None, password=None):
    status, _, _ = dav_request(_comp_url(calendar_url, uid), "DELETE",
                               base_url=base_url, username=username, password=password)
    if status not in (204, 200, 404):
        raise RuntimeError("DELETE 失败: HTTP %d" % status)
    return {"deleted": uid, "status": status}


def _compact(iso):
    """ISO → CalDAV time-range 的 UTC 紧凑格式。"""
    iso = iso.strip()
    if re.fullmatch(r"\d{8}", iso):
        return iso + "T000000Z" if len(iso) == 8 else iso
    m = re.fullmatch(r"(\d{4})-(\d{2})-(\d{2})(?:[T ](\d{2}):(\d{2})(?::(\d{2}))?(Z|[+-]\d{2}:?\d{2})?)?", iso)
    if not m:
        raise ValueError("无法解析时间: %s" % iso)
    y, mo, d, h, mi, s, z = m.groups()
    if z and z != "Z":
        from datetime import timedelta
        sign = 1 if z[0] == "+" else -1
        zh, zm = int(z[1:3]), int(z[-2:])
        dt = datetime(int(y), int(mo), int(d), int(h or 0), int(mi or 0), int(s or 0)) - sign * timedelta(hours=zh, minutes=zm)
        return dt.strftime("%Y%m%dT%H%M%SZ")
    return "%s%s%sT%s%s%sZ" % (y, mo, d, h or "00", mi or "00", s or "00")


def _in_range(dtstart, start, end):
    if not dtstart:
        return True
    try:
        v = _compact(dtstart)
        return _compact(start) <= v <= _compact(end)
    except ValueError:
        return True


REFERENCE = """授时 shoushi — CalDAV 日历闸速查
工具：
  shoushi_calendars   列出账号下全部日历（PROPFIND depth:1）
  shoushi_events      按时间范围列事件（REPORT calendar-query, VEVENT）
  shoushi_create      新建事件（PUT，UID 自动生成）
  shoushi_delete      删除事件（DELETE by uid）
  shoushi_todos       列任务（VTODO，默认不含已完成）
  shoushi_reference   本速查
配置：环境变量 CALDAV_BASE_URL / CALDAV_USERNAME / CALDAV_PASSWORD
边界：凭据只发往配置主机；无循环事件展开/提醒/与会者调度；Google 日历不支持（OAuth）。
"""

# ---------------------------------------------------------------- MCP stdio

MCP_TOOLS = [
    {"name": "shoushi_calendars", "description": "列出配置账号下全部 CalDAV 日历",
     "inputSchema": {"type": "object", "properties": {}}},
    {"name": "shoushi_events", "description": "按时间范围列出某日历的事件",
     "inputSchema": {"type": "object", "properties": {
         "calendar_url": {"type": "string"}, "start": {"type": "string"},
         "end": {"type": "string"}},
         "required": ["calendar_url", "start", "end"]}},
    {"name": "shoushi_create", "description": "新建事件，返回 uid",
     "inputSchema": {"type": "object", "properties": {
         "calendar_url": {"type": "string"}, "summary": {"type": "string"},
         "start": {"type": "string"}, "end": {"type": "string"},
         "description": {"type": "string"}, "allday": {"type": "boolean"}},
         "required": ["calendar_url", "summary", "start", "end"]}},
    {"name": "shoushi_delete", "description": "按 uid 删除事件",
     "inputSchema": {"type": "object", "properties": {
         "calendar_url": {"type": "string"}, "uid": {"type": "string"}},
         "required": ["calendar_url", "uid"]}},
    {"name": "shoushi_todos", "description": "列出某日历的任务（VTODO）",
     "inputSchema": {"type": "object", "properties": {
         "calendar_url": {"type": "string"},
         "include_completed": {"type": "boolean"}},
         "required": ["calendar_url"]}},
    {"name": "shoushi_reference", "description": "协议与用法速查",
     "inputSchema": {"type": "object", "properties": {}}},
]


def mcp_dispatch(name, args):
    if name == "shoushi_calendars":
        return list_calendars()
    if name == "shoushi_events":
        return list_events(args["calendar_url"], args["start"], args["end"])
    if name == "shoushi_create":
        return create_event(args["calendar_url"], args["summary"], args["start"],
                            args["end"], description=args.get("description"),
                            allday=args.get("allday", False))
    if name == "shoushi_delete":
        return delete_event(args["calendar_url"], args["uid"])
    if name == "shoushi_todos":
        return list_todos(args["calendar_url"],
                          include_completed=args.get("include_completed", False))
    if name == "shoushi_reference":
        return {"text": REFERENCE}
    raise ValueError("未知工具: %s" % name)


def serve_mcp():
    for raw in sys.stdin:
        raw = raw.strip()
        if not raw:
            continue
        try:
            req = json.loads(raw)
        except json.JSONDecodeError:
            continue
        method = req.get("method", "")
        rid = req.get("id")
        if method == "initialize":
            result = {"protocolVersion": "2024-11-05",
                      "capabilities": {"tools": {}},
                      "serverInfo": {"name": "shoushi", "version": __version__}}
        elif method == "notifications/initialized":
            continue
        elif method == "tools/list":
            result = {"tools": MCP_TOOLS}
        elif method == "tools/call":
            params = req.get("params", {})
            try:
                payload = mcp_dispatch(params.get("name", ""), params.get("args") or params.get("arguments") or {})
                text = payload["text"] if isinstance(payload, dict) and "text" in payload else json.dumps(payload, ensure_ascii=False)
                result = {"content": [{"type": "text", "text": text}]}
            except Exception as exc:  # noqa: BLE001 — MCP 层兜底
                result = {"content": [{"type": "text", "text": "错误: %s" % exc}],
                          "isError": True}
        else:
            if rid is not None:
                _send({"jsonrpc": "2.0", "id": rid,
                       "error": {"code": -32601, "message": "method not found"}})
            continue
        if rid is not None:
            _send({"jsonrpc": "2.0", "id": rid, "result": result})


def _send(obj):
    sys.stdout.write(json.dumps(obj, ensure_ascii=False) + "\n")
    sys.stdout.flush()


# ---------------------------------------------------------------- CLI

def main(argv):
    if "--mcp" in argv:
        serve_mcp()
        return 0
    if not argv or argv[0] in ("-h", "--help"):
        print(__doc__)
        return 0
    cmd, rest = argv[0], argv[1:]
    if cmd == "reference":
        print(REFERENCE)
    elif cmd == "calendars":
        print(json.dumps(list_calendars(), ensure_ascii=False, indent=2))
    elif cmd == "events" and len(rest) >= 3:
        print(json.dumps(list_events(rest[0], rest[1], rest[2]), ensure_ascii=False, indent=2))
    elif cmd == "create" and len(rest) >= 4:
        allday = "--allday" in rest
        rest = [r for r in rest if r != "--allday"]
        print(json.dumps(create_event(rest[0], rest[1], rest[2], rest[3],
              description=rest[4] if len(rest) > 4 else None, allday=allday),
              ensure_ascii=False, indent=2))
    elif cmd == "delete" and len(rest) >= 2:
        print(json.dumps(delete_event(rest[0], rest[1]), ensure_ascii=False, indent=2))
    elif cmd == "todos" and rest:
        print(json.dumps(list_todos(rest[0], include_completed="--all" in rest),
              ensure_ascii=False, indent=2))
    else:
        print(__doc__)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
