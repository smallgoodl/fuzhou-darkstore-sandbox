"""工具先算，模型只负责表达。离线回答与模型输入共享同一份结果。"""
import json
import re

import httpx

from . import data_store as ds
from .amap_client import AmapClient, AmapError, CAPABILITY_REGISTRY
from .analytics import evaluate
from .compare import compare
from .optimizer import optimize


def fmt(v):
    return f"{v:,.2f}" if v is not None else "无法达到"


def summary(row):
    u, m = row["ue"], row["metrics"]
    return (f"**{row['name']}** 覆盖 {m['covered_count']} 个节点，日单 {u['daily_orders']:.1f}，"
            f"CM1 {u['cm1']:.2f} 元，月租 {u['monthly_rent']:,.2f} 元，"
            f"月账面利润 {u['monthly_book_profit']:,.2f} 元，扣蚕食后 {u['monthly_incremental_profit']:,.2f} 元，"
            f"当前口径回本（月）{fmt(u['payback_months'])}。")


def ask(data, req, key="", prefer=True, llm=None):
    q = req.question
    def has(*words):
        return any(w.lower() in q.lower() for w in words)

    trace = ["spatial_metrics_lookup","ue_simulation"]
    warnings = []
    aliases = ["金山","宝龙","东二环","高新"]
    names = {a:s["id"] for a,s in zip(aliases,data["sites"])}
    names.update({s["name"]:s["id"] for s in data["sites"]})
    named = list(dict.fromkeys(names[k] for k in sorted(names,key=q.find) if k in q))
    sid = named[0] if named else req.site_id
    if has("台风","暴雨") and req.weather_stress_mode is None and "weather_stress_mode" not in req.overrides.model_fields_set:
        req = req.model_copy(update={"weather_stress_mode":True})
    # 结构化滑块比自然语言中的单个情景值优先。
    inferred = {}
    for field, pattern in [
        ("rent_per_sqm_month", r"(?:租金|月租单价|每平米)\s*(?:是|为|到|调到|涨到|降到)?\s*(\d{1,4}(?:\.\d+)?)(?![\d%％])"),
        ("daily_orders", r"(?:日单量?|每天|日均)\s*(\d{1,6})(?!\d)"),
        ("avg_ticket_yuan", r"客单价\s*(\d{1,3}(?:\.\d+)?)(?!\d)"),
    ]:
        match = re.search(pattern,q)
        if match and field not in req.overrides.model_fields_set and float(match[1])>0:
            inferred[field] = float(match[1])
    if inferred:
        req = req.model_copy(update={"overrides":req.overrides.model_copy(update=inferred)})
        trace.append("scenario_parameters")
    pk = compare(data,req,sid,named[1] if len(named)>1 else None)
    row = pk["site_a"]
    mc, ops = row["monte_carlo_summary"], row["hourly_summary"]
    eve = ops["evening_peak"]
    trace.extend(["monte_carlo","hourly_ops","profit_bridge"])
    u, m = row["ue"], row["metrics"]
    context = dict(mode=data["data_mode"], provenance=data["provenance"], site=row, sla=req.max_riding_min,
                   pk={k:pk[k] for k in ("headline_verdict","profit_bridge","profit_delta","winner_site_id")})
    basis = "净增量" if u["inputs"]["net_incremental"] else "账面"
    lines = [f"### 开仓判断 · {data['data_mode']} · {basis}口径",summary(row)]
    lines.append(f"蒙特卡洛 1,000 次模拟盈利概率 {mc['profit_probability_pct']:.1f}%，{mc['risk_grade']}，"
                 f"P10 月净利 {fmt(mc['p10_monthly_profit'])} 元（保守分位，非保底承诺）。"
                 f"晚高峰 {eve['label']} 需 {eve['riders_needed']} 名骑手，众包缺口 {eve['crowdsourced_gap']} 人。")
    if has("蒙特卡洛","概率","风险","亏","保底","VaR"):
        lines.append(f"中位月净利 {fmt(mc['p50_monthly_profit'])} 元，18 个月和 24 个月内回本概率分别为"
                     f" {mc['payback_18m_probability_pct']:.1f}% 和 {mc['payback_24m_probability_pct']:.1f}%。"
                     + ("P10 为负，建议先试运营，核实损耗和保本单量。" if mc["p10_monthly_profit"]<0 else
                        "建议用试运营单量和实际骑手账单复算下行情景。"))
    if has("排班","骑手","高峰","24小时","24h","人效","UPH"):
        lines.append(f"加权骑行 {ops['avg_riding_min']:.1f} 分钟，单趟 {ops['trip_min']:.1f} 分钟，"
                     f"UPH {ops['rider_uph']:.2f} 单/人时。"+ops["recommendation"])
    lines.append("**双仓 PK** "+pk["headline_verdict"])
    if has("PK","拆解","差额","归因"):
        lines.extend(f"- {part['label']} {part['value']:+,.2f} 元" for part in pk["profit_bridge"])
    highlights = [dict(label=k,value=round(v,2),unit=unit) for k,v,unit in (
        ("盈利概率",mc["profit_probability_pct"],"%"),("P10 月净利",mc["p10_monthly_profit"],"元"),
        ("晚高峰骑手",eve["riders_needed"],"人"),("晚高峰众包缺口",eve["crowdsourced_gap"],"人"),
        ("月净利差 A−B",pk["profit_delta"],"元"))]
    if inferred:
        lines.append(f"测算输入为租金 {u['inputs']['rent_per_sqm_month']:.2f} 元/㎡/月，"
                     f"基础日单 {u['inputs']['daily_orders']:.1f}，客单价 {u['inputs']['avg_ticket_yuan']:.2f} 元。")
    if has("双仓","组合","多仓","两个仓","两仓","优化","预算"):
        trace.append("ortools_portfolio_opt")
        solution = optimize(data, req)
        best = solution["best"]
        context["portfolio"] = best
        if best:
            names = "、".join(ds.get_site(data,s)["name"] for s in best["site_ids"]) or "暂不开仓"
            lines.append(f"**{solution['status']} · {names}**  在 {req.max_riding_min:g} 分钟内去重可达"
                         f" {best['unique_daily_orders']} 单/日，重复节点 {len(best['overlap_ids'])} 个，"
                         f"合计月租 {best['monthly_rent']:,.2f} 元。重复片区优先分配给骑行更快的仓，避免重复计单。")
        else:
            lines.append(solution["message"])
    if has("对比","比较","推荐","哪个","哪家","排序","最优") or len(named)>1:
        trace.append("site_comparison")
        rows = [evaluate(data,req,s["id"]) for s in data["sites"] if len(named)<2 or s["id"] in named]
        rows.sort(key=lambda r:-r["ue"]["monthly_net_profit"])
        context["comparison"] = [summary(r) for r in rows]
        lines.extend("- "+summary(r) for r in rows if r["site_id"]!=sid)
        lines.append("月利润最高的是"+rows[0]["name"]+"。签约前复核竞品促销下的有效单量。")
    if has("隔断","绕行","高架","跨江","盲区","伪覆盖","超时","乌龙江"):
        trace.append("barrier_diagnosis")
        blind = m["blind_spots"]
        if not blind and not named:
            examples = [evaluate(data,req,s["id"]) for s in data["sites"]]
            worst = max(examples,key=lambda r:len(r["metrics"]["blind_spots"]))
            blind = worst["metrics"]["blind_spots"]
            if blind:
                context["barrier_example"] = worst
                lines.append(f"当前仓未发现半径内超时，以下查看盲区最多的{worst['name']}。")
        lines.append(f"3 km 内有 {len(blind)} 个节点超过 {req.max_riding_min:g} 分钟。请从承诺配送圈剔除超时节点。")
        for r in sorted(blind,key=lambda v:-v["riding_duration_min"])[:5]:
            lines.append(f"- {r['name']} · {r['barrier_tag']}，直线 {r['straight_distance_m']} m，"
                         f"骑行 {r['riding_distance_m']} m，绕行 {r['detour_ratio']:.2f} 倍，耗时 {r['riding_duration_min']:.1f} 分。")
    if has("天气","暴雨","台风","压测","压力") or u["inputs"]["weather_stress_mode"]:
        trace.append("weather_stress_simulation")
        normal,stress = [evaluate(data,req.model_copy(update={"weather_stress_mode":flag}),sid)["ue"]
                         for flag in (False,True)]
        weather = data["weather"]
        source = data["data_mode"]
        if key:
            trace.append("amap_mcp_weather_if_key" if prefer else "amap_rest_weather")
            try:
                with AmapClient(key,prefer) as client:
                    weather = client.weather()
                    source = "高德实况"
            except AmapError as e:
                warnings.append(str(e)+"，使用快照天气")
        context.update(weather=weather,weather_source=source,stress_profit=stress["monthly_net_profit"],
                       normal_profit=normal["monthly_net_profit"])
        lines.append(f"{source} 天气 {weather['weather']}，{weather['temperature']}℃。台风情景单量增加25%，"
                     f"单均履约从 {normal['delivery_cost_per_order']:.2f} 升至 {stress['delivery_cost_per_order']:.2f} 元，"
                     f"月利润从 {normal['monthly_net_profit']:,.2f} 变为 {stress['monthly_net_profit']:,.2f} 元。"
                     "建议预排弹性班次，按实际通行情况缩圈。")
    if has("高德","架构","MCP","API","能力"):
        trace.append("capability_registry")
        context["tools"] = CAPABILITY_REGISTRY
        lines.append("高德 Streamable HTTP 握手并发现工具，缺少折线时由 Web 服务补全。实际凭证见 /api/amap/audit。")
        lines.extend(f"- {k} 用于{v['purpose']}，输出{v['metric']}。" for k,v in CAPABILITY_REGISTRY.items())
    be = u["incremental_breakeven_daily_orders" if basis=="净增量" else "breakeven_daily_orders"]
    rent_limit = (u["monthly_rent"]+u["monthly_net_profit"])/u["inputs"]["area_sqm"]
    lines.append(f"老仓覆盖重叠 {m['same_brand_overlap_rate']:.2%}，有效分流 {u['cannibalization_deduction_pct']:.2f}%。"
                 f"保本日单 {fmt(be)}。"+(f"当前单量下保本租金上限 {rent_limit:.2f} 元/㎡/月。" if rent_limit>=0
                                        else "即使免租仍亏损，暂缓签约。"))
    if u["warning"]:
        lines.append(u["warning"])
    answer = "\n\n".join(lines)
    engine = "deterministic"
    llm = llm or {}
    secret = llm.get("llm_api_key", ds.env("LLM_API_KEY"))
    if secret:
        trace.append("grounded_llm")
        try:
            url = llm.get("llm_base_url",ds.env("LLM_BASE_URL","https://api.openai.com/v1")).rstrip("/")+"/chat/completions"
            response = httpx.post(url, headers={"Authorization":"Bearer "+secret}, timeout=15,
                json=dict(model=llm.get("llm_model",ds.env("LLM_MODEL","gpt-4o-mini")), temperature=.1, messages=[
                    dict(role="system",content="你是零售经营分析总监。根据所附工具结果用中文Markdown给判断、数字和建议。区分演示、实测与假设。禁止编造数据或声称未发生的调用。"),
                    dict(role="user",content=json.dumps(dict(question=q,metrics=context),ensure_ascii=False))]))
            response.raise_for_status()
            reply = response.json()["choices"][0]["message"]["content"].strip()
            if reply:
                answer, engine = reply.replace(secret,"***"), "llm"
        except (httpx.HTTPError,ValueError,IndexError,KeyError,TypeError,AttributeError):
            warnings.append("语言模型暂不可用，已使用本地计算结果")
    return dict(answer=answer,engine=engine,tool_trace=trace,warnings=warnings,data_mode=data["data_mode"],
                highlights=highlights)
