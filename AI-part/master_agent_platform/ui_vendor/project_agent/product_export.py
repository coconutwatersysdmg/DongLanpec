# -*- coding: utf-8 -*-
"""
产品交接包导出：把「已确认的多产品结果」按产品切小 PDF + 写元数据，
交给后面的条件输入 Agent 用。

为什么需要这一层
----------------
条件输入 Agent 是按「一本产品小 PDF」工作的（见 condition_agent/INTERFACE.md），
它的接口只有 pdf_path，不连业务库。所以设计阶段、图号这些**产品属性**
必须在拆分时随文件一起交出去，否则那边只看到一本 PDF，什么都不知道。

产物（每条产品一个 PDF + 一个同名 JSON）

    <out_dir>/
      01_OST-E-1901_P3-6.pdf
      01_OST-E-1901_P3-6.json        ← 产品元数据（含设计阶段）
      02_OST-E-1903A-B_P7-10.pdf
      02_OST-E-1903A-B_P7-10.json
      project_meta.json              ← 项目级信息 + 产品清单索引

元数据文件名刻意与 PDF 同名（只换扩展名），条件输入侧扫目录时
「看到 PDF 就顺手读同名 JSON」，不需要额外约定目录结构。
"""
import json
import os
import re

# 文件名里不能出现的字符（和主项目的文件夹命名规则保持一致）
_BAD_CHARS = re.compile(r'[\\/:*?"<>|]')

# 本模块产出文件的命名：01_OST-E-1901_P3-6.pdf / .json。
# 清理旧批次时只认这个形状，目录里的别的文件一律不碰。
_SPLIT_FILE_RE = re.compile(r"^\d{2}_.+_P\d+-\d+\.(pdf|json)$", re.I)


def export_split(out_dir, project, products, source_pdf,
                 source_name=None, overwrite=True, project_path=None,
                 clean=True):
    """
    按产品切小 PDF 并写元数据。

    参数：
        out_dir      输出目录（不存在会自动建）
        project      项目级字段 dict
        products     产品级字段 dict 列表（必须带 _page_start/_page_end）
        source_pdf   原始 PDF 路径（用来切页）
        source_name  原始文件名；缺省取 source_pdf 的 basename
        overwrite    同名文件是否覆盖（False 时跳过已存在的）
        project_path 项目保存路径（只写进 project_meta.json，供落库用）
        clean        True 时清掉本目录里**这次没产出的旧批次文件**（见 clean_stale）

    返回：
        {"ok": int, "skipped": [{tag, reason}], "dir": out_dir,
         "items": [{index, tag, pdf, meta, pages}]}

    设计原则：**不抛异常**。导出失败不该让整个识别流程崩掉，
    调用方拿到 skipped 提示用户就行。
    """
    result = {"ok": 0, "skipped": [], "dir": out_dir, "items": [], "removed": []}
    if not source_pdf or not os.path.exists(source_pdf):
        result["skipped"].append({"tag": "", "reason": "源 PDF 不存在，无法切分"})
        return result

    try:
        os.makedirs(out_dir, exist_ok=True)
    except Exception as e:
        result["skipped"].append({"tag": "", "reason": "输出目录创建失败：%s" % e})
        return result

    try:
        import fitz
    except Exception as e:
        result["skipped"].append({"tag": "", "reason": "缺少 PyMuPDF：%s" % e})
        return result

    src_name = source_name or os.path.basename(source_pdf)
    total = len(products or [])

    try:
        src = fitz.open(source_pdf)
    except Exception as e:
        result["skipped"].append({"tag": "", "reason": "源 PDF 打不开：%s" % e})
        return result

    try:
        for i, prod in enumerate(products or [], 1):
            tag = (prod.get("设备位号") or "").strip()
            a, b = prod.get("_page_start"), prod.get("_page_end")
            if not a or not b:
                result["skipped"].append(
                    {"tag": tag or ("第 %d 台" % i), "reason": "没有页码范围，切不出来"})
                continue
            if a < 1 or b > src.page_count or a > b:
                result["skipped"].append(
                    {"tag": tag, "reason": "页码 %s-%s 越界（共 %d 页）"
                                           % (a, b, src.page_count)})
                continue

            stem = _file_stem(i, tag, a, b)
            pdf_path = os.path.join(out_dir, stem + ".pdf")
            meta_path = os.path.join(out_dir, stem + ".json")

            if not overwrite and os.path.exists(pdf_path) and os.path.exists(meta_path):
                result["skipped"].append({"tag": tag, "reason": "已存在，跳过"})
                continue

            try:
                piece = fitz.open()
                piece.insert_pdf(src, from_page=a - 1, to_page=b - 1)
                piece.save(pdf_path)
                piece.close()
            except Exception as e:
                result["skipped"].append({"tag": tag, "reason": "切页失败：%s" % e})
                continue

            meta = build_meta(prod, project, src_name, source_pdf, a, b, i, total)
            try:
                with open(meta_path, "w", encoding="utf-8") as f:
                    json.dump(meta, f, ensure_ascii=False, indent=2)
            except Exception as e:
                result["skipped"].append({"tag": tag, "reason": "元数据写入失败：%s" % e})
                continue

            result["ok"] += 1
            result["items"].append({
                "index": i, "tag": tag, "pdf": pdf_path,
                "meta": meta_path, "pages": "P%s-%s" % (a, b)})
    finally:
        src.close()

    # 项目级索引：让下游一次读完知道「这个项目有哪些产品」
    try:
        idx = {
            "项目名称": (project or {}).get("项目名称") or "",
            "项目编号": (project or {}).get("项目编号") or "",
            "业主名称": (project or {}).get("业主名称") or "",
            # 落库时项目文件夹建在这下面：{项目保存路径}\{业主名称}_{项目名称}\
            "项目保存路径": project_path or "",
            "源文件": src_name,
            "源文件路径": source_pdf,
            "产品数": result["ok"],
            "产品": [
                {"序号": it["index"], "设备位号": it["tag"],
                 "文件": os.path.basename(it["pdf"]),
                 "元数据": os.path.basename(it["meta"]),
                 "页码范围": it["pages"]}
                for it in result["items"]
            ],
        }
        with open(os.path.join(out_dir, "project_meta.json"), "w",
                  encoding="utf-8") as f:
            json.dump(idx, f, ensure_ascii=False, indent=2)
    except Exception:
        pass

    # 清掉上一批：产品数/顺序一变，序号前缀跟着变，同名覆盖不了，会残留
    if clean and not result["skipped"]:
        keep = set()
        for it in result["items"]:
            keep.add(os.path.basename(it["pdf"]))
            keep.add(os.path.basename(it["meta"]))
        keep.add("project_meta.json")
        result["removed"] = clean_stale(out_dir, keep)

    return result


