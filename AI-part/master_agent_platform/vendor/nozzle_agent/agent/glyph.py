# -*- coding: utf-8 -*-
"""读管口序号气泡里的那两三个字符（「4」「L6」「N1」这类）。

为什么不用现成 OCR
------------------
图纸上的序号是真文字被压成位图的：字高只有 12~14 px，tesseract / easyocr
在这个尺寸上要么读空、要么乱认；再加一圈圆环套着，直接喂进去只会得到噪声。
但可能出现的串很少（0~9、L0~L9、N0~N9），所以反过来做：**拿字体渲染模板去比**。

几处必须小心的地方（都是踩过的）
--------------------------------
1. 圆环要切干净。环在内半径 15~16 px，字迹最外只到 11 px，取 0.76×r 的同心
   圆掩膜正好落在两者之间的空白上；取 0.78 就会带进环的残弧，残弧和字连成
   一整块，后面怎么分都分不开。
2. 「L」的底横常和数字贴住（样张 L2/L4/L6 全这样），连通域分不开。所以除了
   「已分成两块」直接逐字认，还要**穷举竖切位置**，取「字母+数字」得分最高的
   切法。单字也进同一轮打分、只罚 0.03 分，避免把「1」劈成「L」+「1」。
3. 线宽不一样：图纸线条 1~2 px，系统字体笔画更粗。两边都拉伸到 24×32 再膨胀
   1 px 后比 IoU，才对得上。
4. 得分低于 MIN_SCORE 就返回空串——宁可让人填，也不要给个看着像的错值。
"""
from __future__ import annotations

import os

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

# 只列字重/字形差别够大的几种，再多只是拖慢速度
FONT_DIR = os.environ.get("WINDIR", "C:/Windows") + "/Fonts"
FONTS = ["times.ttf", "arial.ttf", "consola.ttf", "cour.ttf", "calibri.ttf",
         "georgia.ttf", "verdana.ttf", "tahoma.ttf"]
DIGITS = "0123456789"
PREFIX = "LNX"              # 样张里见过的前缀；换成别的项目在这里加

CANVAS = (24, 32)           # 归一化画布（宽, 高）
MASK_FRAC = 0.76            # 圈内取字半径 = 气泡半径 × 该系数
MIN_SCORE = 0.62            # 低于此值不返回结果
PAIR_PENALTY = 0.03         # 双字相对单字的小罚分
TIE_MARGIN = 0.03           # 分差在这个范围内算平手，交给孔洞数裁决

_tmpl: dict = {}
_holes: dict = {}


def _canvas(img: np.ndarray):
    ih, iw = img.shape
    if ih < 3 or iw < 2:
        return None
    out = cv2.resize(img.astype(np.float32), CANVAS, interpolation=cv2.INTER_AREA)
    b = (out > 0.35).astype(np.uint8)
    return cv2.dilate(b, np.ones((3, 3), np.uint8), iterations=1)


def _templates(ch: str):
    if ch in _tmpl:
        return _tmpl[ch]
    outs = []
    for f in FONTS:
        try:
            font = ImageFont.truetype(os.path.join(FONT_DIR, f), 64)
        except Exception:
            continue
        im = Image.new("L", (140, 100), 255)
        ImageDraw.Draw(im).text((15, 10), ch, font=font, fill=0)
        a = np.array(im)
        bw = (a < 150).astype(np.uint8)
        ys, xs = np.nonzero(bw)
        if len(ys) == 0:
            continue
        c = _canvas(bw[ys.min():ys.max() + 1, xs.min():xs.max() + 1])
        if c is not None:
            outs.append(c)
    _tmpl[ch] = outs
    return outs


def _iou(a, b) -> float:
    inter = np.logical_and(a, b).sum()
    union = np.logical_or(a, b).sum() or 1
    return float(inter / union)


def _best(ch: str, canvas) -> float:
    return max([_iou(canvas, t) for t in _templates(ch)] or [0.0])


