"""高德 Streamable HTTP 与 Web 服务适配。持久化日志不保存请求 URL、响应原文或异常原文。"""
import json
import logging
import math
from datetime import datetime
from time import monotonic, sleep

import httpx

from . import data_store as ds

MCP = "https://mcp.amap.com/mcp"
REST = "https://restapi.amap.com/"


class _HideKey(logging.Filter):
    def filter(self, record):
        # httpx INFO 和 httpcore DEBUG 可能记录带 key 的 URL。
        msg = record.getMessage()
        return "key=" not in msg.lower()


for _name in ("httpx","httpcore.http11","httpcore.http2"):
    logging.getLogger(_name).addFilter(_HideKey())
CAPABILITY_REGISTRY = {
    name: dict(tool_name=name, endpoints=paths.split(), purpose=purpose, metric=metric)
    for name, paths, purpose, metric in [
        ("maps_geo", "v3/geocode/geo", "地址定位候选仓", "GCJ-02 坐标"),
        ("maps_regeocode", "v3/geocode/regeo", "核验仓址区划", "区县、地址"),
        ("maps_around_search", "v3/place/around", "统计住宅、办公、商超供需", "POI 数与位置"),
        ("maps_text_search", "v3/place/text", "按品牌核查竞争格局", "竞品位置"),
        ("maps_bicycling", "v5/direction/bicycling v4/direction/bicycling", "识别跨江盲区", "米、分钟、折线"),
        ("maps_direction_driving", "v3/direction/driving", "估算补货线路（普通驾车代理）", "里程、耗时、路桥费"),
        ("maps_weather", "v3/weather/weatherInfo", "提示天气压力测试", "实况、风力、温度"),
    ]
}


class AmapError(Exception):
    pass


def now():
    return datetime.now().astimezone().isoformat(timespec="seconds")


def audit():
    return ds.read(ds.AUDIT) if (ds.DATA/ds.AUDIT).exists() else []


def export_audit_markdown():
    lines = ["## 第四章 高德开放平台能力清单与实测调用凭证", "",
             "| MCP 工具 | Web 服务 | 用途 | 指标 |", "|---|---|---|---|"]
    for r in CAPABILITY_REGISTRY.values():
        lines.append("| {tool_name} | {paths} | {purpose} | {metric} |".format(
            paths="、".join(r["endpoints"]), **r))
    logs = audit()
    lines += ["", f"实际请求 {len(logs)} 次，成功 {sum(r['success'] for r in logs)} 次（含协议协商）。",
              "", "| 时间 | 通道 | 工具 | 毫秒 | 成功 | 摘要 | 错误 |", "|---|---|---|---:|---|---|---|"]
    for r in logs:
        lines.append("| {timestamp} | {channel} | {tool_name} | {latency_ms} | {success} | {result_summary} | {error} |".format(**r))
    return "\n".join(lines)+"\n"


def events(response):
    if "text/event-stream" not in response.headers.get("content-type", ""):
        response.read()
        yield response.json()
        return
    parts = []
    for line in response.iter_lines():
        if line.startswith("data:"):
            parts.append(line[5:].lstrip())
        elif not line and parts:
            yield json.loads("\n".join(parts))
            parts = []
    if parts:
        yield json.loads("\n".join(parts))


def unpack(result):
    if result.get("isError"):
        raise AmapError("MCP 工具返回错误")
    if result.get("structuredContent"):
        return result["structuredContent"]
    for item in result.get("content", []):
        if item.get("type") == "text":
            try:
                return json.loads(item["text"])
            except ValueError:
                continue
    return result


