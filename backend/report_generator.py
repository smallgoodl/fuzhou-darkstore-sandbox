"""HTML 和 Markdown 共用同一份评审表格和口径。"""
from html import escape

from .amap_client import CAPABILITY_REGISTRY, audit
from .analytics import evaluate, ranking
from .assistant import fmt
from .compare import bridge, enrich
from .optimizer import optimize

STYLE = """
@page {size:A4; margin:15mm 14mm}
*{box-sizing:border-box}
body{margin:0;background:#edf2f3;color:#172e40;font:15px/1.7 "Microsoft YaHei",sans-serif}
main{margin:32px auto;padding:40px;max-width:1100px;background:white}
h1{background:#10374a;color:white;padding:24px;border-bottom:5px solid #16a08d;font-size:26px}
h2{color:#095e60;font-size:19px;border-bottom:1px solid #bdd5d4;margin-top:28px}
p{margin:.6em 0} strong{color:#09605a} small{color:#496075}
table{width:100%;border-collapse:collapse;font-size:13px;font-variant-numeric:tabular-nums}
td,th{text-align:right;padding:7px;border-bottom:1px solid #d8e4e5;overflow-wrap:anywhere}
td:first-child,th:first-child{text-align:left;max-width:15em}
tr:nth-child(even){background:#f1f7f7}th{background:#deedec;color:#174f53}
.neg{color:#ac3737}.pos{color:#027464}
.stress{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:8px;break-inside:avoid}
.stress section{padding:10px;border-top:3px solid #14786c;background:#f1f7f7}
.stress b,.stress span{display:block;overflow-wrap:anywhere}
.stress b{font-size:1.1em}.stress span{color:#934622}
h1,h2,thead{break-after:avoid}tr,p{break-inside:avoid}
@media print{
 body,main{margin:0;padding:0;background:white;font-size:10pt}
 h1{color:#10374a;background:white;padding:0 0 8pt;font-size:18pt}
 h2{font-size:13pt;margin-top:14pt}
 table{font-size:8pt;width:100%}td,th{padding:3pt}thead{display:table-header-group}
 .stress section{padding:4pt}.stress{font-size:9pt}
 h2,thead{break-after:avoid-page}table{break-inside:avoid}
}
"""


