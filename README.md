# 榕仓智选 · 福州即时零售前置仓空间决策与单仓 UE 指挥舱

> **2026 高德空间智能开发者大赛「探图者计划」（形式 B：使用高德 AI 能力的应用）参赛作品**  
> 一套面向即时零售（生鲜前置仓 / 闪电仓）的端到端商业地理智能决策系统：将 **高德远程 MCP + Web 服务 API + JS API 2.0** 的真实空间计算，直接闭环到 **单仓财务 UE、1,000 次蒙特卡洛风险模拟、24 小时分时骑手排班与 Google OR-Tools CP-SAT 多仓整数规划**。

![主指挥舱总览](docs/screenshots/01_command_center_ue.png)

---

## 核心亮点

1. **戳破“画圆幻觉”：3km 直线圈 vs 真实骑行等时域 + 跨江盲区诊断**
   - 立足福州真实双江格局（闽江 + 乌龙江 + 浦上大桥/金山大桥/尤溪洲大桥等），调用高德骑行路径规划量化绕行系数，脉冲高亮 3km 直线范围内却超时掉出 25 分钟 SLA 的“伪覆盖盲区”，并支持切换 15/20/25/30/35 分钟实时推演扭亏拐点。
2. **揭示“账面第一 vs 净增量反转”：老仓蚕食量化与 8 项双仓利润归因**
   - 用 10 米数值切片圆并集算法精确测算新仓与存量老仓的 3km 覆盖重叠率；支持「净增量」与「账面口径」一键对照，并通过双仓正面 PK 输出 **8 项月利润差额严格归因（守恒误差 < 0.01 元）**。
3. **统计学硕士级风险决策：1,000 次蒙特卡洛盈利概率模拟（< 1ms）**
   - 对日单量、客单价、生鲜损耗、履约单价、蚕食分流五维不确定性执行 1,000 次向量化联合抽样，实时给出 **盈利概率、18/24 月回本概率、P10 保守月净利、A/B/C/D 风险评级与 16 箱红绿分界直方图**。
4. **空间耗时闭环门店运营：24 小时单量脉冲 + 单骑手 UPH + 台风暴雨压测**
   - 由真实骑行耗时与社区客群构成（住宅/办公/高校）推导单骑手人效 UPH、全天 24 小时骑手排班与晚高峰众包缺口；一键开启台风暴雨压测，实时暴露高租金仓转亏风险与运力缺口飙升。
5. **运筹优化决策：Google OR-Tools CP-SAT 多仓组合求解**
   - 在月租总预算、目标开仓数与骑行 SLA 约束下，联合优化去重订单覆盖、净增量盈利与新仓重叠惩罚，毫秒级求得 `OPTIMAL` 最优组合，点击任意组合即刻联动地图高亮联合覆盖与重叠社区琥珀双环。
6. **原生高德开放平台双模集成 + 透明脱敏审计 + 一键 A4 投资研报**
   - 优先接入高德远程 **MCP Server (`https://mcp.amap.com/mcp`)**（Streamable HTTP + SSE），自动回退与折线补全至 **高德 Web 服务 API v3/v4/v5**，前端支持 **内置高精度矢量引擎 ↔ 高德 JS API 2.0 真地图** 一键切换；支持点击地图/输入福州地标实时勘测新增自定义仓，并一键导出可打印 A4 投资立项研报与第四章高德能力清单 Markdown。

---

## 界面实拍

| 高德 JS API 2.0 极夜蓝真地图 + 真实补货路网 | 高德 79 次实时调用审计监控台 |
|---|---|
| ![高德极夜蓝真地图](docs/screenshots/08_live_amap_js_dark.png) | ![高德实时审计](docs/screenshots/09_live_amap_mcp_audit.png) |

| 乌龙江跨江伪覆盖盲区（高新区仓 D 级） | 金山老仓蚕食反转 & 双仓利润归因 PK |
|---|---|
| ![乌龙江跨江盲区](docs/screenshots/04_wulongjiang_blindspots.png) | ![金山蚕食反转](docs/screenshots/02_pk_cannibalization.png) |

| OR-Tools CP-SAT 多仓协同优化 | 汇报亮白投影主题（支持大屏答辩） |
|---|---|
| ![OR-Tools多仓优化](docs/screenshots/05_ortools_cpsat.png) | ![亮白主题](docs/screenshots/06_light_presentation.png) |

---

## 快速启动（30 秒运行）

### 方式一：Windows 一键双击启动
直接双击项目根目录的 `start.bat`，脚本将自动检查 Python 依赖、启动 FastAPI 服务并打开浏览器访问 `http://127.0.0.1:8000`。