def _hole_count(b: np.ndarray) -> int:
    """笔画围出的闭合白洞个数：8 是 2 个，0/6/9 是 1 个，2/3/5/7 是 0 个。

    圈里的字只有 12~14 px 高，缩到这个尺寸后形状糊得很像——样张里 ② 的「2」和
    「8」IoU 只差 0.002，纯比形状分不开，只能靠拓扑特征。孔洞数糊不掉。
    """
    cnts, hier = cv2.findContours(b.astype(np.uint8), cv2.RETR_CCOMP,
                                  cv2.CHAIN_APPROX_SIMPLE)
    if hier is None:
        return 0
    return int(sum(1 for h in hier[0] if h[3] != -1))


def _template_holes(ch: str) -> int:
    """字模板的孔洞数，取各字体的众数。

    个别字体有个性：Consolas 的「0」带斜杠，孔洞算出来是 2；取最大值会把
    整个「0」带偏，取众数才稳（其余七种字体都是 1）。
    """
    if ch in _holes:
        return _holes[ch]
    counts: dict = {}
    for f in FONTS:
        try:
            font = ImageFont.truetype(os.path.join(FONT_DIR, f), 64)
        except Exception:
            continue
        im = Image.new("L", (140, 100), 255)
        ImageDraw.Draw(im).text((15, 10), ch, font=font, fill=0)
        n = _hole_count((np.array(im) < 150).astype(np.uint8))
        counts[n] = counts.get(n, 0) + 1
    _holes[ch] = max(counts, key=lambda k: (counts[k], -k)) if counts else 0
    return _holes[ch]


def _holes_of(text: str) -> int:
    return sum(_template_holes(c) for c in text)


def ink(gray: np.ndarray):
    """圈内的字迹（圆环已切掉），返回裁到笔画外框的小图。"""
    h, w = gray.shape
    cy, cx = h / 2.0, w / 2.0
    r = min(h, w) / 2.0 * MASK_FRAC
    bw = (gray < 160).astype(np.uint8)
    yy, xx = np.mgrid[0:h, 0:w]
    bw = bw * (((xx - cx) ** 2 + (yy - cy) ** 2) <= r * r)
    ys, xs = np.nonzero(bw)
    if len(ys) < 8:
        return None
    return bw[ys.min():ys.max() + 1, xs.min():xs.max() + 1]


def read(gray: np.ndarray) -> tuple:
    """灰度小图 -> (label, score)。认不出时 label 为空串。"""
    sub = ink(gray)
    if sub is None:
        return "", 0.0
    _, ww = sub.shape

    cands = []
    single = _canvas(sub)
    if single is not None:
        for ch in DIGITS + PREFIX:
            cands.append((_best(ch, single), ch))

    for t in range(max(3, ww // 3), ww - 4):
        left, right = sub[:, :t], sub[:, t:]
        if left.sum() < 8 or right.sum() < 8:
            continue
        cl, cr = _canvas(left), _canvas(right)
        if cl is None or cr is None:
            continue
        ls = max((_best(ch, cl), ch) for ch in PREFIX)
        rs = max((_best(ch, cr), ch) for ch in DIGITS)
        cands.append(((ls[0] + rs[0]) / 2.0 - PAIR_PENALTY, ls[1] + rs[1]))

    if not cands:
        return "", 0.0
    cands.sort(reverse=True)
    score, text = cands[0]
    # 分咬得很近时用孔洞数破平手（「2」/「8」这类只差两个洞的）。只在平手区里
    # 挑，不动已明显领先的那个——否则给 '0' 扣分反而会把它压到 MIN_SCORE 以下。
    close = [(s, t) for s, t in cands if s >= score - TIE_MARGIN]
    if len(close) > 1:
        want = _hole_count(sub)
        exact = [(s, t) for s, t in close if _holes_of(t) == want]
        if exact:
            score, text = exact[0]
    if score < MIN_SCORE:
        return "", float(score)
    return text, float(score)


def read_image(pil) -> tuple:
    return read(np.array(pil.convert("L")))


if __name__ == "__main__":
    import sys

    if len(sys.argv) < 2:
        print("用法: python -m agent.glyph <气泡小图或目录>")
        raise SystemExit(1)
    import glob

    targets = (sorted(glob.glob(os.path.join(sys.argv[1], "*.png")))
               if os.path.isdir(sys.argv[1]) else [sys.argv[1]])
    for f in targets:
        label, score = read_image(Image.open(f))
        print(f"{os.path.basename(f):>16} -> {label or '?':>4}  {score:.3f}")
