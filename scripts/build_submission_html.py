"""从形式 B 原稿生成可离线打印的 A4 方案。"""
import html
import re
from pathlib import Path

DOCS = Path(__file__).resolve().parents[1] / "docs"
SOURCE = DOCS / "V2_作品方案文档_形式B.md"
OUTPUT = SOURCE.with_name(SOURCE.stem + "_打印版.html")


def architecture():
    rows = [
        ("01   前端空间决策指挥舱", [
            ("地图引擎", "高德底图 / 本地矢量", "等时域 · 路线 · 盲区"),
            ("经营分析引擎", "五大工作台 · SVG 图表", "双仓 PK · 分时排班"),
            ("演示与报告引擎", "四组故事镜头 · 双主题", "A4 立项研报预览")]),
        ("02   FastAPI 计算与双模引擎", [
            ("数据接入", "MCP 优先 · REST 补全", "三圈层抽样 · 脱敏审计"),
            ("空间与经营计算", "UE · 蒙特卡洛 · 排班", "重叠率 · CP-SAT 优化"),
            ("AI 空间决策总监", "工具计算 · 可选 LLM", "证据追溯 · 报告生成")]),
        ("03   高德开放平台与本地存储", [
            ("远程 MCP", "Streamable HTTP", "工具发现 · 天气 · 地理编码"),
            ("Web 服务 API", "周边搜索 · 骑行路径", "驾车补货 · 逆地理编码"),
            ("本地 JSON 快照", "高德实时 / 压测基准", "原子写入 · 审计日志")])]
    parts = ['''<svg viewBox="0 0 1000 610" role="img" aria-label="系统架构图">
    <defs><marker id="arrow" markerWidth="6" markerHeight="6" refX="5" refY="3"
    orient="auto-start-reverse"><path fill="#067e82" d="M0 0L6 3 0 6Z"/></marker></defs>
    <rect width="1000" height="610" rx="22" fill="#102942"/>''']
    for i, (title, boxes) in enumerate(rows):
        y = 35 + i*201
        parts.append(f'<text x="32" y="{y}" fill="#70ebe1" font-size="23" font-weight="bold">{title}</text>')
        for j, (label, a, b) in enumerate(boxes):
            x = 32+j*291
            parts.append(f'''<g transform="translate({x} {y+15})" text-anchor="middle" fill="#143450">
              <rect width="276" height="112" rx="11" fill="#f1f8fc"/>
              <text x="138" y="33" font-size="22" font-weight="bold">{label}</text>
              <text x="138" y="66" font-size="18">{a}</text><text x="138" y="92" font-size="18">{b}</text>
            </g>''')
        if i < 2:
            parts.append(f'''<path d="M461 {y+135}v69" stroke="#067e82" stroke-width="3"
            marker-start="url(#arrow)" marker-end="url(#arrow)"/>
            <text x="485" y="{y+165}" fill="#deeff7" font-size="18">
            {("REST / JSON · 场景参数与计算结果", "高德工具调用 · 快照读写")[i]}</text>''')
    return '<figure class="diagram">' + ''.join(parts) + '''<path d="M292 49V12H951V149"
    stroke="#58dfd1" fill="none" stroke-width="2" stroke-dasharray="6 5"/>
    <rect x="916" y="149" width="68" height="398" rx="14" fill="#1c4960"/>
    <text transform="translate(942 348) rotate(-90)" fill="white" font-size="22" text-anchor="middle">
    浏览器直连 · 高德地图 JS API 2.0</text></svg></figure>'''


def inline(value):
    value = html.escape(value)
    value = re.sub(r"`([^`]+)`", r"<code>\1</code>", value)
    value = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", value)
    return re.sub(r"\*([^*]+)\*", r"<em>\1</em>", value)


