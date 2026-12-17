"""在相同情景下从 B 走到 A。前七项按账面，最后一项单独调整老仓贡献。"""
from .analytics import ranking
from .hourly_ops import schedule
from .monte_carlo import simulate


def enrich(data, row):
    return dict(row, monte_carlo_summary=simulate(row, histogram=False),
                hourly_summary=schedule(data, row, detail=False))


def _ledger(u):
    n = 30*u["daily_orders"]
    return {
        "毛利规模差": n*u["gross_profit_per_order"],
        "生鲜损耗差": -n*u["spoilage_per_order"],
        "拣货包材差": -n*u["inputs"]["pick_pack_cost_per_order"],
        "骑手履约成本差（含绕行差异）": -n*u["delivery_cost_per_order"],
        "月租金差": -u["monthly_rent"],
        "仓内固定运营差": -u["inputs"]["fixed_staff_utilities_month"],
        "南通大仓干线补货差": -u["monthly_replenishment_cost"],
        "净增量蚕食影响差": u["monthly_net_profit"]-u["monthly_book_profit"],
    }


def bridge(a, b):
    left, right = _ledger(a["ue"]), _ledger(b["ue"])
    # 按累计余额取分，避免八次独立舍入造成尾差。
    start = b["ue"]["monthly_net_profit"]
    end = a["ue"]["monthly_net_profit"]
    balance, cents = 0., 0
    parts = []
    for label in left:
        balance += left[label]-right[label]
        next_cents = round(balance*100)
        parts.append(dict(label=label, value=(next_cents-cents)/100))
        cents = next_cents
    delta = end-start
    winner = (a if delta>0 else b) if abs(delta)>=.005 else None
    verdict = f"{winner['name']}月净利领先 {abs(delta):,.2f} 元" if winner else "两仓月净利持平"
    top = sorted(parts, key=lambda item:-abs(item["value"]))[:2]
    factors = "、".join(f"{x['label']} {x['value']:+,.2f} 元" for x in top)
    return dict(site_a=a, site_b=b, profit_bridge=parts, profit_delta=delta,
                winner_site_id=winner["site_id"] if winner else None, top_factors=top,
                headline_verdict=f"{verdict}，从 B（{b['name']}）到 A（{a['name']}）影响最大的两项为{factors}。")


def compare(data, req, first, second=None):
    rows = {r["site_id"]:r for r in ranking(data, req)}
    if first not in rows or (second is not None and second not in rows):
        raise ValueError("候选仓不存在，请刷新总览后选择")
    a = rows.pop(first)
    b = rows[second] if second else max(rows.values(), key=lambda r:r["ue"]["monthly_net_profit"])
    return bridge(enrich(data,a), enrich(data,b))
