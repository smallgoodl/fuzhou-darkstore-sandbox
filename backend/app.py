"""python -m uvicorn backend.app:app --host 127.0.0.1 --port 8000"""
from fastapi import FastAPI, Request, Response
from urllib.parse import urlsplit
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, PlainTextResponse
from fastapi.staticfiles import StaticFiles

from . import data_store as ds, schemas as sc
from .amap_client import CAPABILITY_REGISTRY, AmapClient, AmapError, audit, export_audit_markdown
from .compare import compare
from .hourly_ops import schedule
from .monte_carlo import simulate as risk
from .siting import create_custom, landmark
from .analytics import evaluate, ranking
from .assistant import ask
from .optimizer import optimize
from .report_generator import generate
from .sync import sync

app = FastAPI(title="榕仓智选",version="1.0")
app.add_middleware(CORSMiddleware, allow_origin_regex=r"https?://(localhost|127\.0\.0\.1)(:\d+)?",
                   allow_origins=[s.strip() for s in ds.env("ALLOWED_ORIGINS").split(",") if s.strip()],
                   allow_methods=["GET","POST","DELETE"], allow_headers=["Content-Type"])
frontend = ds.ROOT/"frontend"
app.state.key = ds.env("AMAP_WEB_KEY")
app.state.prefer = True
app.state.js_key = ds.env("AMAP_JS_KEY")
app.state.js_security_code = ds.env("AMAP_JS_SECURITY_CODE")
app.state.llm = {}


def llm_config():
    return dict({"llm_api_key":ds.env("LLM_API_KEY"),
                 "llm_base_url":ds.env("LLM_BASE_URL","https://api.openai.com/v1"),
                 "llm_model":ds.env("LLM_MODEL","gpt-4o-mini")}, **app.state.llm)


@app.exception_handler(RequestValidationError)
async def invalid(request: Request, exc):
    errors = [{"field":".".join(map(str,e["loc"])), "message":e["msg"]} for e in exc.errors()]
    return JSONResponse({"detail":"请检查参数","errors":errors},status_code=422)


@app.exception_handler(ValueError)
async def missing(request: Request, exc):
    return JSONResponse({"detail":str(exc)},status_code=422)


@app.exception_handler(AmapError)
async def amap_failure(request: Request, exc):
    return JSONResponse({"detail":str(exc),"synced":False},status_code=502)


@app.middleware("http")
async def guard(request, call_next):
    try:
        return await call_next(request)
    except Exception:
        return JSONResponse({"detail":"处理失败，请检查本地快照、文件权限和服务配置"},status_code=503)


@app.get("/")
def root():
    page = frontend/"index.html"
    if page.is_file():
        return FileResponse(page)
    return {"message":"榕仓智选后端已就绪，请将静态首页放入 frontend/index.html","docs":"/docs"}


@app.get("/api/health",response_model=sc.Health)
def health():
    return dict(status="ok",data_mode=ds.snapshot()["data_mode"],amap_configured=bool(app.state.key),
                llm_configured=bool(llm_config()["llm_api_key"]), has_js_key=bool(app.state.js_key),
                prefer_mcp=app.state.prefer)


@app.get("/api/overview")
def overview(data_mode:sc.Mode="auto"):
    data = ds.snapshot(data_mode)
    rows = ranking(data,sc.Score())
    for row in rows:
        mc, ops = risk(row,histogram=False), schedule(data,row,detail=False)
        summaries = dict(monte_carlo_summary={k:mc[k] for k in (
            "profit_probability_pct","p10_monthly_profit","p50_monthly_profit","risk_grade")},
            hourly_summary={k:ops[k] for k in ("peak_hour","peak_riders_needed","rider_uph","max_crowdsourced_gap")})
        row.update(summaries)
        ds.get_site(data,row["site_id"]).update(summaries)
    return dict(data,ranking=rows,capabilities=CAPABILITY_REGISTRY)


@app.post("/api/score")
def score(req:sc.Score):
    data = ds.snapshot(req.data_mode)
    return dict(data_mode=data["data_mode"],ranking=ranking(data,req))


@app.post("/api/ue/simulate")
def simulate(req:sc.Scenario):
    return evaluate(ds.snapshot(req.data_mode),req)


@app.post("/api/ue/monte_carlo")
def monte_carlo(req:sc.MonteCarlo):
    data = ds.snapshot(req.data_mode)
    result = risk(evaluate(data,req),req.iterations,req.seed)
    if req.compare_all:
        selected = {k:v for k,v in result.items() if k!="histogram"}
        result["comparison"] = [
            selected if s["id"]==req.site_id else risk(evaluate(data,req,s["id"]),req.iterations,req.seed,False)
            for s in data["sites"]]
    return result