def render(markdown):
    lines = [line.strip() for line in markdown.splitlines()]
    out = []
    i = figures = 0
    while i < len(lines):
        line = lines[i]
        i += 1
        if not line or line == "---" or line.startswith("# "):
            continue  # 两个一级标题已排入封面
        if line == "```mermaid":
            i = lines.index("```", i)+1
            out.append(architecture())
        elif line.startswith("## "):
            out.append(f'<h2>{inline(line[3:])}</h2>')
        elif line.startswith("### "):
            br = line.startswith(("### 2.2", "### 2.3", "### 3.3", "### 4.1", "### 附录"))
            out.append(f'<h3 class="{"new" if br else ""}">{inline(line[4:])}</h3>')
        elif match := re.fullmatch(r"!\[(.*?)\]\((screenshots/[\w.-]+\.png)\)", line):
            alt, src = match.groups()
            caption = alt
            if i < len(lines) and lines[i].startswith("*图"):
                caption = lines[i].strip("*")
                i += 1
            figures += 1
            br = "new" if figures in (3, 5, 9) else ""
            out.append(f'<figure class="{br}"><img alt="{html.escape(alt)}" src="{src}">'
                       f'<figcaption>{inline(caption)}</figcaption></figure>')
        elif line.startswith("|"):
            def cells(row):
                return [v.strip() for v in row.strip("|").split("|")]
            headers = cells(line)
            align = cells(lines[i])
            i += 1
            sizes = {9: [13, 12, 8, 11, 9, 9, 11, 9, 18], 3: [23, 33, 44],
                     5: [6, 20, 19, 32, 23] if headers[0] == "序号" else [17, 23, 12, 12, 36]}
            cols = ''.join(f'<col style="width:{n}%">' for n in sizes.get(len(headers), []))
            out.append(f'<table class="c{len(headers)}"><colgroup>{cols}</colgroup><thead><tr>'
                       + ''.join(f'<th>{inline(v)}</th>' for v in headers) + '</tr></thead><tbody>')
            while i < len(lines) and lines[i].startswith("|"):
                row = cells(lines[i])
                if len(row) != len(headers):
                    raise ValueError(f"表格列数异常，原稿第 {i+1} 行")
                out.append('<tr>'+''.join(f'<td class="{"num" if a.endswith(":") else ""}">{inline(v)}</td>'
                                          for a,v in zip(align,row))+'</tr>')
                i += 1
            out.append('</tbody></table>')
        elif line.startswith(">"):
            block = [line[1:].strip()]
            while i < len(lines) and lines[i].startswith(">"):
                block.append(lines[i][1:].strip())
                i += 1
            out.append('<blockquote>'+render('\n'.join(block))+'</blockquote>')
        elif re.match(r"^(-|\d+\.) ", line):
            tag = 'ul' if line.startswith('-') else 'ol'
            out.append(f'<{tag}>')
            while True:
                out.append('<li>'+inline(line.split(' ',1)[1])+'</li>')
                if i == len(lines) or not re.match(r"^- " if tag == 'ul' else r"^\d+\. ", lines[i]):
                    break
                line = lines[i]
                i += 1
            out.append(f'</{tag}>')
        else:
            out.append('<p>'+inline(line)+'</p>')
    return '\n'.join(out)


COVER = '''<section class="cover">
<div class="event">2026 高德空间智能开发者大赛 · 探图者计划</div>
<svg class="orbit" viewBox="0 0 500 500" fill="none" stroke="#55e2da">
<circle cx="250" cy="250" r="239" opacity=".26"/><circle cx="250" cy="250" r="177" stroke-dasharray="5 5"/>
<circle cx="250" cy="250" r="106" opacity=".5"/>
<path d="M64 328L157 149 263 102 382 196 422 302 273 397Z" fill="#4be8e3" fill-opacity=".1" stroke-width="2"/>
<path d="M0 240Q140 133 252 251T500 225" stroke="#5297cb" stroke-width="20" opacity=".55"/>
<path d="M157 149L250 250 422 302M250 250L273 397" stroke-width="3"/>
<g fill="#ffcb73"><circle cx="157" cy="149" r="8"/><circle cx="422" cy="302" r="8"/>
<circle cx="273" cy="397" r="8"/><circle cx="250" cy="250" r="14"/></g></svg>
<div class="hero"><small>FUZHOU　 /　 SPATIAL INTELLIGENCE　 +　 UE</small>
<h1>榕仓智选<span>——福州即时零售前置仓空间选址与单仓盈利（UE）决策沙盘</span></h1>
<div class="form">形式 B：使用高德 AI 能力的应用</div></div>
<div class="metrics"><div><b>79 次</b>高德实测</div><div><b>15 项</b>MCP 工具</div>
<div><b>1,000 次</b>蒙特卡洛</div><div><b>19 ms</b>CP-SAT 求解</div></div>
<footer>V2　作品方案文档 <span>2026 年 12 月</span></footer></section>'''