def parse_route(obj, driving=False):
    body = obj.get("data", obj)
    body = body.get("route", body)
    path = body.get("paths", [body])[0]
    cost = path.get("cost") or {}
    seconds = float(path.get("duration") or cost.get("duration"))
    meters = round(float(path["distance"]))
    line = []
    steps = path.get("steps") or [path]
    for step in steps:
        if not step.get("polyline"):
            raise AmapError("缺少完整路线折线")
        for pair in step["polyline"].strip(";").split(";"):
            x,y = map(float, pair.split(","))
            if not (-180 <= x <= 180 and -90 <= y <= 90):
                raise AmapError("折线坐标无效")
            if not line or [x,y] != line[-1]:
                line.append([x,y])
    if len(line)<2 or meters<=0 or not 0 < seconds < 1e7:
        raise AmapError("路线距离、耗时或折线无效")
    row = dict(distance_m=meters, duration_min=seconds/60, route_polyline=line)
    if driving:
        toll = path.get("tolls", cost.get("tolls"))
        if toll is None or not math.isfinite(float(toll)):
            raise AmapError("缺少驾车路桥费")
        row.update(tolls_yuan=float(toll), vehicle_note="普通驾车代理，4.2m货车限行需另核")
    return row


def parse_weather(obj):
    if obj.get("lives"):
        w = obj["lives"][0]
        wind = str(w["windpower"])
        phenomenon = w["weather"]
        temp = float(w["temperature"])
        reporttime = w.get("reporttime", "")
    elif obj.get("forecasts"):
        f = obj["forecasts"][0]
        casts = f.get("casts") if isinstance(f, dict) and f.get("casts") else obj["forecasts"]
        w = casts[0]
        wind = str(w.get("daypower") or w.get("nightpower") or "")
        phenomenon = str(w.get("dayweather") or w.get("nightweather") or "")
        temp = float(w.get("daytemp_float") or w.get("daytemp"))
        reporttime = str(w.get("date") or f.get("reporttime") or "")
    else:
        w = obj
        wind = str(w["windpower"])
        phenomenon = w["weather"]
        temp = float(w["temperature"])
        reporttime = w.get("reporttime", "")
    if not math.isfinite(temp) or not phenomenon:
        raise AmapError("缺少天气实况")
    return dict(temperature=temp, weather=phenomenon, windpower=wind, reporttime=reporttime,
                extreme_warning=any(s in phenomenon for s in ("台风","暴雨","雷暴","大风")),
                note="天气现象触发的经营提示，非气象部门预警")


def parse_pois(body):
    result = []
    for p in body["pois"]:
        if not p.get("location") or not p.get("name"):
            continue
        x,y = map(float, p["location"].split(","))
        if 118<x<121 and 25<y<27:
            result.append(dict(id=p.get("id") or f"{x},{y}", name=p["name"], lng=x, lat=y,
                               typecode=p.get("typecode",""), address=p.get("address") or ""))
    if body["pois"] and not result:
        raise AmapError("POI 缺少可用坐标")
    return result


