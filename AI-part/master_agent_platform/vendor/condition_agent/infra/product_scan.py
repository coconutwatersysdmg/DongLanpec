# -*- coding: utf-8 -*-
"""
产品目录扫描：从"已拆分好的产品文件夹/小 PDF"里恢复产品清单。

背景
----
项目管理的流程里，用户上传整份项目文件后，会把里面每个产品的 PDF 页面拆出来，
存到各自的产品文件夹里。条件输入 Agent 进入时，不再重新读整份大 PDF，
而是直接扫这些"每个产品一本小 PDF"的产物，一个产品一个产品地处理。

文件名约定（来自 split_demo 实测）：
    01_OST-E-1901_P3-6.pdf       → 序号 01，位号 OST-E-1901，原页 P3-6
    02_OST-E-1903A-B_P7-10.pdf   → 位号 OST-E-1903A-B（A/B 双台共一本）

所以这里要能从文件名里同时抠出三样东西：
    1. 序号（01/02/...，排序用）
    2. 位号（OST-E-1901 / OST-E-1903A-B，挂到产品上）
    3. 页码（P3-6，溯源时提示"这是原大 PDF 的第几页"）

另外，项目管理 Agent 会在**同一目录写一个同名 .json**（产品元数据），
里面有设计阶段、图号、产品编号这些"文件里看不出来"的属性。
有就读进来（read_meta），没有就当作不知道——手放的 PDF 属于后者。
最典型用途：设计阶段=方案设计时，条件输入不显示「涂漆数据」页签。
"""
import os
import re

# 位号：OST 开头（或 OED 等其他前缀），后面跟 - 和字母数字，可能带 A/B 后缀
# 实测样本：OST-E-1901 / OST-E-1903A-B / OST-WC-1902
_TAG_IN_NAME = re.compile(r"(?:OST|OED|O)\s*[-_]\s*[A-Z]{1,3}\s*[-_]\s*\d{3,4}[A-Z/\-]*",
                          re.I)
_PAGE_IN_NAME = re.compile(r"[Pp]\s*(\d+)\s*(?:[-_~到]\s*(\d+))?", )

# 「OST-E-1904A/B」这种是两台设备共用一个位号
_AB_TAG_RE = re.compile(r"^(.*?)\s*([A-Z])\s*[/／]\s*([A-Z])\s*$")


def scan_products(root_dir):
    """
    扫描 root_dir 下所有产品小 PDF，返回产品清单。

    返回：
        [{
            "index": 1,               # 序号（从文件名前缀或排序得出）
            "tag": "OST-E-1901",      # 设备位号
            "name": "",               # 设备名称（本函数不读 PDF，先留空，打开时再补）
            "pdf_path": ".../01_OST-E-1901_P3-6.pdf",
            "page_range": "P3-6",     # 原大 PDF 的页码范围（提示用）
            "file": "01_OST-E-1901_P3-6.pdf",
            "design_stage": "",       # 设计阶段（来自同名 .json，没有则为空）
            ...                       # 其余元数据见 read_meta()
        }, ...]
    按序号升序。扫不到任何 PDF 返回空列表。
    """
    if not root_dir or not os.path.isdir(root_dir):
        return []

    pdfs = []
    for dirpath, _dirs, files in os.walk(root_dir):
        for fn in files:
            if fn.lower().endswith(".pdf"):
                pdfs.append(os.path.join(dirpath, fn))

    products = []
    for path in pdfs:
        fn = os.path.basename(path)
        tag = _extract_tag(fn)
        page_range = _extract_page_range(fn)
        # 项目管理 Agent 导出的同名元数据：设计阶段等产品属性都在里面
        meta = read_meta(path)
        p = {
            "index": _extract_index(fn),
            "tag": tag or (meta.get("设备位号") or ""),
            "name": meta.get("产品名称") or "",
            "pdf_path": path,
            "page_range": meta.get("页码范围") or page_range,
            "file": fn,
            "design_stage": meta.get("设计阶段") or "",
            "product_type": meta.get("产品类型") or "",
            "product_form": meta.get("产品型式") or "",
            "product_code": meta.get("产品编号") or "",
            "design_rev": meta.get("设计版次") or "",
            "drawing_no": meta.get("图号前缀") or "",
            "project_name": meta.get("项目名称") or "",
            "meta": meta,
        }
        products.append(p)

    # 去重：同一目录里可能残留上一批导出（见 _dedupe 的说明）
    products = _dedupe(products)

    # 按序号排，序号拿不到的按文件名排，保证顺序稳定
    products.sort(key=lambda p: (p["index"], p["file"]))
    # 重新编号，让 index 连续从 1 开始（避免文件名序号不连续时列表有空洞）
    for i, p in enumerate(products, 1):
        p["index"] = i
    return products


