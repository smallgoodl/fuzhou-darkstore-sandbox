"""本地 JSON 存储。快照原子发布，演示数据和自定义点分离。"""
import json
import math
import os
import tempfile
import threading
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
LOCK = threading.RLock()
DEMO = "fuzhou_demo_snapshot.json"
LIVE = "amap_live_snapshot.json"
CUSTOM = "custom_sites.json"
AUDIT = "amap_audit_log.json"


def env(key, default=""):
    if key in os.environ:
        return os.environ[key].strip()
    path = ROOT / ".env"
    if path.exists():
        for line in path.read_text(encoding="utf-8-sig").splitlines():
            k, _, v = line.partition("=")
            if k.strip() == key:
                return v.strip().strip("'\"")
    return default


def read(name):
    return json.loads((DATA / name).read_text(encoding="utf-8"))


def save(name, data):
    body = json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False) + "\n"
    with tempfile.NamedTemporaryFile(dir=DATA, suffix=".tmp", delete=False) as fp:
        tmp = Path(fp.name)
        fp.write(body.encode())
    try:
        tmp.replace(DATA / name)
    finally:
        tmp.unlink(missing_ok=True)


def distance(a, b):
    p, q = map(math.radians, [a["lat"], b["lat"]])
    dl = math.radians(b["lng"] - a["lng"])
    h = math.sin((p-q)/2)**2 + math.cos(p)*math.cos(q)*math.sin(dl/2)**2
    return round(12742000 * math.asin(math.sqrt(h)))


def xy(p):
    return [p["lng"], p["lat"]]


def route(site, community, meters, minutes, line, tag, source):
    d = distance(site, community)
    return dict(site_id=site["id"], community_id=community["id"], straight_distance_m=d,
                riding_distance_m=meters, riding_duration_min=minutes, detour_ratio=meters/max(d, 1),
                barrier_tag=tag, route_polyline=line, source=source)


def estimate(site, c, ratio=1.23, tag="直达顺畅", bridge=None, delay=0, source="demo_estimate"):
    via = bridge if isinstance(bridge, list) else ([bridge] if bridge else [])
    points = [site, *via, c]
    anchors = list(map(xy, points))
    line = [anchors[0]]
    for (x, y), (u, v) in zip(anchors, anchors[1:]):
        for i in range(1, 9):
            t = i / 8
            k = .06 * math.sin(math.pi*t)**2
            line.append([round(x+(u-x)*t+(v-y)*k, 6), round(y+(v-y)*t-(u-x)*k, 6)])
    meters = max(round(distance(site, c)*ratio),
                 sum(distance(a,b) for a,b in zip(points, points[1:])) if via else 1)
    return route(site, c, meters, round(2+meters/220+delay, 1), line, tag, source)


def crossings(data, a, b):
    """线段相交参数 t 沿配送方向递增。半开区间处理河道折点，切触不算过江。"""
    x,y = xy(a)
    dx,dy = b["lng"]-x,b["lat"]-y
    hits = []
    for river in data["rivers"]:
        line = river["polyline"]
        bridges = [p for p in data["bridges"] if xy(p) in line]
        for (u,v),(w,z) in zip(line,line[1:]):
            f = dx*(v-y)-dy*(u-x)
            g = dx*(z-y)-dy*(w-x)
            if (f>0)==(g>0) or not bridges:
                continue
            t = ((u-x)*(z-v)-(v-y)*(w-u))/(g-f)
            if 0 < t < 1:
                point = dict(lng=x+t*dx, lat=y+t*dy)
                bridge = min(bridges, key=lambda p:distance(p,point))
                hits.append((t,river["name"],bridge))
    result = []
    for hit in sorted(hits, key=lambda h:h[0]):
        if result and result[-1][1]==hit[1] and abs(result[-1][0]-hit[0])<1e-9:
            result.pop()
        else:
            result.append(hit)
    return result


def local_route(data, site, c):
    hits = crossings(data,site,c)
    via = [p for _,_,p in hits]
    tag = "、".join("跨"+name+"·"+p["name"] for _,name,p in hits) or "同岸估算"
    return estimate(site,c,ratio=1.23+.42*len(via),tag=tag,bridge=via,
                    delay=3*len(via),source="custom_estimate")


def get_site(data, sid):
    for s in data["sites"]:
        if s["id"] == sid:
            return s
    raise ValueError("候选仓不存在，请刷新总览后选择")


def snapshot(mode="auto"):
    live = mode == "live_amap" or (mode == "auto" and (DATA/LIVE).exists())
    if live and not (DATA/LIVE).exists():
        raise ValueError("没有实时快照，请先配置高德并同步")
    data = read(LIVE if live else DEMO)
    if (DATA/CUSTOM).exists():
        for site in read(CUSTOM):
            saved = site.pop("_routes", [])
            routes = custom_routes(data,site,saved)
            if saved and routes is not saved:
                data.setdefault("warnings", []).append(site["name"]+"的需求快照已变，骑行路线改用本地估算")
            site["riding_source"] = "live_amap_custom" if saved and routes is saved else "custom_estimate"
            data["sites"].append(site)
            data["routes"].extend(routes)
    return data


def custom_routes(data, site, saved):
    nearest = sorted(data["communities"],key=lambda c:distance(site,c))
    if saved and site["route_mode"]==data["data_mode"] and site["targets"]==[
            [c["id"],*xy(c)] for c in nearest[:8]]:
        return saved
    return [local_route(data,site,c) for c in nearest if distance(site,c)<=3000]


def validate_site(values):
    sites = read(CUSTOM) if (DATA/CUSTOM).exists() else []
    if len(sites) >= 10:
        raise ValueError("本地沙盘最多添加10个自定义点，避免组合枚举过大")
    if any(distance(values,s)<10 for s in sites+read(DEMO)["sites"]):
        raise ValueError("与已有候选点相距不足10米")
    return sites


def new_site(data, values):
    validate_site(values)
    hub = data["hub"]
    via = [p for _,_,p in crossings(data,hub,values)]
    points = [hub,*via,values]
    meters = max(round(distance(hub,values)*1.35),sum(distance(a,b) for a,b in zip(points,points[1:])))
    return dict(values, id="custom_"+uuid.uuid4().hex[:10], source="custom_estimate",
                replenishment=dict(distance_m=meters, duration_min=round(meters/500,1),
                                   source="custom_estimate"))


def save_custom(site, routes):
    with LOCK:
        sites = validate_site(site)
        save(CUSTOM, sites+[dict(site,_routes=routes)])


def add_custom(values):
    """保留旧版直接写入估算仓的 Python 入口。"""
    site = new_site(read(DEMO), values)
    save_custom(site, [])
    return site


def delete_custom(site_id):
    with LOCK:
        sites = read(CUSTOM) if (DATA/CUSTOM).exists() else []
        remaining = [s for s in sites if s["id"]!=site_id]
        if not site_id.startswith("custom_") or len(remaining)==len(sites):
            raise ValueError("仅能删除已存在的自定义仓")
        save(CUSTOM,remaining)
        return dict(deleted=True,site_id=site_id)