class AmapClient:
    def __init__(self, key, prefer_mcp=True, limit=90, transport=None):
        if not key.strip():
            raise AmapError("请先配置 AMAP_WEB_KEY")
        self.key = key.strip()
        self.prefer = prefer_mcp
        self.limit = limit
        self.calls = 0
        self.session = None
        self.version = "2025-03-26"
        self.tools = None
        self.skip = set()
        self.preferred_path = {}
        self.min_interval = 0 if transport is not None else .4
        self.last_start = 0.
        self.http = httpx.Client(timeout=12, transport=transport)

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.http.close()

    def _recorded(self, channel, name, params, action):
        if self.calls >= self.limit:
            raise AmapError("已达到本次同步请求上限")
        self.calls += 1
        delay = self.last_start + self.min_interval - monotonic()
        if delay > 0:
            sleep(delay)
        t = self.last_start = monotonic()
        error, summary = "", ""
        try:
            output = action()
            summary = "解析成功"
            if name == "tools/list":
                summary = "远端工具 "+", ".join(self.tools)
            elif isinstance(output, list):
                summary = f"{len(output)} 条记录"
            elif isinstance(output, dict) and "distance_m" in output:
                summary = f"{output['distance_m']} m / {output['duration_min']:.2f} min"
            return output
        except AmapError as exc:
            error = str(exc)
        except httpx.HTTPStatusError as exc:
            error = f"高德 HTTP {exc.response.status_code}"
        except httpx.TimeoutException:
            error = "高德请求超时"
        except httpx.HTTPError:
            error = "高德网络连接失败"
        except (ValueError, KeyError, TypeError, IndexError, AttributeError, OverflowError):
            error = "响应字段缺失或格式不符"
        finally:
            safe = {k:str(v).replace(self.key,"***") if k in
                    ("city","types","radius","page","offset","show_fields","endpoint") else "***" for k,v in params.items()}
            row = dict(timestamp=now(), channel=channel, tool_name=name, params_masked=safe,
                       latency_ms=round(1000*(monotonic()-t),2), success=bool(summary) and not error,
                       result_summary=summary.replace(self.key,"***"), error=error.replace(self.key,"***"))
            with ds.LOCK:
                ds.save(ds.AUDIT, audit()+[row])
        raise AmapError(error.replace(self.key,"***"))

    def rpc(self, method, params, parser=lambda v:v):
        notify = method.startswith("notifications/")
        name = params.get("name", method)
        args = params.get("arguments", params)

        def request():
            payload = dict(jsonrpc="2.0", method=method, params=params)
            if not notify:
                payload["id"] = self.calls
            headers = {"Accept":"application/json, text/event-stream"}
            if self.session:
                headers["Mcp-Session-Id"] = self.session
            if method != "initialize":
                headers["MCP-Protocol-Version"] = self.version
            with self.http.stream("POST", MCP, params={"key":self.key}, headers=headers, json=payload) as r:
                r.raise_for_status()
                self.session = r.headers.get("Mcp-Session-Id", self.session)
                if notify:
                    return {}
                for msg in events(r):
                    if msg.get("id") != self.calls or msg.get("jsonrpc") != "2.0":
                        continue
                    if "error" in msg:
                        raise AmapError("高德 MCP 协议请求失败")
                    return parser(msg["result"])
                raise AmapError("未收到匹配的 MCP 响应")
        return self._recorded("amap_mcp", name, args, request)

    def initialize(self):
        self.version = self.rpc("initialize", dict(protocolVersion=self.version, capabilities={},
                          clientInfo=dict(name="rongcang", version="1.0")),
                          lambda result:result.get("protocolVersion", self.version))
        self.rpc("notifications/initialized", {})
        self.tools = {}

        def register(result):
            for spec in result["tools"]:
                self.tools[spec["name"]] = spec.get("inputSchema",{}).get("properties",{})
            return result.get("nextCursor")

        cursor = self.rpc("tools/list", {}, register)
        while cursor:
            cursor = self.rpc("tools/list", {"cursor":cursor}, register)
        return list(self.tools)

    def call(self, name, params, parser, mcp_args=None, allow_mcp=True):
        if self.prefer and allow_mcp and name not in self.skip:
            try:
                if self.tools is None:
                    self.initialize()
                alias = {"maps_bicycling":"maps_direction_bicycling", "maps_regeocode":"maps_regeocode"}
                tool = name if name in self.tools else alias.get(name,name)
                if tool in self.tools:
                    schema = self.tools[tool]
                    args = dict(params if mcp_args is None else mcp_args)
                    if schema:
                        args = {k: str(v) if schema[k].get("type")=="string" else v
                                for k,v in args.items() if k in schema}
                    return self.rpc("tools/call", dict(name=tool,arguments=args), lambda r:parser(unpack(r)))
            except AmapError:
                if not self.tools:
                    self.prefer = False
                self.skip.add(name)
        paths = CAPABILITY_REGISTRY[name]["endpoints"]
        # 优先复用已取得完整路线的版本。
        for path in sorted(paths,key=lambda p:p != self.preferred_path.get(name)):
            query = dict(params)
            if path.startswith("v5/"):
                query["show_fields"] = "cost,polyline"

            def fetch():
                response = self.http.get(REST+path, params=dict(query,key=self.key))
                response.raise_for_status()
                obj = response.json()
                code = str(obj.get("infocode", obj.get("errcode","")))
                if str(obj.get("status",1))!="1" or str(obj.get("errcode",0))!="0":
                    raise AmapError("高德拒绝请求，请检查 Key、权限或配额，错误码 "+(code if code.isdigit() else "未知"))
                return parser(obj)
            try:
                output = self._recorded("amap_rest", name, dict(query,endpoint=path), fetch)
                self.preferred_path[name] = path
                return output
            except AmapError as exc:
                last = exc
        raise last

    def geo(self, address, city="福州"):
        return self.call("maps_geo", dict(address=address,city=city),
                         lambda r:r.get("results") or r["geocodes"])

    def geocode(self, address, city):
        def parse(body):
            item = (body.get("results") or body["geocodes"])[0]
            lng,lat = map(float,item["location"].split(","))
            standard = item.get("formatted_address") or item.get("formattedAddress")
            if not standard:
                parts = [item.get("province") or "", item.get("city") or "", item.get("district") or "", address]
                standard = "".join(p for p in parts if isinstance(p, str) and p)
            if not standard or not (-180<=lng<=180 and -90<=lat<=90):
                raise AmapError("缺少标准地址或有效坐标")
            return dict(lng=lng,lat=lat,formatted_address=standard,source="live_amap",
                        district=item.get("district") or "",level=item.get("level") or "")
        return self.call("maps_geo",dict(address=address,city=city),parse)

    def probe(self):
        # 不允许 REST 回退掩盖握手、工具发现或 MCP 天气失败。
        start = monotonic()
        names, weather, message = [], None, "高德 MCP 福州天气探活成功"
        try:
            names = self.initialize()
            if "maps_weather" not in names:
                raise AmapError("MCP 未发现 maps_weather")
            weather = self.rpc("tools/call",dict(name="maps_weather",arguments=dict(city="350100")),
                               lambda r:parse_weather(unpack(r)))
        except AmapError as exc:
            message = str(exc)
        return dict(success=weather is not None, tools=names, weather=weather, message=message,
                    calls=self.calls, latency_ms=round((monotonic()-start)*1000,2))

    def regeocode(self, location):
        def parse_regeo(r):
            if "addressComponent" in r:
                return r
            if "regeocode" in r:
                return r["regeocode"]
            if r.get("district"):
                parts = [r.get("province") or "", r.get("city") or "", r.get("district") or ""]
                return dict(addressComponent=r, formatted_address="".join(p for p in parts if isinstance(p, str) and p))
            raise AmapError("逆地理编码缺少区划信息")
        return self.call("maps_regeocode", dict(location=location), parse_regeo)

    def around(self, location, types="120302", radius=3000, page=1, offset=20):
        params = dict(location=location,types=types,radius=radius,page=page,offset=offset)
        # MCP 的周边查询部分版本仅支持关键词，按分类码过滤，缺失分类时回退。
        label = {"120302":"住宅小区", "120201":"写字楼", "060400":"超级市场"}.get(types,"")
        def classified(r):
            pois = parse_pois(r)
            if any(not p["typecode"] for p in pois):
                raise AmapError("需 REST 补全 POI 分类码")
            filtered = [p for p in pois if p["typecode"].startswith(types)]
            if pois and not filtered:
                raise AmapError("未匹配指定 POI 分类")
            return filtered
        return self.call("maps_around_search", params, classified, dict(params,keywords=label), page==1)

    def text_search(self, keywords, city="福州", page=1):
        return self.call("maps_text_search", dict(keywords=keywords,city=city,page=page,citylimit="true"),
                         parse_pois, allow_mcp=page==1)

    def bicycling(self, origin, destination):
        return self.call("maps_bicycling", dict(origin=origin,destination=destination), parse_route)

    def driving(self, origin, destination):
        args = dict(origin=origin,destination=destination)
        return self.call("maps_direction_driving", dict(args,extensions="all"), lambda r:parse_route(r, True), args)

    def weather(self):
        return self.call("maps_weather", dict(city="350100",extensions="base"), parse_weather, dict(city="350100"))
