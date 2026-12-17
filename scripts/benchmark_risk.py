"""python -m scripts.benchmark_risk。仅绑定本机随机端口，计时包含 HTTP 响应体读取。"""
import json
import socket
import threading
from statistics import median
from time import perf_counter, sleep

import httpx
import uvicorn

from backend import data_store as ds
from backend.analytics import evaluate
from backend.app import app
from backend.monte_carlo import simulate
from backend.schemas import Scenario


def measure(fn, limit, count=30):
    times = []
    for _ in range(count):
        start = perf_counter()
        result = fn()
        times.append((perf_counter()-start)*1000)
        assert result["iterations"]==1000 and sum(b["count"] for b in result["histogram"])==1000
    return dict(count=count, first_ms=round(times[0],3), median_ms=round(median(times),3),
                p95_ms=round(sorted(times)[int(.95*count)],3), max_ms=round(max(times),3),
                limit_ms=limit, passed=max(times)<limit)


def main():
    data = ds.snapshot("demo_snapshot")
    row = evaluate(data, Scenario())
    results = {"sites":len(data["sites"]), "engine":measure(lambda:simulate(row),30)}
    with socket.socket() as sock:
        sock.bind(("127.0.0.1",0))
        url = f"http://127.0.0.1:{sock.getsockname()[1]}"
        server = uvicorn.Server(uvicorn.Config(app,log_level="error",access_log=False))
        thread = threading.Thread(target=server.run,kwargs={"sockets":[sock]},daemon=True)
        thread.start()
        try:
            for _ in range(200):
                if server.started:
                    break
                sleep(.025)
            if not server.started:
                raise RuntimeError("Uvicorn 启动失败")
            with httpx.Client(base_url=url,trust_env=False) as client:
                def request(all_sites):
                    r = client.post("/api/ue/monte_carlo",json=dict(data_mode="demo_snapshot",
                                    iterations=1000,compare_all=all_sites)).raise_for_status().json()
                    if all_sites:
                        assert len(r["comparison"])==len(data["sites"])
                    return r
                results["http_single"] = measure(lambda:request(False),150)
                results["http_compare_all"] = measure(lambda:request(True),150)
        finally:
            server.should_exit = True
            thread.join(5)
    print(json.dumps(results,indent=2))
    return int(not all(r["passed"] for r in results.values() if isinstance(r,dict)))


if __name__=="__main__":
    raise SystemExit(main())
