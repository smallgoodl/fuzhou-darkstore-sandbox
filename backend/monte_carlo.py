"""按月联合抽样，独立风险因子；跨仓复用同一个种子，减少比较噪声。"""
import numpy as np


def _multiplier(rng, n, sd, low, high):
    # 拒绝重采样，不在截断点堆积概率质量。
    values = rng.normal(1, sd, n)
    while (bad := (values < low) | (values > high)).any():
        values[bad] = rng.normal(1, sd, bad.sum())
    return values


def _bins(profit):
    lo, hi = float(profit.min()), float(profit.max())
    # 跨零时把 0 对齐到箱边界，严格正利润才染绿。
    if lo < 0 < hi:
        left = max(1, min(15, round(-16*lo/(hi-lo))))
        width = max(-lo/left, hi/(16-left))
        edges = np.arange(-left, 17-left)*width
        edges[0], edges[-1] = min(edges[0], lo), max(edges[-1], hi)
    else:
        if lo == hi:
            if hi <= 0:
                lo -= 16
            else:
                hi += 16
        edges = np.linspace(lo, hi, 17)
    counts, _ = np.histogram(profit, bins=edges)
    return [dict(bin_start=float(a), bin_end=float(b), count=int(c), is_profit=bool(a >= 0))
            for a,b,c in zip(edges, edges[1:], counts)]


def simulate(row, iterations=1000, seed=20261227, histogram=True):
    u = row["ue"]
    p = u["inputs"]
    stress, net = p["weather_stress_mode"], p["net_incremental"]
    rng = np.random.default_rng(seed)
    n = iterations
    orders = 30*u["daily_orders"]*_multiplier(rng, n, .20 if stress else .16, .55, 1.45)
    ticket = p["avg_ticket_yuan"]*_multiplier(rng, n, .06, .82, 1.18)
    loss = np.maximum(1, rng.normal(p["spoilage_rate_pct"]+int(stress), .8, n))
    delivery = u["delivery_cost_per_order"]*_multiplier(rng, n, .10, .80, 1.40)
    if net:
        orders *= 1-np.clip(u["cannibalization_deduction_pct"]*.01*rng.uniform(.75, 1.25, n), 0, .85)
    profit = orders*(ticket*(p["gross_margin_pct"]-loss)/100-p["pick_pack_cost_per_order"]-delivery)
    profit -= u["monthly_fixed_cost"]
    capex = p["capex_wan"]*10000
    positive = profit > 0
    probability = 100*int(positive.sum())/n
    quantiles = np.percentile(profit, [10,25,50,75,90])
    grade = ("A级·稳健优选" if probability >= 90 and quantiles[0] > 0 else
             "B级·可控推进" if probability >= 75 else "C级·高波谨慎" if probability >= 55 else "D级·高损预警")
    result = dict(site_id=row["site_id"], site_name=row["name"], data_mode=row["data_mode"],
                  iterations=n, seed=seed, basis="净增量" if net else "账面",
                  profit_probability_pct=probability, risk_grade=grade,
                  mean_monthly_profit=float(profit.mean()), std_monthly_profit=float(profit.std()))
    for m in (18,24):
        result[f"payback_{m}m_probability_pct"] = 100*int((positive & (profit*m >= capex)).sum())/n
    for q, value in zip((10,25,50,75,90), quantiles):
        result[f"p{q}_monthly_profit"] = float(value)
    if histogram:
        result["histogram"] = _bins(profit)
    return result
