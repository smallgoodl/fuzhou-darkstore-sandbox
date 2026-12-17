"""自定义仓的高德采集与本地地标回退。"""
from . import data_store as ds
from .amap_client import AmapClient, AmapError, now
from .sync import barrier, location

# GCJ-02。补充快照未覆盖的地点，标识对应 https://www.amap.com/place/{id}。
LANDMARKS = {
    "烟台山": ("烟台山公园",119.315527,26.044964,"B024F05AB8"),
    "奥体中心": ("福州海峡奥林匹克体育中心",119.284490,26.019456,"B024F0ZX4I"),
    "五四北泰禾": ("五四北泰禾广场公交站",119.326116,26.139210,"BV10209062"),
    "马尾": ("马尾罗星塔公园",119.457264,25.980620,"B024F03YLM"),
}
ALIASES = {"大学城":"福州大学旗山校区","苏万宝":"苏宁广场","宝龙广场":"宝龙城市广场",
           "晋安湖":"晋安湖公园周边","仓山万达":"仓山万达广场商住区","三坊七巷":"三坊七巷吉庇巷",
           "东二环泰禾":"东二环泰禾广场东区","福建师大":"福建师范大学旗山校区",
           "福州大学":"福州大学旗山校区","乐堤港":"远洋德呈乐堤港片区","金山碧水":"金山碧水·中庚城片区"}


def landmark(address, city):
    if city not in ("福州","福州市","350100","福建省福州市"):
        raise ValueError("本地地标仅支持福州，请配置 AMAP_WEB_KEY")
    nodes = {c["name"]: c for c in ds.read(ds.DEMO)["communities"]}
    choices = {**nodes, **{k:nodes[v] for k,v in ALIASES.items()}}
    for k,(name,x,y,poi) in LANDMARKS.items():
        choices[k] = dict(name=name,lng=x,lat=y,source_url="https://www.amap.com/place/"+poi)
        choices[name] = choices[k]
    for k in sorted(choices,key=len,reverse=True):
        if k in address:
            c = choices[k]
            return dict(source="local_landmark_fallback", formatted_address="福州市"+c["name"],
                        lng=c["lng"], lat=c["lat"], source_url=c["source_url"],
                        warnings=["仅匹配本地地标参考点，未核验具体门牌，请在地图上确认。"])
    raise ValueError("未匹配福州地标，请尝试烟台山、大学城等名称，或配置 AMAP_WEB_KEY")


def _fetch(client, data, site):
    origin = location(site)
    address = client.regeocode(origin)
    components = address.get("addressComponent")
    district = components.get("district") if isinstance(components,dict) else None
    standard = address.get("formatted_address")
    if not isinstance(district,str) or not district or not isinstance(standard,str) or not standard:
        raise AmapError("逆地理编码缺少区划或地址")
    freight = client.driving(location(data["hub"]), origin)
    targets = sorted(data["communities"],key=lambda c:ds.distance(site,c))[:8]
    if not targets:
        raise AmapError("当前快照没有需求点")
    routes = []
    for c in targets:
        path = client.bicycling(origin, location(c))
        line = path["route_polyline"]
        meters = path["distance_m"]
        tag = barrier(line,data["bridges"],meters/max(ds.distance(site,c),1))
        routes.append(ds.route(site,c,meters,path["duration_min"],line,tag,"live_amap_custom"))
    # 交易式发布，部分失败时不把估算线路混入采集结果。
    site.update(address=standard, district=district, source="live_amap_custom", synced_at=now(),
                replenishment=dict(freight,source="live_amap_custom"), route_mode=data["data_mode"],
                targets=[[c["id"],*ds.xy(c)] for c in targets])
    return routes


def create_custom(req, key):
    data = ds.snapshot(req.data_mode)
    site = ds.new_site(data,req.model_dump(exclude={"use_live_amap","data_mode"}))
    saved, warnings, calls = [], [], 0
    if key and req.use_live_amap:
        # MCP 握手 3 次 + 10 次业务请求超出 12 次预算，直接使用注册表对应的 Web 服务。
        with AmapClient(key,prefer_mcp=False,limit=12) as client:
            try:
                saved = _fetch(client,data,site)
            except AmapError as exc:
                warnings.append(f"高德采集未完成（{exc}），整仓改用本地几何估算。")
            calls = client.calls
    else:
        why = "未配置 AMAP_WEB_KEY" if not key else "已关闭实时采集"
        warnings.append(why+"，采用本地几何估算。")
    routes = ds.custom_routes(data,site,saved)
    ds.save_custom(site,saved)
    return dict(site=site, routes=routes, warnings=warnings, calls=calls, source=site["source"],
                data_mode=data["data_mode"])
