import json
import io
import os
import shutil
import tempfile
import unittest
from itertools import combinations
from pathlib import Path
from unittest.mock import patch

import httpx
from fastapi.testclient import TestClient

from backend import data_store as ds
from backend.amap_client import AmapClient, AmapError, audit
from backend.analytics import overlap_rate
with patch.object(ds, "env", side_effect=lambda key, default="": default):
    from backend.app import app
from backend.schemas import Inputs
from backend.sync import sync, stratified_sample
from backend.ue_model import simulate
from scripts.sync_amap_data import main


def assert_finite(obj):
    json.dumps(obj, allow_nan=False)


class Sandbox(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(dir=ds.ROOT)
        self.addCleanup(tmp.cleanup)
        shutil.copy(ds.DATA/ds.DEMO,tmp.name)
        for p in [patch.object(ds,"DATA",Path(tmp.name)),patch.object(app.state,"key",""),
                  patch.object(app.state,"prefer",True),patch.dict(os.environ,LLM_API_KEY="",AMAP_WEB_KEY=""),
                  patch.object(ds, "env", side_effect=lambda key, default="": os.environ.get(key, default))]:
            p.start()
            self.addCleanup(p.stop)
        self.client = TestClient(app)
        self.addCleanup(self.client.close)

    def call(self, path, payload=None):
        res = self.client.get(path) if payload is None else self.client.post(path,json=payload)
        self.assertEqual(res.status_code,200,res.text[:300])
        if "application/json" in res.headers["content-type"]:
            obj = res.json()
            assert_finite(obj)
            return obj
        return res.text

    def test_all_read_routes(self):
        self.assertTrue(self.call("/"))
        self.assertEqual(self.call("/api/health")["status"],"ok")
        data = self.call("/api/overview")
        self.assertEqual(data["data_mode"],"demo_snapshot")
        self.assertEqual(len(data["sites"]),4)
        self.assertGreaterEqual(len(data["communities"]),42)
        self.assertEqual(len(data["existing_brand_stores"]),3)
        self.assertEqual(self.call("/api/amap/audit")["logs"],[])
        self.assertIn("maps_weather",self.call("/api/amap/audit?format=markdown"))

    def test_static_and_cors(self):
        with patch("backend.app.frontend",ds.DATA):
            (ds.DATA/"index.html").write_bytes(b"<h1>demo</h1>")
            self.assertIn("demo",self.call("/"))
        r = self.client.options("/api/score",headers={"Origin":"http://localhost:5173",
                                "Access-Control-Request-Method":"POST"})
        self.assertEqual(r.status_code,200)

    def test_geography(self):
        d = ds.snapshot()
        blind = 0
        pairs = set()
        for r in d["routes"]:
            s = ds.get_site(d,r["site_id"])
            c = next(c for c in d["communities"] if c["id"]==r["community_id"])
            pair = (s["id"],c["id"])
            self.assertNotIn(pair,pairs)
            pairs.add(pair)
            self.assertEqual(ds.distance(s,c),r["straight_distance_m"])
            self.assertEqual(r["detour_ratio"],r["riding_distance_m"]/max(1,ds.distance(s,c)))
            line = r["route_polyline"]
            self.assertEqual(line[0],ds.xy(s))
            self.assertEqual(line[-1],ds.xy(c))
            self.assertGreater(len(line),3)
            if r["barrier_tag"].startswith("跨"):
                b = next(b for b in d["bridges"] if b["name"] in r["barrier_tag"])
                self.assertIn(ds.xy(b),line)
            blind += ds.distance(s,c)<=3000 and r["riding_duration_min"]>25
        self.assertTrue(5<=blind<=8)
        self.assertTrue(all(c["source_url"].startswith("https://") for c in d["communities"]))
        for s in d["sites"]:
            self.assertTrue(12<=sum(a==s["id"] for a,b in pairs)<=16)
        for r in d["routes"]:
            if r["site_id"]=="site_gaoxin" and r["barrier_tag"].startswith("跨") and r["straight_distance_m"]<=3000:
                self.assertTrue(1.65<=r["detour_ratio"]<=1.95)
        self.assertGreater(len(pairs),len(d["communities"]))
        self.assertEqual(overlap_rate(d["sites"][0],d["sites"][:2]),1)

    def test_score_and_simulation(self):
        rows = self.call("/api/score",{})["ranking"]
        self.assertEqual(rows[0]["site_id"],"site_dongerhuan")
        j = next(r for r in rows if r["site_id"]=="site_jinshan")
        self.assertTrue(.26<=j["metrics"]["same_brand_overlap_rate"]<=.32)
        for row in rows:
            self.assertGreater(row["metrics"]["covered_count"],0)
            self.assertGreater(row["ue"]["cm1"],0)
        result = self.call("/api/ue/simulate",dict(site_id="site_gaoxin",overrides=dict(daily_orders=2000)))
        self.assertTrue(result["metrics"]["blind_spots"])
        self.assertEqual(result["ue"]["daily_orders"],2000)
        self.assertEqual(result["ue"]["inputs"]["area_sqm"],380)
        self.assertEqual(len(self.call("/api/score",{"weights":{"access":1}})["ranking"]),4)

    def test_cp_sat_against_exhaustive(self):
        rows = self.call("/api/score",{})["ranking"]
        nodes = {c["id"]:c["daily_orders"] for c in ds.snapshot()["communities"]}
        values = []
        for a,b in combinations(rows,2):
            x,y = (set(r["metrics"]["covered_ids"]) for r in (a,b))
            values.append(sum(nodes[c] for c in x|y)-.7*sum(nodes[c] for c in x&y)
                          +sum(round(.5*r["ue"]["monthly_incremental_profit"]) for r in (a,b))/100)
        result = self.call("/api/optimize",{})
        self.assertEqual(result["status"],"OPTIMAL")
        self.assertEqual(len(result["combinations"]),6)
        self.assertAlmostEqual(max(values),result["best"]["objective"])
        self.assertTrue(any(r["overlap_ids"] for r in result["combinations"]))
        for row in result["combinations"]:
            self.assertEqual(row["unique_daily_orders"],sum(nodes[c] for c in row["covered_ids"]))
        params = dict(max_monthly_rent_budget=16000)
        self.assertEqual(self.call("/api/optimize",params)["status"],"INFEASIBLE")
        flex = self.call("/api/optimize",dict(params,exact_k=False))
        self.assertEqual(flex["best"]["site_ids"],["site_gaoxin"])
        self.assertEqual(self.call("/api/optimize",dict(k_stores=5))["status"],"INFEASIBLE")

    def test_custom_and_report(self):
        payload = dict(name="<script>测试仓</script>",lng=119.275,lat=26.042)
        site = self.call("/api/sites/custom",payload)["site"]
        self.assertEqual(len(ds.snapshot()["sites"]),5)
        self.assertTrue(self.call("/api/ue/simulate",dict(site_id=site["id"]))["metrics"]["covered_ids"])
        self.assertIn("开仓评审",self.call("/api/report/export",{"format":"markdown"}))
        html = self.call("/api/report/export",dict(format="html"))
        self.assertIn("@media print",html)
        self.assertNotIn("<script>",html)
        self.assertEqual(len(ds.read(ds.DEMO)["sites"]),4)

    def test_assistant(self):
        for question,token in [("双仓组合推荐","OPTIMAL"),("高新区跨江盲区","倍"),
                               ("对比金山和宝龙","老仓"),("台风压测","25%"),
                               ("租金与回本","保本"),("高德架构","maps_bicycling")]:
            r = self.call("/api/assistant/ask",dict(question=question))
            self.assertEqual(r["engine"],"deterministic")
            self.assertIn(token,r["answer"])
            self.assertIn("ue_simulation",r["tool_trace"])
        scenario = self.call("/api/assistant/ask",dict(question="金山租金涨到72元，每天1600单，多久回本"))
        self.assertIn("72.00",scenario["answer"])
        self.assertIn("1600.0",scenario["answer"])
        with patch.object(app.state,"llm",{"llm_api_key":"private"}),patch("backend.assistant.httpx.post") as post:
            post.return_value.json.return_value={"choices":[{"message":{"content":"模型回复"}}]}
            self.assertEqual(self.call("/api/assistant/ask",dict(question="回本"))["engine"],"llm")
            self.assertIn("monthly_net_profit",str(post.call_args.kwargs["json"]))
            post.side_effect=httpx.ReadTimeout("private")
            r = self.call("/api/assistant/ask",dict(question="回本"))
            self.assertTrue(r["warnings"])
            self.assertNotIn("private",str(r))

    def test_errors(self):
        for path,payload in [("ue/simulate",dict(site_id="missing")),("score",dict(weights={})),
                             ("optimize",dict(k_stores=-1)),("sites/custom",dict(name="a",lng=0,lat=0)),
                             ("amap/config",dict(key="private"*100)),("report/export",dict(format="pdf"))]:
            res = self.client.post("/api/"+path,json=payload)
            self.assertEqual(res.status_code,422)
            self.assertNotIn("private",res.text)
        self.assertFalse(self.call("/api/amap/sync",{})["synced"])
        self.assertNotIn("private",str(self.call("/api/amap/config",dict(key="private"))))
        with patch("backend.app.sync",side_effect=AmapError("高德请求超时")):
            self.assertEqual(self.client.post("/api/amap/sync",json={}).status_code,502)
        self.assertFalse((ds.DATA/ds.LIVE).exists())
        self.assertFalse(audit())
        with patch("sys.stderr",io.StringIO()):
            self.assertEqual(main([]),1)

    def test_weighted_premium_and_sla(self):
        d = ds.snapshot()
        nodes = {c["id"]:c["daily_orders"] for c in d["communities"]}
        for s in d["sites"]:
            result = self.call("/api/ue/simulate",dict(site_id=s["id"]))
            u = result["ue"]
            routes = [r for r in d["routes"] if r["site_id"]==s["id"] and r["riding_duration_min"]<=25]
            premium = sum(nodes[r["community_id"]]*max(0,r["riding_distance_m"]-1500) for r in routes)
            self.assertAlmostEqual(u["distance_premium"],.85*premium/1000/u["daily_orders"])
            for field in ("monthly_net_profit","annual_roi_pct","breakeven_daily_orders"):
                self.assertIsNotNone(u[field])
            if u["monthly_net_profit"] > 0:
                self.assertAlmostEqual(u["payback_months"],10000*s["capex_wan"]/u["monthly_net_profit"])
            else:
                self.assertIsNone(u["payback_months"])
        relaxed = self.call("/api/optimize",dict(max_riding_min=40))
        combo = next(r for r in relaxed["combinations"] if set(r["site_ids"])=={"site_gaoxin","site_jinshan"})
        self.assertGreaterEqual(len(combo["overlap_ids"]),3)

    def test_sse_mcp_and_redaction(self):
        def serve(request):
            body = json.loads(request.content)
            method = body["method"]
            self.assertEqual(body["jsonrpc"],"2.0")
            if method!="initialize":
                self.assertEqual(request.headers["Mcp-Session-Id"],"sample")
            if method=="notifications/initialized":
                return httpx.Response(202)
            result = {"initialize":{"protocolVersion":"2025-03-26"},
                      "tools/list":{"tools":[{"name":"maps_geo"}]},
                      "tools/call":{"content":[{"type":"text","text":'{"geocodes":[1]}'}]}}[method]
            msg = dict(jsonrpc="2.0",id=body["id"],result=result)
            if method=="initialize":
                return httpx.Response(200,json=msg,headers={"Mcp-Session-Id":"sample"})
            return httpx.Response(200,text=": ping\n\ndata: "+json.dumps(msg)+"\n\n",
                                  headers={"Content-Type":"text/event-stream"})
        with AmapClient("private",transport=httpx.MockTransport(serve)) as client:
            self.assertEqual(client.geo("私密地址"),[1])
        self.assertEqual(len(audit()),4)
        self.assertNotIn("private",str(audit()))
        self.assertNotIn("私密地址",str(audit()))
        self.assertTrue(all(row["success"] for row in audit()))

    def test_mcp_incomplete_geometry_and_budget(self):
        def serve(req):
            if req.method=="POST":
                body=json.loads(req.content)
                if "id" not in body:
                    return httpx.Response(202)
                result = {"initialize":{"protocolVersion":"2025-03-26"},
                          "tools/list":{"tools":[{"name":"maps_bicycling"}]},
                          "tools/call":{"structuredContent":{"distance":"810","duration":"300"}}}[body["method"]]
                return httpx.Response(200,json=dict(jsonrpc="2.0",id=body["id"],result=result))
            self.assertEqual(req.url.params["show_fields"],"cost,polyline")
            return httpx.Response(200,json=dict(route=dict(paths=[dict(distance=810,cost=dict(duration=300),
                                  steps=[dict(polyline="119,26;119.01,26")])])))
        with AmapClient("private",limit=5,transport=httpx.MockTransport(serve)) as client:
            self.assertEqual(client.bicycling("a","b")["duration_min"],5)
            with self.assertRaises(AmapError):
                client.weather()
        self.assertFalse(audit()[-2]["success"])
        self.assertEqual(audit()[-1]["channel"],"amap_rest")
        self.assertEqual(len(audit()),5)

    def test_fallback_v4_and_apis(self):
        def serve(req):
            if req.method=="POST" or req.url.path.startswith("/v5"):
                return httpx.Response(503)
            if "regeo" in req.url.path:
                return httpx.Response(200,json={"regeocode":{"district":"福州"}})
            if "place" in req.url.path:
                return httpx.Response(200,json={"pois":[]})
            return httpx.Response(200,json={"errcode":0,"data":{"paths":[dict(distance="800",duration="180",
                steps=[dict(polyline="119,26;119.01,26"),dict(polyline="119.01,26;119.02,26")])]}})
        with AmapClient("private",transport=httpx.MockTransport(serve)) as client:
            self.assertEqual(len(client.bicycling("a","b")["route_polyline"]),3)
            self.assertEqual(client.text_search("朴朴"),[])
            self.assertEqual(client.regeocode("a")["district"],"福州")
        self.assertEqual([r["success"] for r in audit()][:3],[False,False,True])
        self.assertNotIn("private",str(audit()))

    def test_strata_boundaries_and_repeatability(self):
        def point(d, kind):
            return dict(id=f"{d}-{kind}", lat=d/111195, lng=0, typecode=kind)
        site = dict(lat=0, lng=0)
        points = [point(d, k) for d in (1000, 1001, 2000, 2001, 3000, 3001)
                  for k in ("120302", "120201")]
        sample = stratified_sample(site, points*2, 3000, 14)
        self.assertEqual(len(sample), 10)
        self.assertEqual(sample, stratified_sample(site, reversed(points), 3000, 14))
        self.assertEqual(len(stratified_sample(site, points, 2000, 14)), 6)
        points = [point(i*1000+j, k) for i in range(3) for j in range(1, 12)
                  for k in ("120302", "120201")]
        sample = stratified_sample(site, points, 3000, 14)
        self.assertEqual([sum(i*1000 < ds.distance(site,p) <= (i+1)*1000 for p in sample)
                          for i in range(3)], [4,5,5])
        self.assertEqual([p["typecode"] for p in sample], ["120302","120302","120201"]*4+["120302"]*2)

    def test_sparse_strata_borrow_from_neighbor(self):
        site = dict(lat=0, lng=0)
        points = [dict(id=str(d), lat=d/111195, lng=0, typecode="120302")
                  for d in list(range(1,12))+list(range(1001,1012))]
        sample = stratified_sample(site, points*2, 3000, 14)
        self.assertEqual(len({p["id"] for p in sample}), 14)
        self.assertEqual(sum(ds.distance(site,p)<=1000 for p in sample), 4)

    def test_sync_in_temp_directory(self):
        def serve(req):
            p = req.url.params
            if "weather" in req.url.path:
                obj = dict(lives=[dict(weather="晴",temperature="24",windpower="3")])
            elif "around" in req.url.path:
                x,y = map(float,p["location"].split(","))
                obj = dict(pois=[dict(id=str(x)+p["types"]+str(i),typecode=p["types"],name="测试节点",
                                      location=f"{x+.001*i},{y}") for i in range(1,16)])
            else:
                obj = dict(route=dict(paths=[dict(distance=1300,cost=dict(duration=420),tolls="0",
                            steps=[dict(polyline=p["origin"]+";"+p["destination"])])]))
            return httpx.Response(200,json=dict(obj,status="1"))
        def isolated(*args):
            return sync(*args,transport=httpx.MockTransport(serve))
        with patch("backend.app.sync",side_effect=isolated):
            result = self.call("/api/amap/sync",dict(key="private",prefer_mcp=False))
        self.assertTrue(result["synced"])
        self.assertTrue(73 < result["calls"] <= 120)
        live = ds.snapshot()
        self.assertIn("三圈层抽样", live["provenance"])
        self.assertEqual({(c["typecode"], c["daily_orders"]) for c in live["communities"]},
                         {("120302",92), ("120201",68)})
        for site in live["sites"]:
            distances = [r["straight_distance_m"] for r in live["routes"] if r["site_id"]==site["id"]]
            self.assertEqual(sum(2000 < d <= 3000 for d in distances), 5)
        self.assertEqual(len(ds.snapshot()["routes"]),56)
        self.assertEqual(ds.snapshot("demo_snapshot")["data_mode"],"demo_snapshot")
        with patch("scripts.sync_amap_data.sync",side_effect=isolated),patch("sys.stdout",io.StringIO()):
            self.assertEqual(main(["--key","private","--no-prefer-mcp","--max-communities","2"]),0)
        self.assertEqual(len(ds.snapshot()["routes"]),8)
        previous = (ds.DATA/ds.LIVE).read_bytes()
        with self.assertRaises(AmapError):
            sync("private",False,transport=httpx.MockTransport(lambda req:httpx.Response(403)))
        self.assertEqual(previous,(ds.DATA/ds.LIVE).read_bytes())
        self.assertNotIn("private",str(audit()))


    def test_monte_carlo_reproducibility_and_statistics(self):
        api = "/api/ue/monte_carlo"
        args = dict(overrides={"daily_orders":600})
        r = self.call(api,args)
        self.assertEqual(r,self.call(api,dict(args,seed=20261227)))
        self.assertNotEqual(r["mean_monthly_profit"],self.call(api,dict(args,seed=99))["mean_monthly_profit"])
        self.assertEqual(r["iterations"],1000)
        self.assertEqual(r["basis"],"净增量")
        quantiles = [r[f"p{p}_monthly_profit"] for p in (10,25,50,75,90)]
        self.assertEqual(sorted(quantiles),quantiles)
        self.assertLess(quantiles[0],0)
        self.assertGreater(quantiles[-1],0)
        self.assertGreaterEqual(r["profit_probability_pct"],r["payback_24m_probability_pct"])
        self.assertGreaterEqual(r["payback_24m_probability_pct"],r["payback_18m_probability_pct"])
        bins = r["histogram"]
        self.assertEqual(len(bins),16)
        self.assertEqual(sum(b["count"] for b in bins),1000)
        self.assertAlmostEqual(sum(b["count"] for b in bins if b["is_profit"])/10,r["profit_probability_pct"])
        for i,b in enumerate(bins):
            self.assertAlmostEqual(b["bin_end"]-b["bin_start"],bins[0]["bin_end"]-bins[0]["bin_start"])
            if i:
                self.assertEqual(b["bin_start"],bins[i-1]["bin_end"])
        u = self.call("/api/ue/simulate",args)["ue"]
        self.assertLess(abs(r["mean_monthly_profit"]-u["monthly_net_profit"]),.15*r["std_monthly_profit"])

    def test_monte_carlo_book_zero_and_validation(self):
        api = "/api/ue/monte_carlo"
        args = dict(net_incremental=False,overrides=dict(cannibalization_deduction_pct=80))
        self.assertEqual(self.call(api,args),self.call(api,dict(net_incremental=False)))
        self.assertLess(self.call(api,dict(args,net_incremental=True))["mean_monthly_profit"],
                        self.call(api,args)["mean_monthly_profit"])
        r = self.call(api,dict(max_riding_min=.1,iterations=250))
        self.assertEqual(r["profit_probability_pct"],0)
        self.assertEqual(r["risk_grade"],"D级·高损预警")
        self.assertEqual(sum(b["count"] for b in r["histogram"]),250)
        for invalid in (dict(iterations=0),dict(seed=-1),dict(site_id="missing")):
            self.assertEqual(self.client.post(api,json=invalid).status_code,422)

    def test_demo_risk_ladder_and_unit_economics(self):
        rows = {r["site_id"]:r for r in self.call("/api/overview")["ranking"]}
        targets = {
            "site_dongerhuan": ("A级·稳健优选",1150,1250,50000,85000,90,100),
            "site_jinshan": ("B级·可控推进",1280,1380,18000,38000,75,89),
            "site_baolong": ("C级·高波谨慎",1000,1120,5000,18000,56,74),
            "site_gaoxin": ("D级·高损预警",760,860,-12000,3000,0,55),
        }
        for sid,(grade,n0,n1,p0,p1,q0,q1) in targets.items():
            with self.subTest(site=sid):
                u,mc = rows[sid]["ue"],rows[sid]["monte_carlo_summary"]
                self.assertEqual(u["inputs"]["fixed_staff_utilities_month"],72000)
                self.assertTrue(n0<=u["daily_orders"]<=n1)
                self.assertTrue(p0<=u["monthly_net_profit"]<=p1)
                self.assertTrue(q0<=mc["profit_probability_pct"]<=q1)
                self.assertEqual(mc["risk_grade"],grade)
                self.assertAlmostEqual(sum(p["value"] for p in u["waterfall"][:-1]),u["monthly_net_profit"])
        self.assertGreater(rows["site_dongerhuan"]["monte_carlo_summary"]["p10_monthly_profit"],0)
        self.assertTrue(6.5<=rows["site_dongerhuan"]["ue"]["payback_months"]<=11)
        self.assertTrue(14<=rows["site_jinshan"]["ue"]["payback_months"]<=28)
        for metric in ("daily_orders","monthly_book_profit"):
            self.assertEqual(max(rows,key=lambda sid:rows[sid]["ue"][metric]),"site_jinshan")
        for metric in ("effective_daily_orders","monthly_net_profit"):
            self.assertEqual(sorted(rows,key=lambda sid:-rows[sid]["ue"][metric])[:2],
                             ["site_dongerhuan","site_jinshan"])

    def test_demo_weather_and_cross_river_sensitivity(self):
        api = "/api/ue/simulate"
        storm = self.call(api,dict(site_id="site_baolong",weather_stress_mode=True))
        self.assertEqual(storm["ue"]["monthly_rent"],30720)
        self.assertLess(storm["ue"]["monthly_net_profit"],0)
        normal,relaxed = [self.call(api,dict(site_id="site_gaoxin",max_riding_min=t)) for t in (25,35)]
        blind = normal["metrics"]["blind_spots"]
        self.assertGreaterEqual(sum("跨乌龙江" in r["barrier_tag"] for r in blind),4)
        self.assertLess(normal["ue"]["monthly_net_profit"],0)
        self.assertIsNone(normal["ue"]["payback_months"])
        self.assertGreater(relaxed["ue"]["daily_orders"],normal["ue"]["daily_orders"])
        self.assertGreater(relaxed["ue"]["monthly_net_profit"],0)

    def test_overview_summary_and_compare_all(self):
        overview = self.call("/api/overview")
        r = self.call("/api/ue/monte_carlo",dict(compare_all=True))
        rows = {x["site_id"]:x for x in r["comparison"]}
        self.assertEqual(set(rows),{s["id"] for s in overview["sites"]})
        for site in overview["sites"]:
            summary = rows[site["id"]]
            self.assertNotIn("histogram",summary)
            for k,v in site["monte_carlo_summary"].items():
                self.assertEqual(v,summary[k])
            ops = self.call("/api/ops/hourly",dict(site_id=site["id"]))
            for k,v in site["hourly_summary"].items():
                self.assertEqual(v,ops[k])

    def test_hourly_sla_uph_and_weather(self):
        from math import ceil
        args = dict(site_id="site_gaoxin",max_riding_min=19)
        normal,storm = [self.call("/api/ops/hourly",dict(args,weather_stress_mode=flag)) for flag in (False,True)]
        d = ds.snapshot()
        weights = {c["id"]:c["daily_orders"] for c in d["communities"]}
        good = [r for r in d["routes"] if r["site_id"]==args["site_id"] and r["riding_duration_min"]<=19]
        mean = sum(weights[r["community_id"]]*r["riding_duration_min"] for r in good)/normal["daily_orders"]
        self.assertAlmostEqual(normal["rider_uph"],60*1.65/(mean+8))
        self.assertAlmostEqual(storm["rider_uph"],60*1.35/(mean+11))
        self.assertEqual(storm["daily_orders"],1.25*normal["daily_orders"])
        self.assertGreater(storm["peak_riders_needed"],normal["peak_riders_needed"])
        self.assertGreater(storm["max_crowdsourced_gap"],normal["max_crowdsourced_gap"])
        for r in (normal,storm):
            hours = r["hourly"]
            self.assertEqual([x["hour"] for x in hours],list(range(24)))
            self.assertEqual(sum(x["order_share"] for x in hours),1)
            self.assertEqual(sum(x["order_share_pct"] for x in hours),100)
            self.assertAlmostEqual(sum(x["orders"] for x in hours),r["daily_orders"])
            self.assertAlmostEqual(sum(r["archetype_mix"].values()),1)
            self.assertEqual(r["base_fulltime_riders"],ceil(1.15*r["daily_orders"]/24/r["rider_uph"]))
            for h in hours:
                self.assertEqual(h["riders_needed"],ceil(h["orders"]/r["rider_uph"]))
                self.assertEqual(h["crowdsourced_gap"],max(0,h["riders_needed"]-r["base_fulltime_riders"]))

    def test_archetypes_and_zero_demand(self):
        from backend.hourly_ops import schedule
        for kind,peak in (("住宅",18),("办公",12),("高校",20)):
            d = ds.snapshot()
            for c in d["communities"]:
                c.update(name=kind)
            row = self.call("/api/ue/simulate",{})
            self.assertEqual(schedule(d,row)["peak_hour"],peak)
        zero = self.call("/api/ops/hourly",dict(max_riding_min=1))
        self.assertEqual(sum(r["riders_needed"] for r in zero["hourly"]),0)
        self.assertIn("无有效需求",zero["recommendation"])

    def test_bridge_conservation_and_direction(self):
        for net,stress in ((True,True),(False,False),(True,False)):
            args = dict(site_a_id="site_gaoxin",site_b_id="site_jinshan",net_incremental=net,
                        max_riding_min=33,weather_stress_mode=stress,overrides={"base_delivery_fee":4.67})
            pk = self.call("/api/compare",args)
            a,b = pk["site_a"],pk["site_b"]
            parts = pk["profit_bridge"]
            self.assertEqual(len(parts),8)
            delta = a["ue"]["monthly_net_profit"]-b["ue"]["monthly_net_profit"]
            self.assertLess(abs(delta-sum(p["value"] for p in parts)),.01)
            self.assertEqual(pk["winner_site_id"],(a if delta>0 else b)["site_id"])
            self.assertEqual(len(a["components"]),4)
            self.assertIn("risk_grade",a["monte_carlo_summary"])
            self.assertIn("peak_riders_needed",b["hourly_summary"])
            if not net:
                self.assertEqual(parts[-1]["value"],0)
            for p in sorted(parts,key=lambda p:-abs(p["value"]))[:2]:
                self.assertIn(p["label"],pk["headline_verdict"])
            inverse = self.call("/api/compare",dict(args,site_b_id=a["site_id"],site_a_id=b["site_id"]))
            self.assertEqual([p["value"] for p in parts],[-p["value"] for p in inverse["profit_bridge"]])
        self.assertEqual(self.client.post("/api/compare",json=dict(args,site_b_id="site_gaoxin")).status_code,422)

    def test_crossing_geometry_both_rivers(self):
        d = ds.snapshot()
        for x,y,u,v,river,name in [(119.27,26.05,119.27,26.07,"闽江","金山大桥"),
                                   (119.22,26.024,119.24,26.024,"乌龙江","浦上大桥")]:
            a,b = dict(id="a",lng=x,lat=y),dict(id="b",lng=u,lat=v)
            r = ds.local_route(d,a,b)
            self.assertIn(name,r["barrier_tag"])
            self.assertIn(river,r["barrier_tag"])
            self.assertIn(ds.xy(next(i for i in d["bridges"] if i["name"]==name)),r["route_polyline"])
            self.assertGreater(r["detour_ratio"],1.6)
            self.assertEqual(ds.crossings(d,a,dict(a,lng=x+.0002)),[])

    def test_delete_custom_and_cors(self):
        item = self.call("/api/sites/custom",dict(name="桥南",lng=119.27,lat=26.052))
        sid = item["site"]["id"]
        self.assertTrue(any("跨闽江" in r["barrier_tag"] for r in item["routes"]))
        self.assertEqual(item["calls"],0)
        self.assertTrue(item["warnings"])
        url = "/api/sites/custom/"
        r = self.client.options(url+sid,headers={"Origin":"https://127.0.0.1:8123","Access-Control-Request-Method":"DELETE"})
        self.assertEqual(r.status_code,200)
        self.assertTrue(self.client.delete(url+sid).json()["deleted"])
        self.assertFalse(any(r["site_id"]==sid for r in ds.snapshot()["routes"]))
        for key in (sid,"site_jinshan"):
            self.assertEqual(self.client.delete(url+key).status_code,422)

    def test_runtime_secret_isolation_and_llm_context(self):
        with patch.object(app.state,"js_key",""),patch.object(app.state,"js_security_code",""),patch.object(app.state,"llm",{}):
            args = dict(key="web-private",js_key="front-only",js_security_code="code-only",prefer_mcp=False,
                        llm_api_key="model-private",llm_base_url="https://example.test/v1",llm_model="model-test")
            configured = self.call("/api/amap/config",args)
            health = self.call("/api/health")
            self.assertTrue(health["llm_configured"] and health["amap_configured"] and health["has_js_key"])
            for token in ("web-private","front-only","code-only","model-private"):
                self.assertNotIn(token,str((configured,health,audit())))
            self.assertEqual(self.call("/api/map/config"),dict(has_js_key=True,js_key="front-only",js_security_code="code-only"))
            with patch("backend.assistant.httpx.post") as post:
                post.return_value.json.return_value={"choices":[{"message":{"content":"测试"}}]}
                r = self.call("/api/assistant/ask",dict(question="风险"))
                self.assertEqual(r["engine"],"llm")
                self.assertEqual(post.call_args.args[0],"https://example.test/v1/chat/completions")
                payload = post.call_args.kwargs["json"]
                self.assertEqual(payload["model"],"model-test")
                for name in ("profit_probability_pct","evening_peak","profit_bridge"):
                    self.assertIn(name,str(payload))
                self.assertNotIn("model-private",str(payload))
            self.call("/api/amap/config",dict(llm_base_url="https://different.test/v1"))
            self.assertFalse(self.call("/api/health")["llm_configured"])

    def test_landmark_fallback_and_no_key_probe(self):
        result = self.call("/api/amap/test",{})
        self.assertFalse(result["success"])
        self.assertIn("AMAP_WEB_KEY",result["message"])
        for address in ("烟台山","仓山万达","三坊七巷","五四北泰禾","奥体中心","大学城","苏万宝","马尾","晋安湖"):
            geo = self.call("/api/amap/geocode",dict(address=address))
            self.assertEqual(geo["source"],"local_landmark_fallback")
            self.assertTrue(119<geo["lng"]<120 and 25<geo["lat"]<27)
        self.assertFalse(audit())
        self.assertEqual(self.client.post("/api/amap/geocode",json=dict(address="不存在的地名")).status_code,422)

    def test_mcp_probe_and_geocode_transport(self):
        def serve(req):
            self.assertEqual(req.method,"POST")
            body = json.loads(req.content)
            if "id" not in body:
                return httpx.Response(202)
            if body["method"]=="initialize":
                result = {"protocolVersion":"2025-03-26"}
            elif body["method"]=="tools/list":
                result = {"tools":[{"name":"maps_weather"},{"name":"maps_geo"}]}
            elif body["params"]["name"]=="maps_weather":
                self.assertEqual(body["params"]["arguments"],dict(city="350100"))
                result = dict(structuredContent=dict(lives=[dict(weather="晴",temperature=21,windpower=2)]))
            else:
                result = dict(structuredContent=dict(results=[dict(location="119.31,26.03",formatted_address="标准地址")]))
            return httpx.Response(200,json=dict(id=body["id"],jsonrpc="2.0",result=result))
        app.state.key = "web-private"
        with patch("backend.app.AmapClient",side_effect=lambda *a,**kw:AmapClient(*a,**kw,transport=httpx.MockTransport(serve))):
            result = self.call("/api/amap/test",{})
            self.assertTrue(result["success"])
            self.assertEqual(result["tools"],["maps_weather","maps_geo"])
            self.assertEqual(result["weather"]["temperature"],21)
            self.assertEqual([r["tool_name"] for r in audit()],["initialize","notifications/initialized","tools/list","maps_weather"])
            geo = self.call("/api/amap/geocode",dict(address="私密地址"))
            self.assertEqual(geo["formatted_address"],"标准地址")
            self.assertEqual(geo["lng"],119.31)
        self.assertNotIn("web-private",str(audit()))
        self.assertNotIn("私密地址",str(audit()))

    def test_live_custom_budget_persistence_and_failure(self):
        def serve(req):
            params = req.url.params
            if "regeo" in req.url.path:
                obj = dict(regeocode=dict(formatted_address="标准路1号",addressComponent=dict(district="仓山区")))
            else:
                line = params["origin"]+";"+params["destination"]
                obj = dict(route=dict(paths=[dict(distance="1320",duration="420",tolls=0,steps=[dict(polyline=line)])]))
            return httpx.Response(200,json=dict(obj,status="1"))
        app.state.key = "web-private"
        args = dict(name="实时测试",lng=119.275,lat=26.042)
        with patch("backend.siting.AmapClient",side_effect=lambda *a,**kw:AmapClient(*a,**kw,transport=httpx.MockTransport(serve))):
            result = self.call("/api/sites/custom",args)
        self.assertEqual(result["calls"],10)
        self.assertEqual(len(audit()),10)
        self.assertEqual(result["source"],"live_amap_custom")
        self.assertEqual(result["site"]["district"],"仓山区")
        self.assertEqual(result["site"]["replenishment"]["duration_min"],7)
        data = ds.snapshot()
        nearest = sorted(data["communities"],key=lambda c:ds.distance(args,c))[:8]
        routes = [r for r in data["routes"] if r["site_id"]==result["site"]["id"]]
        self.assertEqual(routes,result["routes"])
        self.assertEqual([r["community_id"] for r in routes],[c["id"] for c in nearest])
        self.assertTrue(all(r["source"]=="live_amap_custom" for r in routes))
        def fail(req):
            if "bicycling" in req.url.path:
                return httpx.Response(403)
            return serve(req)
        with patch("backend.siting.AmapClient",side_effect=lambda *a,**kw:AmapClient(*a,**kw,transport=httpx.MockTransport(fail))):
            result = self.call("/api/sites/custom",dict(args,lng=119.277))
        self.assertTrue(result["warnings"])
        self.assertLessEqual(result["calls"],12)
        self.assertEqual(result["source"],"custom_estimate")
        self.assertTrue(all(r["source"]=="custom_estimate" for r in result["routes"]))
        self.assertNotIn("web-private",str((audit(),ds.read(ds.CUSTOM))))

    def test_assistant_new_intents(self):
        r = self.call("/api/assistant/ask",dict(question="金山 PK 宝龙，差额拆解、VaR 亏损风险、24小时骑手排班 UPH"))
        pk = self.call("/api/compare",dict(site_a_id="site_jinshan",site_b_id="site_baolong"))
        for token in ("P10","众包缺口","UPH","回本概率","南通大仓干线补货差",pk["headline_verdict"]):
            self.assertIn(token,r["answer"])
        self.assertEqual(r["highlights"][0]["value"],pk["site_a"]["monte_carlo_summary"]["profit_probability_pct"])
        self.assertIn("profit_bridge",r["tool_trace"])

    def test_both_report_formats(self):
        for format in ("html","markdown"):
            body = self.call("/api/report/export",dict(format=format,weather_stress_mode=True))
            for token in ("蒙特卡洛 1,000 次","P10","24 小时","众包缺口","PK 利润归因","净增量蚕食影响差","常态","峰值在岗",
                          "OR-Tools CP-SAT","高德开放平台能力调用清单","maps_weather","demo_snapshot","台风暴雨"):
                self.assertIn(token,body)
            if format=="html":
                self.assertIn("@media print",body)
                self.assertIn("size:A4",body)
                self.assertEqual(body.count("<table>"),5)
            else:
                self.assertIn("| --- |",body)
        self.assertFalse(audit())


class Finance(unittest.TestCase):
    def test_hand_check(self):
        p = Inputs(daily_orders=1800,avg_ticket_yuan=60)
        u = simulate(p,1,11400,.3)
        cm = 60*(.245-.032)-2.4-4.2-.85
        fixed = 360*58+72000+11.4*2*45*3.5
        self.assertAlmostEqual(u["cm1"],cm)
        self.assertAlmostEqual(u["breakeven_daily_orders"],fixed/(30*cm))
        self.assertAlmostEqual(u["monthly_book_profit"],54000*cm-fixed)
        self.assertAlmostEqual(u["monthly_incremental_profit"],54000*.85*cm-fixed)
        self.assertAlmostEqual(u["payback_months"],520000/u["monthly_net_profit"])
        self.assertAlmostEqual(u["annual_roi_pct"],1200/u["payback_months"])
        self.assertAlmostEqual(sum(r["value"] for r in u["waterfall"][:-1]),u["monthly_net_profit"])
        self.assertEqual([r["daily_orders"] for r in u["sensitivity_curve"]],list(range(400,2201,150)))
        stress = simulate(p.model_copy(update={"weather_stress_mode":True}),1)
        self.assertEqual(stress["daily_orders"],2250)
        self.assertAlmostEqual(stress["cm1"],60*(.245-.042)-2.4-5.05*1.35)

    def test_nonpositive(self):
        u = simulate(Inputs(gross_margin_pct=0,daily_orders=0))
        self.assertIsNone(u["payback_months"])
        self.assertIsNone(u["breakeven_daily_orders"])
        self.assertIn("无法",u["warning"])
        assert_finite(u)
        book = simulate(Inputs(net_incremental=False),overlap_rate=.9)
        self.assertEqual(book["monthly_net_profit"],book["monthly_book_profit"])


if __name__=="__main__":
    unittest.main()
