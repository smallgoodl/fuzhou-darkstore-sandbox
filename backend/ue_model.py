"""按自然月30天。CM2 为扣除仓内及干线固定成本后的单仓贡献。"""
from .schemas import Inputs

VOLUMES = range(400, 2201, 150)


def simulate(p: Inputs, excess_km=0., replenishment_m=11400, overlap_rate=0.):
    stress = p.weather_stress_mode
    deduction = p.cannibalization_deduction_pct
    if deduction is None:
        deduction = overlap_rate * 50
    retain = 1 - deduction / 100
    ticket = p.avg_ticket_yuan
    gross = ticket * p.gross_margin_pct / 100
    loss = ticket * (p.spoilage_rate_pct + int(stress)) / 100
    premium = excess_km * p.extra_km_subsidy
    delivery = (p.base_delivery_fee + premium) * (1.35 if stress else 1)
    variable = loss + p.pick_pack_cost_per_order + delivery
    cm1 = gross - variable
    rent = p.area_sqm * p.rent_per_sqm_month
    freight = replenishment_m / 1000 * 2 * 1.5 * 30 * p.replenishment_cost_per_km
    fixed = rent + p.fixed_staff_utilities_month + freight
    investment = p.capex_wan * 10000

    def volume(orders):
        n = orders * 30
        book = n * cm1 - fixed
        incremental = n * cm1 * retain - fixed
        net = incremental if p.net_incremental else book
        effective = n * (retain if p.net_incremental else 1)
        return dict(daily_orders=orders, effective_daily_orders=effective/30,
                    monthly_net_profit=net, monthly_book_profit=book,
                    monthly_incremental_profit=incremental,
                    net_margin_pct=100*net/(ticket*effective) if effective else None,
                    payback_months=investment/net if net > 0 else None,
                    annual_roi_pct=1200*net/investment)

    orders = p.daily_orders * (1.25 if stress else 1)
    result = volume(orders)
    n = 30 * result["effective_daily_orders"]
    be = fixed/(30*cm1) if cm1 > 0 else None
    rows = [("月毛利总额", n*gross), ("生鲜损耗", -n*loss), ("拣货包材", -n*p.pick_pack_cost_per_order),
            ("骑手履约", -n*delivery), ("月租金", -rent), ("仓内固定人工水电", -p.fixed_staff_utilities_month),
            ("干线补货", -freight), ("月净利润", result["monthly_net_profit"])]
    return dict(**result, inputs=p.model_dump(), cannibalization_deduction_pct=deduction,
                gmv_per_order=ticket, gross_profit_per_order=gross, spoilage_per_order=loss,
                weighted_excess_km=excess_km, base_delivery_fee=p.base_delivery_fee,
                distance_premium=premium, weather_premium=delivery-(p.base_delivery_fee+premium),
                delivery_cost_per_order=delivery, variable_cost_per_order=variable, cm1=cm1,
                cm2=result["monthly_net_profit"], monthly_gmv=n*ticket, monthly_book_gmv=30*orders*ticket,
                monthly_gross_profit=n*gross, monthly_variable_cost=n*variable, monthly_fixed_cost=fixed,
                monthly_rent=rent, monthly_replenishment_cost=freight, breakeven_daily_orders=be,
                incremental_breakeven_daily_orders=be/retain if be is not None and retain else None,
                warning="" if be is not None else "单均贡献毛利为负，无法靠放量盈利",
                sensitivity_curve=[volume(v) for v in VOLUMES],
                waterfall=[dict(label=k, value=v) for k, v in rows])
