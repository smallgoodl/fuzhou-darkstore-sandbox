"""CP-SAT 决策与独立组合表使用相同的整数分值，利润以每月百元为单位。"""
from itertools import combinations
from time import perf_counter

from ortools.sat.python import cp_model

from .analytics import evaluate


def optimize(data, req):
    start = perf_counter()
    rows = [evaluate(data, req, s["id"]) for s in data["sites"]]
    ids = [r["site_id"] for r in rows]
    nodes = {c["id"]: c for c in data["communities"]}
    covers = {r["site_id"]: set(r["metrics"]["covered_ids"]) for r in rows}
    rents = {r["site_id"]: round(100*r["ue"]["monthly_rent"]) for r in rows}
    profits = {r["site_id"]: r["ue"]["monthly_incremental_profit"] for r in rows}
    budget = round(100*req.max_monthly_rent_budget)
    profit = {s: round(req.profit_weight*v) for s,v in profits.items()}
    gain = {c: round(100*req.coverage_weight*n["daily_orders"]) for c,n in nodes.items()}
    penalty = {c: round(100*req.overlap_weight*n["daily_orders"]) for c,n in nodes.items()}
    model = cp_model.CpModel()
    x = {s: model.NewBoolVar(s) for s in ids}
    count = sum(x.values())
    model.Add(count == req.k_stores if req.exact_k else count <= req.k_stores)
    model.Add(sum(x[s]*rents[s] for s in ids) <= budget)
    objective = sum(profit[s]*x[s] for s in ids)
    for c in nodes:
        y = model.NewBoolVar("covered_"+c)
        overlap = model.NewBoolVar("overlap_"+c)
        n = sum(x[s] for s in ids if c in covers[s])
        model.Add(y <= n)
        model.Add(n <= len(ids)*y)
        model.Add(n-1 <= len(ids)*overlap)
        model.Add(n >= 2*overlap)
        objective += gain[c]*y-penalty[c]*overlap
    model.Maximize(objective)
    solver = cp_model.CpSolver()
    solver.parameters.num_search_workers = 1
    solver.parameters.max_time_in_seconds = 10
    status = solver.Solve(model)
    elapsed = round((perf_counter()-start)*1000, 3)
    table = []
    best = None
    if status in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        selected = [s for s in ids if solver.Value(x[s])]
        for k in range(req.k_stores if req.exact_k else 0, min(len(ids),req.k_stores)+1):
            for combo in combinations(ids, k):
                rent = sum(rents[s] for s in combo)
                if rent > budget:
                    continue
                seen, dup = set(), set()
                for s in combo:
                    dup.update(seen & covers[s])
                    seen.update(covers[s])
                value = sum(gain[c] for c in seen)+sum(profit[s] for s in combo)-sum(penalty[c] for c in dup)
                row = dict(site_ids=list(combo), objective=value/100, monthly_rent=rent/100,
                           monthly_incremental_profit=sum(profits[s] for s in combo),
                           unique_daily_orders=sum(nodes[c]["daily_orders"] for c in seen),
                           covered_ids=sorted(seen), overlap_ids=sorted(dup))
                table.append(row)
                if list(combo) == selected:
                    best = dict(row, covered_communities=[nodes[c] for c in sorted(seen)],
                                overlap_communities=[nodes[c] for c in sorted(dup)])
        table.sort(key=lambda r: (-r["objective"], r["site_ids"] != selected))
    return dict(status=solver.StatusName(status), elapsed_ms=elapsed, best=best, combinations=table,
                data_mode=data["data_mode"], message="" if best else "没有可用解，请检查仓数与租金预算或放宽限制")
