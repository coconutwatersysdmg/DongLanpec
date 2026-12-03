"""临时验证：模拟四页 payload，检查照抄后的 _build_save_plan。"""
import sys
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE / "vendor" / "tube_agent"))

from db.production import ProductionRepository  # noqa: E402
from db.legacy_save_sql import (  # noqa: E402
    plate_form_image_path, tube_sheet_image_path,
)

# 正式程序落库路径：管板形式静态目录 + 首字母子目录 + 类型名；连接页正斜杠绝对路径。
SHEET_IMAGE = plate_form_image_path("a")
CONN_IMAGE = tube_sheet_image_path("强度焊接加贴胀管孔结构", "整体管板.png")

payload = {
    "product_id": "P001", "project_id": "J001", "product_type": "AEU",
    "sheet_form": {
        "parameters": {"R1": "12", "R2": "8"},
        "管板类型": "a", "image": SHEET_IMAGE,
        "rows": [["管板类型", "a型管板"], ["R1", "12"], ["R2", "8"]],
    },
    "tube_connection": {
        "parameters": {"壳程侧坡口深度 H": "5"},
        "方式": "强度焊接加贴胀管孔结构", "管板类型": "整体管板",
        "image": CONN_IMAGE,
        "rows": [["管板连接方式", "强度焊接加贴胀管孔结构"],
                 ["管板类型", "整体管板"], ["壳程侧坡口深度 H", "5"]],
    },
    "layout": {
        "parameters": {"折流/支持板外径": {"value": "1138", "unit": "mm"}},
        "components": {0: [(1.0, 2.0)], 7: [(3.0, 4.0)]},
        "screw_count": 4, "slide_installed": False,
        "input": {"LB_DN": "1200"},
        "result": {"centers": [(1, 2)],
                   "raw": {"TubesParam": [], "DNs": {"R": 1200}, "DLs": {"R": 1128}},
                   "总管孔数量": "114"},
        "quantity_rows": [{"idx": 1, "a": 3, "b": 3, "r": "6"}],
        "quantity_vertical": False,
    },
    "axial": {
        "parameters": {"折流板间距": "200"},
        "tube_rows": [{"参数名": "折流板间距", "参数值": "200", "单位": "mm"}],
        "component_rows": [{"序号": "1", "距前一个元件的距离/mm": "200",
                            "元件厚度/mm": "12", "元件类型": "U"}],
    },
}

repo = object.__new__(ProductionRepository)
plan = repo._build_save_plan(payload)
print("TOTAL STATEMENTS:", len(plan))

inserts = [(sql, p) for sql, p in plan if sql.startswith("INSERT")]
deletes = [sql for sql, _ in plan if sql.startswith("DELETE")]
print("INSERT count:", len(inserts), "DELETE count:", len(deletes))
print("DELETE TABLES:", sorted({sql.split()[2].strip("`") for sql in deletes}))


def has(sql_fragment, value_fragment=None):
    for sql, params in plan:
        if sql_fragment in sql:
            if value_fragment is None or value_fragment in str(params):
                return True
    return False


checks = [
    ("管板形式状态位=1", any(p[4] == "1" for s, p in plan
                            if "管板形式表" in s and s.startswith("INSERT"))),
    ("管板类型去掉型管板", any(p[2] == "a" for s, p in plan
                             if "管板形式表" in s and s.startswith("INSERT"))),
    ("坡口规范化成倒角", has("管板连接表", "壳程侧倒角深度 H")),
    ("管板连接状态位=1", any(p[6] == "1" for s, p in plan
                            if "管板连接表" in s and s.startswith("INSERT"))),
    ("折流板写入轴向元件表", has("布管元件信息表", "'U'")),
    ("吊环螺钉类型9", any(p[2] == "9" for s, p in plan
                        if "布管元件表" in s and s.startswith("INSERT"))),
    ("布管管口表存在", has("布管管口表")),
    ("结果表raw展开", has("布管结果表", "DNs")),
    ("结果表centers", has("布管结果表", "centers")),
    ("数量表_显示", has("布管数量表_显示")),
    ("管板形式路径=static/管板与壳体、管箱的连接/a/a.png",
     any(p[1] == SHEET_IMAGE for s, p in plan
         if "管板形式表" in s and s.startswith("INSERT"))),
    ("管板连接路径=static/连接方式/整体管板.png（正斜杠）",
     has("管板连接表", "/强度焊接加贴胀管孔结构/整体管板.png")),
]
for name, ok in checks:
    print(("PASS" if ok else "FAIL"), name)

failed = [name for name, ok in checks if not ok]
if failed:
    raise SystemExit("FAILED: " + ", ".join(failed))
print("ALL ASSERTIONS PASSED")
