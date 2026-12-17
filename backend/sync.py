"""分阶段同步，所有候选点均取得可用路线后再替换上一次快照。"""
import math
import threading

from . import data_store as ds
from .amap_client import AmapClient, AmapError, now

SYNC_LOCK = threading.Lock()


def location(p):
    return f"{p['lng']:.6f},{p['lat']:.6f}"


def barrier(line, bridges, ratio):
    for b in bridges:
        if any(ds.distance(dict(lng=x,lat=y), b)<200 for x,y in line):
            return "近桥·"+b["name"]+"（待核）"
    return "显著绕行" if ratio>1.5 else "路网可达"


def sync(key, prefer_mcp=True, radius=3000, max_communities=14, progress=lambda msg:None, transport=None):
    if not SYNC_LOCK.acquire(blocking=False):
        raise AmapError("另一同步任务仍在运行")
    try:
        with AmapClient(key, prefer_mcp, limit=120, transport=transport) as client:
            return collect(client, radius, max_communities, progress)
    finally:
        SYNC_LOCK.release()


TYPES = ("120302", "120201")


def quotas(limit):
    # 最大余数法，整数运算避免边界舍入误差。
    parts = [limit * w for w in (30, 35, 35)]
    counts = [n // 100 for n in parts]
    for i in sorted(range(3), key=lambda i: -(parts[i] % 100))[:limit-sum(counts)]:
        counts[i] += 1
    return counts


def stratified_sample(site, candidates, radius, limit):
    pools = [[[], []] for _ in range(3)]
    seen = set()
    ranked = sorted(((ds.distance(site, p), p) for p in candidates),
                    key=lambda v: (v[0], v[1]["id"], v[1]["typecode"]))
    for d, p in ranked:
        kind = p["typecode"][:6]
        if d > radius or kind not in TYPES or p["id"] in seen:
            continue
        seen.add(p["id"])
        ring = int(d > 1000) + int(d > 2000)
        pools[ring][TYPES.index(kind)].append(p)

    counts = quotas(min(limit, len(seen)))
    # 先保留各圈本身的配额，再向最近的有余量圈调剂。
    capacity = [sum(map(len, pair)) for pair in pools]
    for i in range(3):
        for j in sorted(range(3), key=lambda j: abs(j-i)):
            transfer = min(max(0, counts[i]-capacity[i]), max(0, capacity[j]-counts[j]))
            counts[i] -= transfer
            counts[j] += transfer
    sample = []
    for pair, n in zip(pools, counts):
        for _ in range(n):
            kind = int(len(sample) % 3 == 2)
            sample.append((pair[kind] or pair[1-kind]).pop(0))
    return sample


def supplement(client, site, candidates, radius, limit, reserve, warnings):
    # 原点首页通常全在仓门口。沿圈层中线做小半径补查，最终仍按原仓坐标判圈。
    # 每仓至多 8 次补查，预留后续仓的基础请求、骑行及协议回退预算。
    targets = quotas(limit)
    for i in (2, 1):
        low, high = i*1000, min(radius, (i+1)*1000)
        if high <= low or not targets[i]:
            continue
        mid = (low+high)/2
        # 高新区向东优先，沿乌龙江对岸寻找直线近、路网远的样本。
        for dx, dy in ((1, 0), (-1, 0)):
            for kind, code in enumerate(TYPES):
                available = {p["id"] for p in candidates if p["typecode"].startswith(code)
                             and low < ds.distance(site, p) <= high}
                office = sum(k % 3 == 2 for k in range(sum(targets[:i]), sum(targets[:i+1])))
                if len(available) >= (office if kind else targets[i]-office):
                    continue
                if client.calls + reserve >= client.limit:
                    return
                center = dict(lng=site["lng"]+dx*mid/(111195*math.cos(math.radians(site["lat"]))),
                              lat=site["lat"]+dy*mid/111195)
                try:
                    candidates.extend(client.around(location(center), code, max(100, int((high-low)/2))))
                except AmapError as exc:
                    warnings.append(f"{site['name']} {low}–{high}m 补查失败：{exc}")


def collect(client, radius, limit, progress):
    data = ds.read(ds.DEMO)
    communities, competitors, routes, warnings = {}, {}, [], []
    progress("查询福州实时天气")
    weather = client.weather()
    for index, site in enumerate(data["sites"]):
        origin = location(site)
        name = site["name"]
        progress(f"{name} · 获取南通补货路径和周边住宅、办公、商超")
        site["replenishment"] = dict(client.driving(location(data["hub"]),origin), source="live_amap")
        candidates = []
        for code in (*TYPES, "060400"):
            pois = [p for p in client.around(origin,code,radius) if ds.distance(site,p)<=radius]
            if code=="060400":
                competitors.update({p["id"]:p for p in pois})
            else:
                candidates.extend(pois)
        remaining = len(data["sites"])-index-1
        supplement(client, site, candidates, radius, limit, limit+remaining*(limit+4)+4, warnings)
        sample = stratified_sample(site, candidates, radius, limit)
        count = 0
        for i,p in enumerate(sample,1):
            progress(f"{name} · 骑行 {i}/{len(sample)} {p['name']}")
            try:
                path = client.bicycling(origin, location(p))
            except AmapError as exc:
                warnings.append(f"{name}/{p['name']}：{exc}")
                if client.calls >= client.limit:
                    raise
                continue
            meters = path["distance_m"]
            ratio = meters/max(ds.distance(site,p),1)
            tag = barrier(path["route_polyline"],data["bridges"],ratio)
            routes.append(ds.route(site,p,meters,path["duration_min"],path["route_polyline"],tag,"live_amap"))
            communities[p["id"]] = dict(p, daily_orders=92 if p["typecode"].startswith("120302") else 68,
                                         demand_source="scenario_assumption")
            count += 1
        if not count:
            raise AmapError(name+" 未取得可用 POI 和完整骑行路线，已保留旧快照")
    data.update(data_mode="live_amap", synced_at=now(), calls=client.calls, radius=radius,
                weather=weather, routes=routes, communities=list(communities.values()),
                competitors=list(competitors.values()), warnings=warnings,
                provenance="高德实况、周边 POI、骑行与普通驾车路线。三圈层抽样 + 住宅92单/办公68单演示假设。站点、桥河参考线、既有仓及财务参数沿用基线，抽样不代表全部市场。")
    ds.save(ds.LIVE,data)
    return dict(data_mode=data["data_mode"], calls=client.calls, communities=len(communities),
                routes=len(routes), warnings=warnings, synced_at=data["synced_at"])