@app.post("/api/ops/hourly")
def hourly(req:sc.Scenario):
    data = ds.snapshot(req.data_mode)
    return schedule(data,evaluate(data,req))


@app.post("/api/compare")
def pk(req:sc.Compare):
    return compare(ds.snapshot(req.data_mode),req,req.site_a_id,req.site_b_id)


@app.post("/api/optimize",response_model=sc.Solution)
def portfolio(req:sc.Portfolio):
    return optimize(ds.snapshot(req.data_mode),req)


@app.post("/api/amap/config")
def config(req:sc.Config):
    llm = app.state.llm.copy()
    if req.llm_base_url is not None:
        url = req.llm_base_url.rstrip("/")
        parts = urlsplit(url)
        if parts.scheme not in ("http","https") or not parts.hostname or parts.username or parts.query or parts.fragment:
            raise ValueError("请提供不含凭据、查询串的模型服务地址")
        if url != llm_config()["llm_base_url"].rstrip("/"):
            # 更换服务端时，不把已有令牌转发给新地址。
            llm["llm_api_key"] = ""
        llm["llm_base_url"] = url
    if req.llm_model:
        llm["llm_model"] = req.llm_model
    if req.llm_api_key is not None:
        llm["llm_api_key"] = req.llm_api_key.get_secret_value().strip()
    app.state.llm = llm
    for name in ("key","js_key","js_security_code"):
        value = getattr(req,name)
        if value is not None:
            setattr(app.state,name,value.get_secret_value().strip())
    if "prefer_mcp" in req.model_fields_set:
        app.state.prefer = req.prefer_mcp
    return dict(configured=bool(app.state.key),prefer_mcp=app.state.prefer,scope="当前服务进程",
                has_js_key=bool(app.state.js_key),llm_configured=bool(llm_config()["llm_api_key"]))


@app.get("/api/map/config")
def map_config(response:Response):
    response.headers["Cache-Control"] = "no-store"
    private = {app.state.key,llm_config()["llm_api_key"]}
    key = app.state.js_key if app.state.js_key not in private else ""
    code = app.state.js_security_code
    return dict(has_js_key=bool(key),js_key=key,js_security_code=code if key and code not in private else "")


@app.post("/api/amap/test")
def probe():
    if not app.state.key:
        return dict(success=False,message="请先通过 /api/amap/config 设置 key 或配置 AMAP_WEB_KEY，未发起请求",
                    tools=[],weather=None,calls=0,latency_ms=0)
    with AmapClient(app.state.key,limit=12) as client:
        return client.probe()


@app.post("/api/amap/geocode")
def geocode(req:sc.Geocode):
    if not app.state.key:
        return landmark(req.address,req.city)
    with AmapClient(app.state.key,app.state.prefer,limit=8) as client:
        return client.geocode(req.address,req.city)


@app.post("/api/amap/sync")
def synchronize(req:sc.Sync):
    key = req.key.get_secret_value().strip() if req.key else app.state.key
    if not key:
        return dict(synced=False,data_mode=ds.snapshot()["data_mode"],message="请先配置 AMAP_WEB_KEY，未发起请求")
    prefer = req.prefer_mcp if "prefer_mcp" in req.model_fields_set else app.state.prefer
    return dict(synced=True,**sync(key,prefer,req.radius,req.max_communities))


@app.post("/api/sites/custom")
def custom(req:sc.Custom):
    return create_custom(req,app.state.key)


@app.delete("/api/sites/custom/{site_id}")
def remove_custom(site_id:str):
    return ds.delete_custom(site_id)


@app.post("/api/assistant/ask",response_model=sc.Reply)
def assistant(req:sc.Question):
    return ask(ds.snapshot(req.data_mode),req,app.state.key,app.state.prefer,llm_config())


@app.get("/api/amap/audit")
def get_audit(format:str="json"):
    if format=="markdown":
        return PlainTextResponse(export_audit_markdown(),media_type="text/markdown")
    if format!="json":
        raise ValueError("仅支持 json 或 markdown")
    return dict(capabilities=CAPABILITY_REGISTRY,logs=audit())


@app.post("/api/report/export")
def report(req:sc.Report):
    body = generate(ds.snapshot(req.data_mode),req)
    if req.format=="html":
        return HTMLResponse(body)
    return PlainTextResponse(body,media_type="text/markdown")


# 放在所有 API 后面，同时支持 /frontend/... 及首页相对资源地址。
app.mount("/frontend", StaticFiles(directory=frontend), name="frontend")
app.mount("/", StaticFiles(directory=frontend), name="assets")
