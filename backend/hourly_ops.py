"""按有效覆盖的需求权重混合三类日内曲线。排班按门店履约单量，包含老仓转单。"""
from math import ceil

# 每行独立归一化；形状为运营假设，未使用真实交易流水。
PROFILES = {
    "住宅": [1,1,1,1,1,2,5,11,14,10,6,6,5,4,4,5,8,15,20,14,8,5,3,2],
    "办公": [1,1,1,1,1,1,2,3,5,6,7,15,20,14,7,6,7,12,16,12,9,4,2,1],
    "高校": [3,2,1,1,1,1,1,2,3,4,5,7,9,8,10,12,10,9,11,15,20,19,15,7],
}


def archetype(c):
    code = str(c.get("typecode",""))
    if code.startswith("120302"):
        return "住宅"
    if code.startswith(("1202", "1201")):
        return "办公"
    text = " ".join(str(c.get(k,"")) for k in ("type","kind","archetype","name")).lower()
    if code.startswith("141201") or any(k in text for k in ("高校","大学","学院","师大","校区","campus","university")):
        return "高校"
    if any(k in text for k in ("办公","写字楼","园区","工业园","产业园","大厦","商务","soho","office",
                               "政府","电视中心","融侨中心","银行","财富中心","茶亭国际")):
        return "办公"
    return "住宅"


def schedule(data, row, detail=True):
    m, u = row["metrics"], row["ue"]
    weights = dict.fromkeys(PROFILES, 0)
    covered = set(m["covered_ids"])
    for c in data["communities"]:
        if c["id"] in covered:
            weights[archetype(c)] += c["daily_orders"]
    total = sum(weights.values())
    mix = {k: v/total if total else 0 for k,v in weights.items()}
    shares = [sum(mix[k]*v[h]/sum(v) for k,v in PROFILES.items()) if total else 1/24 for h in range(24)]
    shares[-1] = 1-sum(shares[:-1])
    pct = [round(s*100, 6) for s in shares]
    pct[-1] = 100-sum(pct[:-1])
    stress = u["inputs"]["weather_stress_mode"]
    handling, batch = (11, 1.35) if stress else (8, 1.65)
    ride = m["avg_riding_min"]
    trip = ride+handling
    uph = 60*batch/trip
    daily = u["daily_orders"]
    base = ceil(daily/24/uph*1.15)
    rows = []
    for h, share in enumerate(shares):
        orders = daily*share
        riders = ceil(orders/uph)
        rows.append(dict(hour=h, label=f"{h:02d}:00", order_share=share, order_share_pct=pct[h],
                         orders=orders, riders_needed=riders, base_fulltime_riders=base,
                         crowdsourced_gap=max(0, riders-base), is_peak=7<=h<=9 or 11<=h<=13 or 17<=h<=22))
    peak = max(rows, key=lambda r:r["orders"])
    evening = max(rows[17:23], key=lambda r:r["orders"])
    gap = peak["crowdsourced_gap"]
    advice = (f"{row['name']}在 {peak['label']} 前安排 {base} 名常驻骑手，另预留 {gap} 名众包骑手，"
              f"峰值需 {peak['riders_needed']} 人在岗。")
    if not total:
        advice = "当前 SLA 无有效需求，分时占比按均匀分布占位，骑行时间缺失，请先核实路线再排班。"
    result = dict(site_id=row["site_id"], site_name=row["name"], data_mode=row["data_mode"],
                  weather_stress_mode=stress, daily_orders=daily, rider_uph=uph,
                  avg_riding_min=ride, trip_min=trip, handling_min=handling, orders_per_trip=batch,
                  archetype_mix=mix, peak_hour=peak["hour"], peak_orders=peak["orders"],
                  peak_riders_needed=peak["riders_needed"], base_fulltime_riders=base,
                  max_crowdsourced_gap=gap, evening_peak=evening, recommendation=advice)
    if detail:
        result["hourly"] = rows
    return result
