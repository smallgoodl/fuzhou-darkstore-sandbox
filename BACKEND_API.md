# 榕仓智选后端联调

在项目根目录执行 `python -m uvicorn backend.app:app --host 127.0.0.1 --port 8000`，打开 [FastAPI 文档](http://127.0.0.1:8000/docs)。示例报告在 [HTML](reports/demo_review.html) 和 [Markdown](reports/demo_review.md)。HTML 支持 Ctrl+P 选择 A4。

## 经营情景

三个计算接口及原有 UE 接口共享参数。以下为风险模拟请求，其他接口去掉最后三个专用字段。对比接口用 `site_a_id`、`site_b_id` 替换 `site_id`。

```json
{
  "site_id": "site_dongerhuan",
  "data_mode": "demo_snapshot",
  "max_riding_min": 25,
  "net_incremental": true,
  "weather_stress_mode": false,
  "overrides": {},
  "seed": 20261227,
  "iterations": 1000,
  "compare_all": true
}
```

- `data_mode` 默认 auto，有实时同步快照则优先读取。显式 live_amap 缺少快照时返回 422。候选仓 ID 以 GET /api/overview 返回的 sites 为准。
- `overrides` 只覆盖明确传入的字段。顶层天气、利润口径优先于 overrides。比较时两仓使用相同覆盖参数，留空保留各自的租金、面积、客单等差异。
- POST /api/ue/monte_carlo 顶层为选中仓完整结果。compare_all 开启后另含 comparison 数组，各仓共用种子，无重复直方图。模拟次数允许 1 至 100000。各风险因子独立，截断正态采用拒绝重采样，分流率按基准的 75% 至 125% 均匀抽样后限制到 0 至 85%。P10 是第 10 百分位，回本分母包含亏损样本。16 箱等宽，跨零时对齐零边界。
- POST /api/ops/hourly 返回 hourly 数组，order_share 为比例，order_share_pct 为百分数。orders 为期望订单，可有小数。peak_hour 为 0 至 23 的整数。单趟为加权单程骑行加取送时间，UPH 为每趟单量乘 60 再除以单趟分钟数。分流订单仍需配送。archetype_mix 是 SLA 内按日单加权的比例，按 POI 分类码与名称推断，未识别类型按住宅。无有效覆盖时以均匀曲线占位，不能据此排班。
- POST /api/compare 返回 site_a、site_b、profit_bridge、profit_delta、winner_site_id、headline_verdict 和 top_factors。profit_bridge 为八行 label、value，按 B 到 A 的方向，正值增利。前七项基于账面单量，最后一项调整转单贡献。按累计差额取分，持平时 winner_site_id 为空。
- GET /api/overview 在 sites 和 ranking 每行提供 monte_carlo_summary、hourly_summary。POST /api/assistant/ask 返回 highlights，包含 label、value、unit。POST /api/report/export 支持 format 为 html 或 markdown。未指定对手时主评仓与其余月净利最高仓比较。CP-SAT 延用去重基础需求、净增量利润和重叠惩罚。

## 高德与模型

POST /api/amap/config 可分次设置 key、prefer_mcp、js_key、js_security_code、llm_api_key、llm_base_url、llm_model。空字符串可清除对应密钥。修改模型地址时请同时传入该服务的令牌，以免沿用原服务凭据。运行时更新只作用于当前进程。环境变量见 .env.example。ALLOWED_ORIGINS 为逗号分隔的完整来源，服务启动时读取。部署到公网前应在网关限制配置、同步及写入接口的访问。

| 接口 | 行为 |
|---|---|
| GET /api/health | 查看数据模式和配置标志 |
| GET /api/map/config | 仅供浏览器初始化，返回 has_js_key、js_key、js_security_code |
| POST /api/amap/test | 使用当前 Web Key 发起 MCP 握手、工具发现、福州天气实况请求，检查 success、tools、weather、latency_ms、calls |
| POST /api/amap/geocode | 传 address 和可选 city，默认福州。无 Key 仅匹配本地地标，未命中返回 422 |
| POST /api/sites/custom | 必填 name、lng、lat，坐标系 GCJ-02。响应含 site、routes、warnings、calls、source、data_mode |
| DELETE /api/sites/custom/{site_id} | 只删除本地自定义仓和随仓存储的路径 |
| GET /api/amap/audit | 实际请求记录，支持 ?format=markdown |

自定义仓默认 use_live_amap=true。为满足 12 次总预算，直接使用注册表映射的高德 Web 服务。正常请求为一次逆编码、一次普通驾车和最近八个需求点的骑行，余量用于版本回退。部分失败时整仓按本地几何估算。估算仅纳入 3 km 内需求点，跨江时沿最近参考桥位绕行，未核验非机动车通行。需求快照发生变化时按目标 ID 和坐标检查缓存，失配时重新估算骑行并提示。实时路线不会把演示需求量变为实测订单。

本地词典取项目快照及公开地点参考点，另补充[烟台山公园](https://ditu.amap.com/place/B024F05AB8)、[海峡奥体中心](https://www.amap.com/place/B024F0ZX4I)、[五四北泰禾广场公交站](https://www.amap.com/place/BV10209062)和[马尾罗星塔公园](https://www.amap.com/place/B024F03YLM)。地标只提供附近参考坐标，返回 source_url 便于核实。

## 复验

```powershell
python -m compileall backend scripts tests
python -m unittest discover -s tests -v
python -m scripts.benchmark_risk
```

性能脚本临时启动本机随机端口，每组 30 次。引擎计时使用已算好的 UE，HTTP 计时包含快照读取、空间计算、UE、模拟、响应传输及 JSON 解码。脚本结束自动关闭服务。联网测试使用隔离目录和模拟传输，不计入工作区的高德审计。
