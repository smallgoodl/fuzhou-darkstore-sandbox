"""重建演示基线，不消耗高德配额。"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from backend import data_store as ds
from backend.analytics import overlap_rate


def point(name, x, y, **kw):
    return dict(name=name, lng=x, lat=y, **kw)


def site(sid, name, x, y, address, segment, area, rent, capex, truck, note, km, minutes, ticket):
    return point(name, x, y, id="site_"+sid, address=address, positioning=segment,
                 area_sqm=area, rent_per_sqm_month=rent, capex_wan=capex, truck_access_score=truck,
                 truck_note=note, avg_ticket_yuan=ticket, source="user_scenario",
                 replenishment=dict(distance_m=km, duration_min=minutes, source="demo_estimate"))


sites = [
    site("jinshan", "仓山·金山浦上工业园非临街仓", 119.274, 26.040, "福州市仓山区金山工业集中区浦上园区",
         "成熟中产住宅密集型", 360, 58, 52, 92, "非临街园区，4.2m厢货装卸顺畅", 11400, 21, 56),
    site("baolong", "台江·工业路宝龙后街仓", 119.298, 26.062, "福州市台江区工业路宝龙万象后街园区",
         "高密度老城核心混合型", 320, 96, 68, 64, "主城拥堵，限行窗口短、装卸位紧张", 16200, 32, 62),
    site("dongerhuan", "晋安·东二环泰禾/晋安湖仓", 119.335, 26.092, "福州市晋安区东二环岳峰/晋安湖片区非临街底商园区",
         "新中产增量洼地型", 360, 66, 55, 86, "近快速路，4.2m货车夜间进出较顺", 21400, 34, 57),
    site("gaoxin", "闽侯·高新区浦上大桥西园区仓", 119.223, 26.035, "福州市闽侯县高新区高新大道浦上大桥西侧产业园",
         "低成本产业园+跨江隔断博弈型", 380, 42, 46, 96, "园区大院装卸方便，需核查乌龙江东岸时效", 13100, 23, 52)
]
hub = point("海峡农副产品物流中心（福州南通生鲜大仓）", 119.280, 25.963,
            address="福州市闽侯县南通镇海峡农副产品物流中心")
bridges = [point(n, x, y, peak_note=note) for n, x, y, note in [
    ("洪山桥", 119.248, 26.078, "上下桥匝道和非机动车等待"),
    ("金山大桥", 119.266, 26.062, "金山大道桥头汇流绕行"),
    ("尤溪洲大桥", 119.2875, 26.0494, "工业路方向高峰桥头排队"),
    ("解放大桥", 119.3132, 26.0471, "中洲岛两端路口慢行"),
    ("鼓山大桥", 119.354531, 26.036777, "桥头立交需核实慢行通行条件"),
    ("橘园洲大桥", 119.231, 26.051, "大学城通勤潮叠加"),
    ("浦上大桥", 119.231, 26.023, "高新大道及东岸接线需折返"),
    ("湾边大桥", 119.263, 25.992, "快速通道需核实非机动车通行"),
    ("螺洲大桥", 119.35, 25.984, "桥头引道长，慢行路径待核")
]]
rivers = [
    dict(id="minjiang", name="闽江", polyline=[[119.232,26.096], ds.xy(bridges[0]), [119.259,26.069],
         ds.xy(bridges[1]), [119.277,26.054], ds.xy(bridges[2]), [119.299,26.045],
         ds.xy(bridges[3]), [119.332,26.045], ds.xy(bridges[4]), [119.381,26.056]]),
    dict(id="wulongjiang", name="乌龙江", polyline=[[119.212,26.081], ds.xy(bridges[5]),
         [119.235,26.041], ds.xy(bridges[6]), [119.247,26.012], ds.xy(bridges[7]),
         [119.293,25.989], [119.321,25.979], ds.xy(bridges[8]), [119.371,25.993]])
]

# 原始日单权重按主板块折算品牌承接量。共享节点只折算一次，各仓引用同一需求。
ORDER_SCALE = {"J": .60, "B": .58, "D": .56, "G": .57}
nodes = [
    (1, "仓山万达广场商住区", 185, "J", 119.273854, 26.035858, "万达广场(福州仓山店)", "https://www.amap.com/place/B024F063AL"),
    (3, "仓山万达SOHO区", 134, "J", 119.275959, 26.038483, "仓山万达广场SOHO区(东北门)", "https://www.amap.com/place/B0FFK1WMT3"),
    (7, "远洋德呈乐堤港片区", 147, "J", 119.279601, 26.042039, "福州远洋德呈乐堤港地面停车场(出口)", "https://www.amap.com/place/B0GKVZ343E"),
    (8, "仓山万达爱琴海周边", 145, "J", 119.276992, 26.046708, "天悦会温泉酒店(福州仓山万达广场爱琴海购物广场店)", "https://www.amap.com/place/B0FFFXZCH1"),
    (118, "金山碧水·中庚城片区", 195, "J", 119.257372, 26.039893, "金山碧水(公交站)(福州市仓山区)地址路线导航-高德地图", "https://ditu.amap.com/place/BV10209274"),
    (119, "融侨水乡片区", 133, "J", 119.271097, 26.053393, "福州融侨水乡皇冠假日酒店", "https://ditu.amap.com/place/B024F05CED"),
    (107, "融侨外滩片区", 140, "JB", 119.280681, 26.049368, "寰映影城(福州融侨店)", "https://www.amap.com/place/B0HBBC7IDD"),
    (15, "融信西班牙", 168, "J", 119.282336, 26.032879, "融信·西班牙", "https://www.amap.com/place/B024F056EK"),
    (16, "江南水都中学片区", 149, "JB", 119.283734, 26.041368, "福州江南水都中学", "https://www.amap.com/place/B024F05O5F"),
    (10, "中天金海岸", 163, "JG", 119.242693, 26.036748, "中天金海岸(公交站)(福州市仓山区)地址路线导航-Amap", "https://www.amap.com/place/BV11169406"),
    (14, "新榕金城湾", 136, "JG", 119.241787, 26.048661, "新榕金城湾", "https://www.amap.com/place/B024F0XWXC"),
    (11, "金山橘园洲工业园", 136, "JG", 119.242064, 26.051564, "金山橘园洲工业园", "https://www.amap.com/place/B024F059EA"),
    (9, "融信宽域", 164, "JG", 119.245922, 26.054515, "融信宽域", "https://www.amap.com/place/B024F061I9"),
    (0, "融侨中心", 123, "JB", 119.27758, 26.059947, "融侨中心", "https://www.amap.com/place/B024F0ZTT9"),
    (128, "福建广播电视中心", 114, "JB", 119.287664, 26.054811, "福建广播电视中心", "https://ditu.amap.com/place/B024F05NMO"),
    (17, "融侨锦江", 157, "B", 119.26913, 26.068675, "融侨锦江", "https://www.amap.com/place/B024F04Y8U"),
    (121, "宝龙城市广场", 156, "B", 119.291555, 26.061551, "宝龙广场(福州台江店)", "https://ditu.amap.com/place/B024F04A3C"),
    (29, "万象九宜城", 139, "B", 119.290845, 26.064049, "天虹百货(万象九宜城店)", "https://www.amap.com/place/B0FFGZSJAA"),
    (30, "苏宁广场", 115, "B", 119.286901, 26.060649, "苏宁广场(福州市台江区)地址电话-Amap", "https://www.amap.com/place/B024F0ZWF4"),
    (122, "群升国际A区", 179, "B", 119.308166, 26.056442, "群升国际A区", "https://ditu.amap.com/place/B024F04WUL"),
    (37, "福州华侨中学片区", 87, "B", 119.294807, 26.056102, "福建省福州华侨中学", "https://www.amap.com/place/B024F01DPF"),
    (43, "三坊七巷吉庇巷", 93, "B", 119.298746, 26.080355, "三坊七巷-吉庇巷", "https://www.amap.com/place/B0FFGXSJCM"),
    (44, "茶亭国际", 135, "B", 119.305397, 26.068391, "茶亭国际", "https://www.amap.com/place/B024F0VIA2"),
    (47, "福州大饭店片区", 108, "B", 119.304157, 26.073659, "福州大饭店", "https://www.amap.com/place/B024F00D49"),
    (115, "黎明片区", 103, "B", 119.283075, 26.072875, "福建海峡银行(福州黎明支行)", "https://www.amap.com/place/B024F0U6RI"),
    (33, "阳光城", 125, "BD", 119.312943, 26.082313, "阳光城", "https://www.amap.com/place/B024F0TUSZ"),
    (114, "福建海峡银行鼓楼支行片区", 98, "BD", 119.310666, 26.075113, "福建海峡银行(福州鼓楼支行)", "https://www.amap.com/place/B0FFK5MY2U"),
    (70, "福州则徐中学片区", 90, "D", 119.324458, 26.073825, "福建省福州则徐中学", "https://www.amap.com/place/B024F03B0D"),
    (55, "东二环泰禾广场东区", 193, "D", 119.339434, 26.090047, "泰禾广场东区", "https://www.amap.com/place/B0FFKU0OAV"),
    (125, "泰禾新天18号楼", 156, "D", 119.334742, 26.091202, "东二环泰禾城市广场(二期)新天18号楼", "https://ditu.amap.com/place/B0FFJ3DO9F"),
    (57, "保利香槟国际", 201, "D", 119.334315, 26.095067, "保利香槟国际", "https://www.amap.com/place/B024F0U5WC"),
    (68, "世纪城", 195, "D", 119.326044, 26.087006, "世纪城(东门)", "https://www.amap.com/place/B024F037N1"),
    (54, "泰禾凯宾斯基商务区", 143, "D", 119.332884, 26.092594, "泰禾凯宾斯基酒店", "https://www.amap.com/place/B0FFG9S5US"),
    (63, "晋安区政府片区", 145, "D", 119.328591, 26.081963, "福州市晋安区人民政府", "https://www.amap.com/place/B024F0052C"),
    (66, "晋安湖公园周边", 182, "D", 119.344105, 26.085111, "晋安湖公园(福州市晋安区)地址路线导航-Amap", "https://www.amap.com/place/B0FFLKISQN"),
    (67, "岳峰镇片区", 197, "D", 119.340337, 26.096416, "岳峰镇", "https://www.amap.com/place/B0FFKYRH62"),
    (69, "福州第十中学片区", 95, "D", 119.328989, 26.089446, "福建省福州第十中学(建设中)(福州市晋安区)地址路线导航-Amap", "https://www.amap.com/place/B024F05EP8"),
    (50, "国一大厦", 134, "D", 119.326514, 26.079193, "同君福大酒楼(国一大厦店)", "https://www.amap.com/place/B024F04Y0L"),
    (127, "福州电视中心", 129, "D", 119.336959, 26.065023, "福州电视中心", "https://ditu.amap.com/place/B024F01C7C"),
    (31, "福州广场", 116, "D", 119.308584, 26.097433, "福州广场(福州市鼓楼区)地址路线导航-Amap", "https://www.amap.com/place/B024F003CA"),
    (71, "海西高新技术产业园创新园片区", 170, "G", 119.210858, 26.039777, "闽航游泳健身游泳馆(创新园店)", "https://www.amap.com/place/B0FFGB475V"),
    (72, "福建师范大学旗山校区", 171, "G", 119.210399, 26.027911, "福建师范大学(旗山校区)", "https://www.amap.com/place/B024F055FS"),
    (74, "福建师大文旅与公管学院", 90, "G", 119.214112, 26.021589, "福建师范大学旗山校区文化旅游与公共管理学院", "https://www.amap.com/place/B024F05NF0"),
    (76, "福州大学旗山校区", 179, "G", 119.196135, 26.056756, "福州大学(旗山校区)", "https://amap.com/place/B024F05T6I"),
    (131, "正荣财富中心", 149, "G", 119.218236, 26.017647, "正荣·财富中心", "https://ditu.amap.com/place/B024F0YI9H"),
    (85, "群升片区", 183, "G", 119.221453, 26.014152, "福四爷北京烤鸭(群升店)", "https://www.amap.com/place/B0HK6A4RWM"),
    (86, "博仕后家园", 169, "G", 119.206959, 26.051517, "博仕后家园", "https://www.amap.com/place/B024F059AN"),
    (91, "中海凯骊酒店商务片区", 154, "G", 119.217197, 26.050087, "福州中海凯骊酒店", "https://www.amap.com/place/B0H35U500X"),
    (73, "福建师大旗山东北门生活区", 114, "G", 119.208748, 26.037842, "福建师范大学旗山校区(东北1门)", "https://www.amap.com/place/B0M6CHTZX6"),
    (77, "福州大学旗山南门生活区", 114, "G", 119.198973, 26.049846, "福州大学旗山校区(南门)", "https://www.amap.com/place/B024F05EZM"),
    (13, "桔园洲地铁站片区", 105, "G", 119.242783, 26.046869, "桔园洲(地铁站)", "https://www.amap.com/place/BV10210915"),
]
communities, routes = [], []
for i, name, orders, areas, x, y, ref, link in nodes:
    c = point(name,x,y,id=f"c{i:03}",daily_orders=round(orders*ORDER_SCALE[areas[0]]),
              reference_poi=ref,source_url=link,
              demand_source="scenario_assumption")
    communities.append(c)
    for a in areas:
        s = sites["JBDG".index(a)]
        args = (1.13 + i%6*.04, "直达顺畅", None, 0)
        if a=="G" and i in (10,14,11,9,13):
            args = (1.72+i%4*.05,"跨乌龙江·浦上大桥",bridges[6],9)
        elif (a=="J" and i==128) or (a=="B" and i in (107,16)):
            args = (1.68,"跨闽江·尤溪洲大桥",bridges[2],6 if i==107 else 3)
        elif a=="J" and i==0:
            args = (1.74,"跨闽江·金山大桥",bridges[1],5)
        elif (a=="D" and i==127) or (a=="B" and i==17):
            args = (1.72,"主干道高架绕行",None,5)
        routes.append(ds.estimate(s,c,*args))

existing = [point("存量仓·金山南",119.26,26.011),point("存量仓·鼓楼",119.293,26.09),
            point("存量仓·鼓山",119.387,26.087)]
# 成熟片区按重叠区高替代情景估算。仅设置已有 UE 输入，保留滑块覆盖与账面切换。
for s in sites:
    if s["id"] in ("site_jinshan","site_baolong"):
        s["cannibalization_deduction_pct"] = 100 * overlap_rate(s, existing) * .95
competitors = [point(n+"（模拟参考点）",x,y) for n,x,y in [
    ("朴朴超市",119.269,26.037),("永辉生活",119.266,26.041),("小象超市",119.256,26.042),
    ("金山菜市场",119.261,26.048),("永辉绿标店",119.276,26.038),("朴朴超市",119.291,26.059),
    ("永辉生活",119.303,26.065),("小象超市",119.298,26.071),("台江菜市场",119.308,26.06),
    ("永辉超市",119.284,26.061),("永辉生活",119.339,26.094),("晋安菜市场",119.351,26.091),
    ("高新区菜市场",119.211,26.024)]]
if __name__=="__main__":
    ds.save(ds.DEMO,dict(data_mode="demo_snapshot",crs="GCJ-02",
        geometry_source="simplified_reference",order_unit="单/日",
        provenance=("候选仓和总仓按指定坐标。公开高德地点仅为片区锚点，河道、桥位和路线均为示意。"
                    "社区日单为本品牌前置仓预计可承接的日均有效订单，已折算即时零售渗透率与多平台份额，尚未扣老仓分流。"
                    "净增量基准按老仓 3 km 覆盖重叠率的 95%（金山、宝龙）或 50%（东二环、高新）估算分流率。"
                    "仓内固定成本默认 72,000 元/月，含店长、仓管、理货和生鲜分拣底薪、冷库冷链电费、设备折旧摊销及杂费，租金和干线另计。"
                    "需求、成本、竞品与老仓均为演示假设，未经企业流水验证。"),
        sites=sites,hub=hub,bridges=bridges,rivers=rivers,communities=communities,routes=routes,
        existing_brand_stores=existing,competitors=competitors,
        weather=dict(weather="多云",temperature=27,windpower="3",extreme_warning=False,source="demo_snapshot")))
