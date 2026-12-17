"""python scripts/sync_amap_data.py --prefer-mcp --radius 3000 --max-communities 14"""
import argparse
import sys
from pathlib import Path

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from backend import data_store as ds
from backend.sync import sync, AmapError


def main(argv=None):
    parser = argparse.ArgumentParser(description="同步福州四仓空间数据，最多90个HTTP请求")
    parser.add_argument("--key",default=ds.env("AMAP_WEB_KEY"))
    parser.add_argument("--prefer-mcp",action=argparse.BooleanOptionalAction,default=True)
    parser.add_argument("--radius",type=int,default=3000)
    parser.add_argument("--max-communities",type=int,default=14)
    a = parser.parse_args(argv)
    if not 100<=a.radius<=50000 or not 1<=a.max_communities<=14:
        parser.error("半径须在100~50000米，单仓节点上限须在1~14")
    try:
        result = sync(a.key,a.prefer_mcp,a.radius,a.max_communities,lambda s:print(s,flush=True))
    except (AmapError,OSError,ValueError) as exc:
        print("同步失败：",exc,file=sys.stderr)
        return 1
    print(f"同步成功，共 {result['calls']} 次请求，{result['routes']} 条路线，跳过 {len(result['warnings'])} 条")
    print(ds.DATA/ds.LIVE, ds.DATA/ds.AUDIT, sep="\n")
    return 0


if __name__=="__main__":
    sys.exit(main())