STYLE = """
*{box-sizing:border-box}
body{background:#dae4ee;margin:0;font:10.3pt/1.68 "Microsoft YaHei","PingFang SC",sans-serif;color:#253d52}
nav{position:sticky;top:0;z-index:2;background:#102942;text-align:center;padding:12px}
button{border:0;background:#61e5d5;color:#092740;border-radius:6px;font:bold 14px sans-serif;padding:11px 25px;cursor:pointer}
main{max-width:210mm;background:white;margin:7mm auto;padding:14mm;box-shadow:0 10px 60px #17334e30}
.cover{height:265mm;position:relative;overflow:hidden;isolation:isolate;background:radial-gradient(ellipse at 100% 24%,#10506a,transparent 60%),linear-gradient(149deg,#102944,#061122 70%);color:white;padding:13mm;display:flex;flex-direction:column;justify-content:space-between}
.orbit{width:128mm;position:absolute;right:-30mm;top:25mm;z-index:-1;opacity:.65}
.event,footer{letter-spacing:1.4px;font-weight:600}
.event{border-top:2px solid #61e5d5;padding-top:6mm}
.hero{margin:56mm 0 auto}
small{font:bold 10pt Arial;letter-spacing:2px;color:#7af1df}
h1{font-size:47pt;letter-spacing:4px;margin:5mm 0 9mm;line-height:1.24}
h1 span{display:block;max-width:135mm;font-size:17pt;letter-spacing:1px;line-height:1.65;margin-top:6mm}
.form{color:#86f5df;border-left:3px solid;padding-left:4mm;font-size:12pt}
.metrics{display:grid;grid-template-columns:repeat(4,1fr);border-block:1px solid #618095;padding:5mm 0;margin-bottom:11mm;color:#bcd4e4}
.metrics b{display:block;font:700 17pt/1.7 Arial,sans-serif;color:white}
footer span{float:right}
h2,h3,thead{break-after:avoid}
h2{font-size:16pt;line-height:1.48;border-bottom:2px solid #159996;padding-bottom:3mm;color:#102d49;margin:7mm 0 4mm}
h3{font-size:12.4pt;color:#006c73;margin:5mm 0 3mm;line-height:1.5}
p,ul,ol{margin:2.6mm 0}strong{color:#103452}ol,ul{padding-left:6mm}
li{padding-left:1mm;margin:2mm 0}li::marker{color:#008981;font-weight:bold}
blockquote{margin:3mm 0;background:#eef8f8;border-left:1mm solid #008981;padding:2mm 4mm;font-size:9.5pt}
blockquote p{margin:1mm 0}
code{font: .92em Consolas,monospace;color:#006870;overflow-wrap:anywhere}
table{border-collapse:collapse;table-layout:fixed;width:100%;font:9pt/1.55 "Microsoft YaHei",sans-serif;margin:3mm 0;font-variant-numeric:tabular-nums}
th,td{padding:2mm;text-align:left;border-bottom:1px solid #dbe6ed;overflow-wrap:anywhere}
th{background:#123854;color:white;font-weight:600}
tbody tr:nth-child(even){background:#f1f6fa}
.num{text-align:right}.c9{font-size:8.3pt}.c9 :is(th,td){padding:1.6mm .95mm}
figure,tr,blockquote,li{break-inside:avoid;page-break-inside:avoid}
figure{margin:4mm 0 7mm}
figure img,figure svg{display:block;width:100%;border-radius:2.6mm;box-shadow:0 1mm 4mm #1e39502b}
figcaption{font-size:9.1pt;color:#385167;line-height:1.54;padding:2.5mm 1mm 0;border-bottom:1px solid #d6e1eb;padding-bottom:2mm}
.diagram{margin:2mm 0}
@page{size:A4 portrait;margin:14mm;
 @bottom-left{content:"榕仓智选    /    2026 探图者计划";font:8pt "Microsoft YaHei",sans-serif;color:#587282}
 @bottom-right{content:counter(page) "    /    " counter(pages);font:9pt Arial;color:#126471}}
@page:first{@bottom-left{content:none}@bottom-right{content:none}}
@media print{
 .no-print { display: none; }
 *{-webkit-print-color-adjust:exact;print-color-adjust:exact}
 body,main{background:white;margin:0;max-width:none;padding:0;box-shadow:none}
 .cover{break-after:page;break-inside:avoid}
 h2:not(:first-of-type),.new{break-before:page;margin-top:0}
 p{orphans:2;widows:2}
}
"""


def main():
    content = render(SOURCE.read_text(encoding="utf-8"))
    page = f'''<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">
<title>榕仓智选 · 2026 探图者计划 · 形式 B</title><style>{STYLE}</style></head>
<body><nav class="no-print"><button onclick="window.print()">一键打印 / 另存为参赛 PDF (Ctrl+P)</button></nav>
<main>{COVER}{content}</main></body></html>'''
    refs = re.findall(r'<img [^>]*src="([^"]+)"', page)
    files = {p.relative_to(DOCS).as_posix() for p in (DOCS/"screenshots").glob("*.png") if p.is_file()}
    if not files or set(refs) != files:
        raise ValueError(f"截图缺失或尚未编入原稿：{sorted(files ^ set(refs))}")
    OUTPUT.write_text(page, encoding="utf-8")
    print(f"已生成 {OUTPUT}，截图已核对 {len(files)} 张，表格 {page.count('<table')} 张")


if __name__ == "__main__":
    main()
