import math

from .data_store import distance, get_site
from .schemas import Inputs, Score
from .ue_model import simulate


def overlap_rate(site, stores):
    """本地等距近似，沿横轴按10米切片，合并老仓圆的纵向交集，避免重复扣除。"""
    centers = [((s["lng"]-site["lng"])*111195*math.cos(math.radians(site["lat"])),
                (s["lat"]-site["lat"])*111195) for s in stores if distance(site, s) < 6000]
    total = covered = 0
    for x in range(-2995, 3000, 10):
        h = math.sqrt(9000000-x*x)
        total += 2*h
        segments = []
        for u, v in centers:
            if abs(x-u) < 3000:
                dy = math.sqrt(9000000-(x-u)**2)
                segments.append((v-dy, v+dy))
        end = -h
        for a, b in sorted(segments):
            covered += max(0, min(h,b)-max(end,a))
            end = max(end,b)
    return min(1., covered/total)


def metrics(data, site, sla=25):
    nodes = {c["id"]: c for c in data["communities"]}
    routes = [r for r in data["routes"] if r["site_id"] == site["id"]]
    good = [r for r in routes if r["riding_duration_min"] <= sla]
    blind = [dict(r, name=nodes[r["community_id"]]["name"]) for r in routes
             if r["straight_distance_m"] <= 3000 and r["riding_duration_min"] > sla]

    def weight(r):
        return nodes[r["community_id"]]["daily_orders"]

    orders = sum(map(weight, good))
    excess = sum(weight(r)*max(r["riding_distance_m"]/1000-1.5, 0) for r in good)
    return dict(covered_ids=[r["community_id"] for r in good], blind_spots=blind,
                avg_riding_min=sum(weight(r)*r["riding_duration_min"] for r in good)/max(orders,1),
                covered_count=len(good), route_count=len(routes), daily_orders=orders,
                weighted_excess_km=excess/max(orders,1),
                avg_detour_ratio=sum(weight(r)*r["detour_ratio"] for r in good)/max(orders,1),
                same_brand_overlap_rate=overlap_rate(site, data["existing_brand_stores"]),
                competitor_count=sum(distance(site,c)<=3000 for c in data["competitors"]),
                sla_pass_rate=len(good)/max(len(routes),1))


def evaluate(data, request, sid=None):
    site = get_site(data, sid or request.site_id)
    m = metrics(data, site, request.max_riding_min)
    params = {k:v for k,v in site.items() if k in Inputs.model_fields}
    params.update(daily_orders=m["daily_orders"])
    params.update(request.overrides.model_dump(exclude_unset=True))
    for field in ("weather_stress_mode", "net_incremental"):
        if getattr(request, field) is not None:
            params[field] = getattr(request, field)
    ue = simulate(Inputs(**params), m["weighted_excess_km"], site["replenishment"]["distance_m"],
                  m["same_brand_overlap_rate"])
    return dict(site_id=site["id"], name=site["name"], source=site["source"],
                data_mode=data["data_mode"], metrics=m, ue=ue)


def ranking(data, request):
    rows = []
    weights = request.weights if isinstance(request, Score) else Score().weights
    for site in data["sites"]:
        row = evaluate(data, request, site["id"])
        m, ue = row["metrics"], row["ue"]
        components = dict(
            demand=min(100, m["daily_orders"]/20),
            access=60*m["sla_pass_rate"]+0.4*site["truck_access_score"],
            competition=max(0, 100-8*m["competitor_count"]-100*m["same_brand_overlap_rate"]),
            economics=min(100, max(0, 40+ue["annual_roi_pct"]/2)))
        score = sum(components[k]*v for k,v in weights.items())/sum(weights.values())
        rows.append(dict(row, components=components, score=round(score, 3)))
    return sorted(rows, key=lambda r: -r["score"])
