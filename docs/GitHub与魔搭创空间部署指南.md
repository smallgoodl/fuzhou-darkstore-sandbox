# 榕仓智选 GitHub 与魔搭创空间部署指南

以下命令使用 PowerShell，在项目根目录执行。公开演示建议只放可公开的数据，采集与配置留在受信任的本机或私有空间。当前应用没有用户鉴权，网页配置对整个服务进程生效，公开访问者也能发起同步、修改配置和消耗配额。

## 一、首次发布到 GitHub

1. 在 GitHub 新建空的公开仓库，不勾选自动生成 README。首次初始化和发布前巡检如下。已有仓库可跳过初始化。

```powershell
git init -b main
python scripts/build_submission_html.py
if ($LASTEXITCODE -ne 0) { throw "打印版生成失败" }
python scripts/pre_publish_check.py
if ($LASTEXITCODE -ne 0) { throw "巡检未通过" }
git check-ignore -v -- .env
if ($LASTEXITCODE -ne 0) { throw "请确认本机配置已被忽略" }
if (git ls-files -- .env) { throw "本机配置已受版本控制，停止发布" }
```

2. 先检查截图中的输入框、报告中的业务信息和审计记录。脚本只做本地文本、JSON、文件完整性和图片结构检查，不识别截图文字，也不审查提交历史。发现泄露时先撤销和轮换相应凭据，处理受影响的历史后再发布。
3. 使用文件清单暂存，检查文件名和差异统计。下面的提交包含演示基准及已脱敏审计记录。请确认拥有对外发布数据、截图和报告的权限。

```powershell
git add -- .gitignore .gitattributes .dockerignore Dockerfile requirements.txt README.md BACKEND_API.md start.bat
git add -- backend frontend scripts tests docs reports data/fuzhou_demo_snapshot.json data/amap_audit_log.json
git diff --cached --name-only
git diff --cached --stat
if (git ls-files -- .env) { throw "停止提交" }
```

4. 确认清单后提交。将远程地址替换成自己的仓库地址，已有 origin 时先用 `git remote -v` 核对，省略添加命令。

```powershell
git commit -m "发布榕仓智选 V2 参赛版"
git remote add origin https://github.com/OWNER/REPOSITORY.git
git push -u origin main
```

## 二、部署魔搭创空间 Docker 空间

1. 登录[魔搭创空间](https://modelscope.cn/studios)，新建 Docker 类型空间，选择资源和可见性。演示可先试 CPU，确认计费与休眠选项。使用空间提供的代码仓库地址克隆到独立目录，保留平台生成的空间元数据。将上面核验通过的文件按原目录复制到空间仓库。若 README 有平台 YAML 头，保留该头。根目录须有 Dockerfile，`reports/` 需保留至少一个可发布文件，保证 Docker 的 COPY 能找到目录。
2. [魔搭创空间部署说明](https://modelscope.cn/posts/434564)中使用的服务地址是 `0.0.0.0:7860`。本项目 Dockerfile 已设置 `PORT=7860`、`EXPOSE 7860`，以 Uvicorn 启动 FastAPI。保持端口默认值，平台若覆盖 PORT，转发端口也要一致。可先在本机验证镜像。

```powershell
docker build -t rongcang-v2 .
docker run --rm -p 7860:7860 rongcang-v2
```

3. **无 Key 演示**。只带基准文件即可使用四仓、故事镜头、排班、优化、离线 AI 与报告。要展示双快照，可在确认数据授权并复核脱敏后，通过空间文件管理单独上传已采集的 `data/amap_live_snapshot.json` 到同一路径，或在有权限的私有空间同步生成。该文件默认被 Git 忽略，普通推送不会带上它。本机 Docker 构建会复制本地 data 目录中的快照。重建前确认运行时新增文件是否有持久化存储。
4. **私有空间接入服务**。在空间设置的环境变量或密文（Secrets）中按名称逐项添加并重启。密钥值仅填入密文输入框，不写进代码、Dockerfile、README、构建参数或提交记录。

| 名称 | 作用 |
|---|---|
| `AMAP_WEB_KEY` | 服务端 MCP 与 Web 服务 API，按高德账户配额计量 |
| `AMAP_JS_KEY`、`AMAP_JS_SECURITY_CODE` | 可选高德 JS API 2.0。当前前端会从 `/api/map/config` 取得这两项，浏览器可见。使用独立 Web 端凭据，限制授权域名及配额，不能复用服务端密钥 |
| `LLM_API_KEY` | 可选模型服务密文，模型调用可能收费，未配置时使用本地确定性分析 |
| `LLM_BASE_URL`、`LLM_MODEL` | 可选普通变量，指定可信的模型服务地址和模型名 |

5. 在空间仓库复跑上述生成、巡检和 Git 忽略检查。通过空间提供的上传或 Git 提交流程部署，查看构建日志和运行状态。打开空间实际应用地址并检查 `/api/health`、`/api/overview?data_mode=demo_snapshot`。有实测快照时 `/api/overview?data_mode=live_amap` 应返回 200，无快照时返回 422，点击「高德实时」应提示同步。浏览器端配置可用时先显示内置矢量，再尝试高德底图。

## 三、答辩前快速验收

- 点击「高德实时」→「③ 乌龙江跨江盲区」。若 25 分钟下没有盲区，点击洞察条快捷按钮切换，核对基准的 4 个红色绕行标签，再切换至 35 分钟。
- 在高德底图分别检查明暗主题、缩放拖动、老仓圈与南通补货路线。在「多仓优化」中点击重叠数大于零的组合，核对琥珀双环。网络中断时可用内置矢量继续演示。
- 打开 `docs/V2_作品方案文档_形式B_打印版.html`，保持相邻的 screenshots 文件夹，按 Ctrl+P，选择 A4 纵向、默认边距、100% 缩放，关闭浏览器页眉页脚，启用背景图形，另存为 PDF。
