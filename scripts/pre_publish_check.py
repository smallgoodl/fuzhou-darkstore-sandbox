"""只读巡检。跳过本机配置，不回显行内容、密钥、异常详情或命中片段。"""
import json
import os
from pathlib import Path
import re
import zlib

ROOT = Path(__file__).resolve().parents[1]
PRINT = "docs/V2_作品方案文档_形式B_打印版.html"
AUDIT = "data/amap_audit_log.json"
REQUIRED = {
    "Dockerfile": ("FROM ", "EXPOSE 7860", "uvicorn", "backend.app:app"),
    "requirements.txt": ("fastapi", "ortools", "numpy", "uvicorn", "httpx", "pydantic"),
    ".gitignore": (".env",),
    "README.md": ("榕仓智选",),
    PRINT: ("<!doctype html>", "<svg", "@media print", "window.print()", "</html>"),
    AUDIT: (),
    "data/fuzhou_demo_snapshot.json": ("demo_snapshot",),
    "docs/V2_作品方案文档_形式B.md": ("screenshots/",),
}
ASSIGN = re.compile(
    r"""(?x)(?<!\w)(?:AMAP_(?:WEB_KEY|JS_KEY|JS_SECURITY_CODE)|LLM_API_KEY)["']?"""
    r"""\s*(?:=|:)\s*(?:"([^"\n]*)"|'([^'\n]*)'|([^\s#,"';}]+))""", re.ASCII)
TOKEN = re.compile(r"(?i)(?:\bsk-[\w-]{12,}|[?&]key=[\w-]{12,}|\bbearer\s+[A-Za-z0-9_.-]{16,}|"
                   r"""\b(?:key|js_key|web_key|js_security_code|securityJsCode|llm_api_key|api_key)["']?\s*[:=]\s*["'][\w-]{16,})""")
AUDIT_TOKEN = re.compile(r"(?i)(?<![0-9a-f])[a-f0-9]{32}(?![0-9a-f])|"
                         r"""(?:^|[?&\s"'])(?:key|api_key|token|js_key|authorization|securityJsCode)["']?\s*[:=]\s*["']?(?!\*|null\b)[\w.-]+""")
SHOTS = ("01_command_center_ue", "02_pk_cannibalization", "03_hourly_staffing",
         "04_wulongjiang_blindspots", "05_ortools_cpsat", "06_light_presentation",
         "07_a4_investment_report", "08_live_amap_js_dark", "09_live_amap_mcp_audit",
         "10_live_amap_js_light")


def png_ok(blob):
    if not blob.startswith(b"\x89PNG\r\n\x1a\n"):
        return False
    pos, compressed = 8, bytearray()
    while pos+12 <= len(blob):
        end = pos+8+int.from_bytes(blob[pos:pos+4], "big")
        kind = blob[pos+4:pos+8]
        if end+4 > len(blob) or zlib.crc32(blob[pos+4:end]) != int.from_bytes(blob[end:end+4], "big"):
            return False
        if pos == 8 and (kind != b"IHDR" or end != 29 or
                         any(int.from_bytes(blob[k:k+4], "big")==0 for k in (16,20))):
            return False
        if kind == b"IDAT":
            compressed.extend(blob[pos+8:end])
        if kind == b"IEND":
            return bool(compressed and zlib.decompress(compressed)) and end+4 == len(blob)
        pos = end+4
    return False


def check(root=ROOT):
    problems, texts, images = [], {}, set()
    count = logs = 0
    def fail(msg):
        problems.append(msg)
    for folder, dirs, files in os.walk(root, onerror=lambda _: fail("存在不可遍历的目录")):
        dirs[:] = [d for d in dirs if d.lower() not in {".env", ".git", "__pycache__"}
                   and not (Path(folder)/d).is_symlink()]
        for name in files:
            if name.lower() in {".env", ".git"}:
                continue
            path = Path(folder)/name
            rel = path.relative_to(root).as_posix()
            if path.is_symlink():
                fail(f"{rel} 为链接，未扫描")
                continue
            try:
                blob = path.read_bytes()
                if rel.startswith("docs/screenshots/") and rel.lower().endswith(".png"):
                    if png_ok(blob):
                        images.add(rel[5:])
                    else:
                        fail(f"{rel} PNG 结构或校验码异常")
                    continue
                required = rel in REQUIRED
                if blob.startswith((b"\xff\xfe", b"\xfe\xff")):
                    text = blob.decode("utf-16")
                elif b"\0" in blob and not required and path.suffix.lower() != ".json":
                    continue
                else:
                    text = blob.decode("utf-8-sig")
                count += 1
                if required:
                    texts[rel] = text
                    if not text.strip() or not all(t in text for t in REQUIRED[rel]):
                        fail(f"{rel} 内容不完整")
                for n, line in enumerate(text.splitlines(),1):
                    if TOKEN.search(line) or any(any((v or "").strip() for v in m.groups())
                                                 for m in ASSIGN.finditer(line)):
                        fail(f"{rel} 第 {n} 行疑似明文凭据")
                if path.suffix.lower() == ".json":
                    obj = json.loads(text)
                    normalized = json.dumps(obj,ensure_ascii=False)
                    if TOKEN.search(normalized) or any(any((v or "").strip() for v in m.groups())
                                                       for m in ASSIGN.finditer(normalized)):
                        fail(f"{rel} JSON 解码后疑似明文凭据")
                    if rel == AUDIT:
                        if not isinstance(obj,list) or not obj:
                            fail("审计日志为空或结构异常")
                        else:
                            logs = len(obj)
                            for index,row in enumerate(obj,1):
                                if not isinstance(row,dict) or "params_masked" not in row or AUDIT_TOKEN.search(json.dumps(row,ensure_ascii=False)):
                                    fail(f"审计第 {index} 条字段异常或疑似未脱敏")
            except (OSError, ValueError, zlib.error):
                fail(f"{rel} 无法读取、解码或校验")
    for name in REQUIRED.keys()-texts.keys():
        fail(f"缺少可用文件 {name}")
    ignores = texts.get(".gitignore","").splitlines()
    if not any(line.strip() in {".env","/.env"} for line in ignores) or any(
            line.strip() in {"!.env","!/.env"} for line in ignores):
        fail(".gitignore 缺少有效的 .env 忽略规则")
    refs = set(re.findall(r'<img\b[^>]*\bsrc="([^"]+)"', texts.get(PRINT,"")))
    expected = {f"screenshots/{name}.png" for name in SHOTS}
    if not expected.issubset(images) or refs != images:
        fail("实拍截图缺失、损坏或与打印版引用不一致")
    print(f"发布前巡检 | 文本及 JSON {count} 份 | 审计 {logs} 条 | 完整截图 {len(images)} 张")
    for msg in problems:
        print("[风险]", msg)
    if problems:
        print(f"未通过，共 {len(problems)} 项，请修复后再发布。")
        return 1
    print("通过 | 发布文件齐全，扫描范围内疑似密钥泄露 0 项。未检查本机配置、图片内文字或 Git 历史。")
    return 0


if __name__ == "__main__":
    raise SystemExit(check())