def clean_stale(out_dir, keep_names):
    """
    删掉本目录里「符合导出命名规则、但这次没产出」的旧文件。

    为什么需要：同一个项目会反复导出。产品数或顺序一变（A/B 从合并改成拆开、
    中间删掉几台），文件名里的序号前缀就跟着变，**旧文件不会被同名覆盖**，
    于是目录里同时躺着两批。条件输入是按目录扫产品的，会把两批都扫出来，
    列表里就出现同一个位号两遍、甚至「1904A/B」和「1904A」「1904B」并存。

    安全边界：
      · 只删 `NN_位号_P起-止.pdf/.json` 这种形状的文件
      · 只删 keep_names 之外的（这次正在用的不动）
      · 调用方只在"本次全部导出成功"时才调，避免半途失败把旧数据删光
    """
    removed = []
    if not os.path.isdir(out_dir):
        return removed
    for fn in os.listdir(out_dir):
        if fn in keep_names or not _SPLIT_FILE_RE.match(fn):
            continue
        try:
            os.remove(os.path.join(out_dir, fn))
            removed.append(fn)
        except Exception:
            pass
    return removed


def build_meta(prod, project, src_name, src_path, a, b, index, total):
    """单个产品的元数据。字段名用中文，跟产品的字段口径一致，方便人看。"""
    return {
        "序号": index,
        "共几台产品": total,
        "设备位号": (prod.get("设备位号") or ""),
        "产品名称": (prod.get("产品名称") or ""),
        "产品类型": (prod.get("产品类型") or ""),
        "产品型式": (prod.get("产品型式") or ""),
        "产品型号": (prod.get("产品型号") or ""),
        "产品编号": (prod.get("产品编号") or ""),
        # ↓ 条件输入侧最关心的一个：方案设计不显示涂漆页签
        "设计阶段": (prod.get("设计阶段") or ""),
        "设计版次": (prod.get("设计版次") or ""),
        "图号前缀": (prod.get("图号前缀") or ""),
        "台数": int(prod.get("_qty") or 1),
        "页码范围": "P%s-%s" % (a, b),
        "页数": b - a + 1,
        "项目名称": (project or {}).get("项目名称") or "",
        "项目编号": (project or {}).get("项目编号") or "",
        "源文件": src_name,
        "源文件路径": src_path,
    }


def _file_stem(index, tag, a, b):
    """
    文件名：01_OST-E-1901_P3-6
    位号里的 / 要换掉（OST-E-1903A/B 不能直接做文件名）。
    """
    safe_tag = _BAD_CHARS.sub("-", tag) if tag else "未识别位号"
    return "%02d_%s_P%s-%s" % (index, safe_tag, a, b)