### 方式二：命令行启动
```powershell
pip install -r requirements.txt
python -m uvicorn backend.app:app --host 127.0.0.1 --port 8000
```
启动后访问：
- 空间决策指挥舱：`http://127.0.0.1:8000/`
- Swagger API 文档：`http://127.0.0.1:8000/docs`

### 方式三：Docker / 魔搭创空间（ModelScope Studio）一键部署
项目内置标准 `Dockerfile`（默认监听 `PORT=7860`）：
```bash
docker build -t rongcang-darkstore .
docker run --rm -p 7860:7860 rongcang-darkstore
```

---

## 接入真实高德开放平台能力（Live Amap / MCP 模式）

左上角可切换 **高德实时** 与 **压测基准**。即使未配置 Key，有已采集快照时也优先展示上次实测结果，否则加载基准。配置 JS Key 后将自动尝试真底图，加载失败可继续使用内置矢量。详见[发布与部署指南](docs/GitHub与魔搭创空间部署指南.md)。

1. 在 [高德开放平台控制台](https://console.amap.com/) 申请免费 **Web 服务 Key**（以及可选 **Web 端 JS API Key + `securityJsCode`**）；
2. **网页内配置**：点击右上角「高德配置」填入 Key → 点击「MCP 探活测试」与「同步福州高德数据」；
3. **或命令行同步**：
   ```powershell
   python scripts/sync_amap_data.py  # 事先通过环境变量配置 AMAP_WEB_KEY
   ```
   默认按 0–1、1–2、2–3 km 分层抽样，每仓目标 4/5/5 个点，住宅 92 单、办公 68 单为每日演示假设。单次同步自动控制调用预算，生成 `data/amap_live_snapshot.json` 与脱敏实测凭证 `data/amap_audit_log.json`。

---

## 自动化测试与性能验证

```powershell
# 语法编译检查
python -m compileall backend scripts tests
node --check frontend/js/api.js frontend/js/charts.js frontend/js/map_engine.js frontend/js/app.js

# 运行全量 33 项单元测试（含 UE 手算校验、CP-SAT 穷举等价验证、120 组利润归因守恒、MCP 协议与脱敏测试）
python -m unittest discover -s tests -v

# 运行蒙特卡洛与 API 端到端性能压测
python -m scripts.benchmark_risk
```

---

## 目录结构

```text
fuzhou-darkstore-sandbox/
├── backend/                     # FastAPI 后端与核心计算引擎
│   ├── app.py                   # REST API 路由与静态托管
│   ├── amap_client.py           # 高德远程 MCP (Streamable HTTP/SSE) + Web API v3/v4/v5 + 审计日志
│   ├── analytics.py             # 10m 切片圆并集蚕食率、盲区诊断与四维选址评分
│   ├── ue_model.py              # 单仓 UE 财务模型（CM1/CM2/回本/瀑布图/敏感性曲线）
│   ├── monte_carlo.py           # 1,000 次五维联合蒙特卡洛风险模拟引擎
│   ├── hourly_ops.py            # 24h 分时单量脉冲、单骑手 UPH 与众包运力缺口
│   ├── compare.py               # 双仓正面 PK 与八项月利润差额严格归因
│   ├── optimizer.py             # Google OR-Tools CP-SAT 多仓整数规划求解器
│   ├── siting.py                # 地理编码、跨江河道几何判别与实时自定义选址
│   ├── assistant.py             # 工具先算 AI 空间决策引擎（支持 Grounded LLM 与离线推理）
│   └── report_generator.py      # A4 可打印 HTML & Markdown 投资评审报告生成器
├── frontend/                    # 零构建现代空间指挥舱前端
│   ├── index.html
│   ├── styles.css               # 曜石暗黑 + 汇报亮白双主题设计系统
│   └── js/                      # api.js / map_engine.js / charts.js / app.js
├── data/                        # 福州基准快照与高德实测审计日志
├── scripts/                     # 实时高德同步 CLI、演示快照构建与性能基准脚本
├── tests/                       # 33 项全链路自动化单元测试
├── docs/                        # V1 通关 Prompt、V2 方案文档、5 分钟录屏脚本与实拍截图
├── reports/                     # 预生成示例 A4 HTML & Markdown 评审报告
├── Dockerfile                   # 支持魔搭创空间与云容器一键部署
├── start.bat                    # Windows 双击一键启动脚本
└── BACKEND_API.md               # 后端完整接口契约与联调说明
```