def generate(data, req):
    html = req.format=="html"
    blocks = []
    def add(tag, text):
        safe = escape(str(text), quote=False).replace("\n"," ")
        if html:
            blocks.append(f"<{tag}>{safe}</{tag}>")
        else:
            blocks.append({"h1":"# ","h2":"## "}.get(tag,"")+safe)

    def table(headers, records):
        if html:
            def cell(value):
                text = escape(str(value))
                cls = "neg" if text.startswith("-") else "pos" if text.startswith("+") else ""
                return f'<td class="{cls}">{text}</td>'
            head = "".join(f"<th>{escape(h)}</th>" for h in headers)
            body = "".join("<tr>"+"".join(map(cell,row))+"</tr>" for row in records)
            blocks.append(f"<table><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table>")
        else:
            def line(row):
                return "| "+" | ".join(escape(str(x),quote=False).replace("|","&#124;").replace("\n"," ") for x in row)+" |"
            blocks.append("\n".join([line(headers),line(["---"]+["---:"]*(len(headers)-1)),*map(line,records)]))

    rows = [enrich(data,r) for r in ranking(data,req)]
    selected = next((r for r in rows if r["site_id"]==req.site_id),None)
    if not selected:
        raise ValueError("候选仓不存在")
    peer = max((r for r in rows if r!=selected),key=lambda r:r["ue"]["monthly_net_profit"])
    pk = bridge(selected,peer)
    mc, ops = selected["monte_carlo_summary"], selected["hourly_summary"]
    solution = optimize(data,req)
    best = solution["best"]
    weather = "台风暴雨" if ops["weather_stress_mode"] else "常态"
    add("h1","榕仓智选 · 开仓评审经营分析报告")
    add("p",f"{data['data_mode']} / {mc['basis']} / {weather} / 骑行 SLA {req.max_riding_min:g} 分钟 / 财务按 30 天")
    add("strong",f"{selected['name']} · {mc['risk_grade']} · 盈利概率 {mc['profit_probability_pct']:.1f}% · "
        f"P10 月净利 {fmt(mc['p10_monthly_profit'])} 元")
    add("p","建议先做小范围试运营，核实损耗和订单转化后再签约。" if mc["p10_monthly_profit"]<=0 else
        "可进入租约与运力核价阶段，签约前用实际履约账单回测下行情景。")
    opposite = enrich(data,evaluate(data,req.model_copy(update={"weather_stress_mode":not ops["weather_stress_mode"]})))
    normal, storm = (opposite,selected) if ops["weather_stress_mode"] else (selected,opposite)
    def stress_values(row):
        risk, shifts = row["monte_carlo_summary"], row["hourly_summary"]
        return [f"{risk['profit_probability_pct']:.1f}%",fmt(risk["p10_monthly_profit"])+" 元",
                f"{shifts['peak_riders_needed']} 人",f"{shifts['max_crowdsourced_gap']} 人"]
    cards = list(zip(["盈利概率","P10 月净利","峰值在岗","峰值众包缺口"],stress_values(normal),stress_values(storm)))
    if html:
        blocks.append('<div class="stress">'+"".join(
            f"<section><small>{name}</small><b>常态 {base}</b><span>台风 {high}</span></section>"
            for name,base,high in cards)+"</div>")
    else:
        table(["主评仓压力对照","常态","台风暴雨"],cards)
    add("p","压测假设日单增加 25%，履约单价增加 35%，损耗率上升 1 个百分点。"
        "优先核实众包骑手可用量，再确定恶劣天气接单上限。")
    add("small",data["provenance"])
    for warning in data.get("warnings",[]):
        add("p",warning)

    add("h2","01　逐仓经营表现")
    table(["候选仓 / 来源","覆盖 / 盲区","老仓重叠","日单","月 GMV 元","CM1 元/单","月账面利润","月增量利润","回本月数"],
          [(r["name"]+" / "+r["source"],f"{m['covered_count']} / {len(m['blind_spots'])}",
            f"{m['same_brand_overlap_rate']:.1%}",f"{u['daily_orders']:g}",fmt(u["monthly_gmv"]),fmt(u["cm1"]),
            fmt(u["monthly_book_profit"]),fmt(u["monthly_incremental_profit"]),fmt(u["payback_months"]))
           for r in rows for u,m in [(r["ue"],r["metrics"])]])
    add("p",f"主评仓有效保本日单 {fmt(selected['ue']['breakeven_daily_orders'])}，"
        f"加权骑行 {ops['avg_riding_min']:.1f} 分钟。核验冷链装卸窗口及 4.2 米货车限行，普通驾车仅作补货代理。")
    for route in selected["metrics"]["blind_spots"]:
        add("p",f"超时 · {route['name']} · {route['barrier_tag']} · 骑行 {route['riding_duration_min']:.1f} 分钟")

    add("h2","02　蒙特卡洛 1,000 次盈利风险评估")
    table(["候选仓","评级","盈利概率","P10 元/月","P50 元/月","P90 元/月","18 月内回本","24 月内回本"],
          [(r["name"],s["risk_grade"],f"{s['profit_probability_pct']:.1f}%",
            *(fmt(s[f"p{p}_monthly_profit"]) for p in (10,50,90)),
            *(f"{s[f'payback_{t}m_probability_pct']:.1f}%" for t in (18,24)))
           for r in rows for s in [r["monte_carlo_summary"]]])
    add("small",f"种子 {mc['seed']}。独立抽取单量、客单、损耗和履约成本，净增量另扰动分流率。"
        "P10 以下仍有约 10% 的模拟结果。回本概率按全部样本计算，模拟分位不构成收益承诺。")

    add("h2","03　24 小时峰值骑手排班与运力缺口")
    table(["候选仓","峰时","峰值订单","骑行分钟","UPH","常驻","峰值骑手","众包缺口"],
          [(r["name"],f"{s['peak_hour']:02d}:00",fmt(s["peak_orders"]),fmt(s["avg_riding_min"]),
            fmt(s["rider_uph"]),s["base_fulltime_riders"],s["peak_riders_needed"],s["max_crowdsourced_gap"])
           for r in rows for s in [r["hourly_summary"]]])
    add("p",ops["recommendation"])
    add("small",f"按覆盖订单混合住宅、办公和高校假设曲线，含老仓转单。每趟另计 {ops['handling_min']} 分钟，"
        f"合单 {ops['orders_per_trip']} 单/趟。常驻基线为日均每小时订单的 1.15 倍除以 UPH 后向上取整。")

    add("h2","04　核心候选仓正面 PK 利润归因")
    add("p",pk["headline_verdict"])
    add("small","A 为主评仓，B 为其余仓中当月净利最高者。正值表示 A 相对 B 增利，前七项按账面计算。")
    table(["月净利桥 / B → A","影响额（元）"],
          [("B 起点 · "+peer["name"],fmt(peer["ue"]["monthly_net_profit"])),
           *((p["label"],f"{p['value']:+,.2f}") for p in pk["profit_bridge"]),
           ("A 终点 · "+selected["name"],fmt(selected["ue"]["monthly_net_profit"]))])

    add("h2","05　OR-Tools CP-SAT 多仓最优组合")
    add("p",f"月租预算 {fmt(req.max_monthly_rent_budget)} 元，{'指定' if req.exact_k else '至多'} {req.k_stores} 仓，求解状态 {solution['status']}。")
    if best:
        names = "、".join(s["name"] for s in data["sites"] if s["id"] in best["site_ids"])
        add("p",f"{names or '暂不开仓'}，月租 {fmt(best['monthly_rent'])} 元，去重需求 {best['unique_daily_orders']} 单/日，"
            f"重复节点 {len(best['overlap_ids'])} 个。组合目标使用基础去重需求、增量利润和重叠惩罚，"
            "单仓利润相加未扣除新仓间重复订单。")
    else:
        add("p",solution["message"])

    add("h2","06　高德开放平台能力调用清单")
    logs = audit()
    add("p",f"本地累计审计含协议协商共 {len(logs)} 次请求。下表按工具列示历史调用，导出报告未发起高德请求。")
    records = []
    for name, spec in CAPABILITY_REGISTRY.items():
        calls = [e for e in logs if e["tool_name"]==name or
                 (name=="maps_bicycling" and e["tool_name"]=="maps_direction_bicycling")]
        records.append((name,spec["purpose"],spec["metric"],str(sum(e["success"] for e in calls))+" / "+str(len(calls))))
    table(["MCP / Web 服务映射","用途","指标","成功 / 请求"],records)
    add("small","审计明细见 /api/amap/audit。自定义点的路线来源按各条 source 核验，桥位与河道为简化参考线。")
    if not html:
        return "\n\n".join(blocks)+"\n"
    return ('<!doctype html><html lang="zh-CN"><head><meta charset="utf-8"><title>开仓评审经营分析报告</title>'
            f'<style>{STYLE}</style></head><body><main>'+"\n".join(blocks)+'</main></body></html>')