def _dedupe(products):
    """
    目录里可能同时存在两批导出产物，这里兜底去重。

    什么时候会有两批：项目管理侧反复导出，产品数/顺序变了以后序号前缀跟着变，
    旧文件不会被同名覆盖（`03_OST-E-1905` vs `04_OST-E-1905`）。
    不处理的话列表里会出现同一个位号两遍，甚至「1904A/B」和「1904A」「1904B」并存。

    规则两条：
      1. 合并位号（`X-1904A/B`）若已被拆成 A、B 两个产品，丢掉合并那份；
      2. 同一个位号有多份（不同批次），留文件最新的那份。
    """
    if len(products) < 2:
        return products

    # 1) 合并位号 vs 已拆开
    tags = {(p.get("tag") or "").strip() for p in products}
    kept = []
    for p in products:
        tag = (p.get("tag") or "").strip()
        m = _AB_TAG_RE.match(tag)
        if m:
            base = m.group(1)
            if (base + m.group(2)) in tags and (base + m.group(3)) in tags:
                continue          # 已经拆成两台，合并那份是旧批次
        kept.append(p)

    # 2) 同一位号多份 → 留最新的
    best = {}
    for p in kept:
        key = (p.get("tag") or "").strip() or p.get("file")
        cur = best.get(key)
        if cur is None or _mtime(p["pdf_path"]) > _mtime(cur["pdf_path"]):
            best[key] = p
    keep_ids = {id(v) for v in best.values()}
    return [p for p in kept if id(p) in keep_ids]


def _mtime(path):
    try:
        return os.path.getmtime(path)
    except Exception:
        return 0.0


def read_meta(pdf_path):
    """
    读与 PDF 同名的 .json 元数据（项目管理 Agent 导出的 product_meta）。

    约定：`01_OST-E-1901_P3-6.pdf` ↔ `01_OST-E-1901_P3-6.json`。
    没有这个文件（比如手放的 PDF）就返回空字典，调用方按"不知道"处理，
    绝不能因为缺元数据就报错——那是正常情况。
    """
    stem, _ext = os.path.splitext(pdf_path)
    for cand in (stem + ".json", stem + ".meta.json"):
        if not os.path.exists(cand):
            continue
        try:
            import io
            import json
            with io.open(cand, "r", encoding="utf-8") as f:
                data = json.load(f)
            if isinstance(data, dict):
                return data
        except Exception:
            # 元数据坏了也不该影响产品列表，当作没有
            return {}
    return {}


def _extract_index(fn):
    """从 '01_OST-E-1901_P3-6.pdf' 里取 1。取不到返回一个很大的数，排最后。"""
    m = re.match(r"^(\d{1,3})[_\-.]", fn)
    return int(m.group(1)) if m else 9999


def _extract_tag(fn):
    """从文件名抠位号。"""
    m = _TAG_IN_NAME.search(fn)
    if not m:
        return ""
    tag = m.group(0)
    # 去掉可能粘着的尾部分隔符
    tag = re.sub(r"[_\-.\s]+$", "", tag)
    return tag


def _extract_page_range(fn):
    """从 '01_OST-E-1901_P3-6.pdf' 取 'P3-6'。取不到返回空串。"""
    m = re.search(r"[Pp]\s*(\d+)\s*(?:[-_~到]\s*(\d+))?", fn)
    if not m:
        return ""
    a, b = m.group(1), m.group(2)
    return "P%s" % (a if not b else "%s-%s" % (a, b))


def scan_default():
    """用默认的产品目录（项目管理 Agent 的输出）扫描。"""
    import config
    root = getattr(config, "PRODUCT_DIR", None) or config.DEFAULT_PRODUCT_DIR
    return scan_products(root)


def match_tag(products, tag):
    """按位号挑一个产品。tag 为空返回 None。"""
    if not tag:
        return None
    for p in products:
        if p["tag"].lower() == tag.lower():
            return p
    return None
