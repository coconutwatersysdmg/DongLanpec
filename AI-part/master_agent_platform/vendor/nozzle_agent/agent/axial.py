# -*- coding: utf-8 -*-
"""从主视图判「管口所属元件 / 轴向定位基准 / 轴向定位距离」。

规则（按项目给的口径，照抄）
----------------------------
换热器沿轴向分两段：左边**管箱圆筒**、右边**壳体圆筒**，中间常有一段锥形变径，
不属于任何一段。每个管口按它落在哪段、离那段的中点远近给三个值：

    落在管箱圆筒上 -> 管口所属元件 = 管箱圆筒
    落在壳体圆筒上 -> 管口所属元件 = 壳体圆筒
    位于该圆筒轴向中点（±3% 筒长）  -> 基准 = 左基准线，距离 = 居中
    在中点左边                      -> 基准 = 左基准线，距离 = 程序推荐
    在中点右边                      -> 基准 = 右基准线，距离 = 程序推荐

「居中」配左基准线不是笔误：居中意味着到两端一样远，基准取哪边都不影响尺寸，
按项目习惯统一写左边。偏左偏右则相反——离哪端近就从哪端量，这样下游标出来的
是一个小数（图纸上本来就是这么注的），所以距离那一列写「程序推荐」。

几何怎么来的（全是位图，只能量像素）
------------------------------------
主视图在 PDF 里是一整张位图（样张 1202×500），既没有文字层也没有矢量线，
所以只能当图片处理。真正要的量只有三样：两段圆筒的轴向范围、分界在哪、
每个管口落在哪个 x。

1. **切视图**：找图中间最宽的一条全白竖带，左边主视图、右边左视图。不切的话，
   左视图上的同一批序号气泡会被当成主视图的管口，一个代号量出两个 x。
2. **锥段**：Hough 找 20°~70° 的长斜线，两端就是两段圆筒的分界。样张全图只有
   这一条（95 px），没有干扰。
3. **圆筒顶壁**：找「右端贴着锥段起点」和「左端贴着锥段终点」的两条长横线，
   横线的 x 范围就是圆筒的轴向范围——封头是弧线，本来就不在横线上。
4. **封头与圆筒的环焊缝**：从顶壁外侧往里扫，第一个「壁线内侧 3~15 px 有连续
   墨迹」的位置就是封头弧线的终点。**这一步不能省**：样张左边那根"500"的尺寸
   界线与顶壁同一行、中间没有断口，直接取横线起点会把界线也算进圆筒，中点整体
   左移 60 px，① 就从"偏左"变成"居中"了——一个像素之差，结论反了。
5. **管口 x**：读主视图上的序号气泡（复用方位模块的圆圈检测 + 字模识别），
   气泡的 x 就当管口的轴向位置。侧向管口（L1~L6）的气泡画在一边、用引线指过去，
   气泡 x 与管口轴线最多差 30 px（样张 L3）——试过吸附到竖直点划中心线，但圆环
   左右两端本身就是两段竖墨迹、尺寸线也是，错吸的次数比救回来的多，索性不吸：
   30 px 相对于筒长只有 7%，而中点两侧的判断边界离实际管口都很远。

不猜的地方
----------
找不到锥段也找不到设备法兰、圆筒壁对不上、气泡读不出代号——一律留空并把代号
写进 `needs_review`，不拿"左基准线 + 程序推荐"把格子填满。空着下游会问人，
填错下游会直接进表，后者代价大得多。

已知边界
--------
- 斜向 45° 的管口按轴向位置算，只影响它离中点远近的判断，不影响元件归属；
- 两个圆筒直径相同时没有锥段，退化成找**伸出壁线之外、横跨轴线**的管板或设备
  法兰（折流板、分程隔板都比筒体内径小，伸不出去）。这条判据比锥段粗，`notes`
  里会写明让它复核；找不到就报错，不拿管箱内部随便一条竖线顶上；
- 管箱在左、壳体在右是图纸惯例；若某份图反过来，用管口功能里的「管程 / 壳程」
  投票纠正（见 `_orient`）。
"""
from __future__ import annotations

import math
import os
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Sequence, Tuple

import cv2
import numpy as np
from PIL import Image

from . import azimuth as az

COMPONENT_CHANNEL = "管箱圆筒"
COMPONENT_SHELL = "壳体圆筒"
COMPONENTS = (COMPONENT_CHANNEL, COMPONENT_SHELL)

DATUM_LEFT = "左基准线"
DATUM_RIGHT = "右基准线"
DATUMS = (DATUM_LEFT, DATUM_RIGHT)

DIST_CENTER = "居中"
DIST_AUTO = "程序推荐"
DISTANCES = (DIST_CENTER, DIST_AUTO)

# 距中点多近算"居中"：按筒长的比例，不按像素——图纸分辨率差一倍也不该改结论
CENTER_TOL = 0.03
# 顶壁至少要占图宽这么多，太短的当尺寸线处理
WALL_MIN_FRAC = 0.12
# 锥段的倾角范围（相对水平）。太陡是立管，太平是墙线
CONE_ANGLE = (20.0, 70.0)
# 封头弧线算"贴着壁线"的纵向范围：壁线内侧 3~15 px
HEAD_BAND = (3, 15)
# 弧线至少要连着这么多列才算封头。样张里尺寸箭头的竖头也有 4 列，
# 卡 3 会把"500"的界线端点当成焊缝，管箱整体左移 60 px
HEAD_MIN_COLS = 8
# 等径（无锥段）时，管板 / 设备法兰要伸出壁线之外这么多像素。
# 折流板、分程隔板都比筒体内径小，伸不出去——靠这一条把它们排掉
DIV_OVERHANG = 2
# 管板两面 / 配对法兰两面的双线间距
DIV_GAP = (2, 10)


@dataclass
class Cylinder:
    """一段圆筒的轴向范围。x 是像素，只在图纸坐标系里有意义。"""

    name: str
    x0: float
    x1: float
    y: float = 0.0          # 顶壁所在行，仅用于复核

    @property
    def center(self) -> float:
        return (self.x0 + self.x1) / 2.0

    @property
    def length(self) -> float:
        return max(1.0, self.x1 - self.x0)

    def verdict(self, x: float, tol: float = CENTER_TOL) -> Tuple[str, str, str, float]:
        """管口轴向位置 -> (side, 基准, 距离, 相对偏移)。

        side 只用于复核和着色：left / center / right。偏移按筒长归一化，
        换分辨率不用改阈值。
        """
        off = (x - self.center) / self.length
        if abs(off) <= tol:
            return "center", DATUM_LEFT, DIST_CENTER, off
        if off < 0:
            return "left", DATUM_LEFT, DIST_AUTO, off
        return "right", DATUM_RIGHT, DIST_AUTO, off

    def as_dict(self) -> dict:
        # 两个端点都转成 float 再舍入：焊缝检测返回的是 int，不转会出现
        # "x": [64, 200.0] 这种一半整数一半小数的样子
        return {"x": [round(float(self.x0), 1), round(float(self.x1), 1)],
                "center": round(self.center, 1),
                "length": round(self.length, 1)}


@dataclass
class NozzleAxial:
    """一个管口的轴向结论。"""

    code: str
    x: float
    component: str
    datum: str
    distance: str
    side: str = ""              # left / center / right，仅用于复核和着色
    offset: float = 0.0         # 相对筒长归一化的轴向偏移
    confidence: float = 0.0
    label_score: float = 0.0    # 气泡字模识别的得分

    def as_dict(self) -> dict:
        return {
            "代号": self.code,
            "x_px": round(self.x, 1),
            "管口所属元件": self.component,
            "轴向定位基准": self.datum,
            "轴向定位距离": self.distance,
            "side": self.side,
            "offset_ratio": round(self.offset, 3),
            "confidence": round(self.confidence, 2),
            "label_score": round(self.label_score, 2),
        }


@dataclass
class AxialResult:
    ok: bool = False
    page: int = 0
    image: Optional[Image.Image] = None
    axis_y: float = 0.0
    split_x: float = 0.0                            # 主视图 / 左视图的分界，复核图要用
    cone: Optional[Tuple[float, float]] = None      # 锥段的轴向起止
    divider: Optional[Tuple[float, float]] = None   # 实际用来分界的轴向范围
    divider_from: str = ""                          # cone / tube_sheet
    channel: Optional[Cylinder] = None
    shell: Optional[Cylinder] = None
    nozzles: Dict[str, NozzleAxial] = field(default_factory=dict)
    error: str = ""
    notes: List[str] = field(default_factory=list)
    needs_review: List[str] = field(default_factory=list)

    @property
    def count(self) -> int:
        return len(self.nozzles)

    def headline(self) -> str:
        if not self.ok:
            return "没判出轴向定位"
        return (f"主视图（第 {self.page} 页）：管箱圆筒 {self.channel.x0:.0f}~{self.channel.x1:.0f}px、"
                f"壳体圆筒 {self.shell.x0:.0f}~{self.shell.x1:.0f}px，定出 {self.count} 个管口的元件与基准")

    def by_code(self) -> Dict[str, Dict[str, str]]:
        """管口代号 -> 三个字段。跟 azimuth.by_code 一个形状，下游解码方式统一。"""
        return {code: {"管口所属元件": n.component,
                       "轴向定位基准": n.datum,
                       "轴向定位距离": n.distance}
                for code, n in self.nozzles.items()}

    def layout(self) -> dict:
        """写进 JSON 的那一节。"""
        return {
            "ok": True,
            "view": "主视图（沿轴向）：管箱圆筒在左、壳体圆筒在右，锥形变径段不属于任何一段",
            "source_page": self.page,
            "axis_y_px": round(self.axis_y, 1),
            "divider_px": ([round(v, 1) for v in self.divider] if self.divider else None),
            "divider_from": self.divider_from or None,
            "components": {c.name: c.as_dict() for c in (self.channel, self.shell) if c},
            "center_tolerance": CENTER_TOL,
            "nozzles": [n.as_dict() for n in self.nozzles.values()],
            "by_code": self.by_code(),
            "needs_review": list(self.needs_review),
            "notes": list(self.notes),
        }

    def as_dict(self) -> dict:
        return {
            "ok": self.ok,
            "page": self.page,
            "axis_y": round(self.axis_y, 1),
            "components": {c.name: c.as_dict() for c in (self.channel, self.shell) if c},
            "nozzles": {k: v.as_dict() for k, v in self.nozzles.items()},
            "error": self.error,
            "notes": self.notes,
            "needs_review": self.needs_review,
        }


# ---------------------------------------------------------------- 基础量测
def _split_views(bw: np.ndarray) -> float:
    """主视图与左视图的分界 x：取图中段最宽的一条全白竖带。

    一张图上并排放着两个视图，序号气泡两处都有。不切开的话同一个代号会量出
    两个完全不同的 x，先出现的那个还未必是主视图的。
    """
    h, w = bw.shape
    empty = bw.sum(axis=0) == 0
    runs, start = [], None
    for x in range(w + 1):
        blank = bool(empty[x]) if x < w else False
        if blank and start is None:
            start = x
        elif not blank and start is not None:
            runs.append((start, x - 1))
            start = None
    # 只在中间找：最左边是图框外留白，最右边是图框内留白，都不是两个视图之间
    inner = [r for r in runs if 0.25 * w < r[0] < 0.92 * w]
    if not inner:
        return float(w)
    a, b = max(inner, key=lambda r: r[1] - r[0])
    return (a + b) / 2.0


def _row_runs(row: np.ndarray, gap: int = 6, min_len: int = 10) -> List[Tuple[int, int]]:
    """一行里的连续墨迹段，顺带把 ≤gap 的小断口（点划线空档、被引线切断）接上。"""
    xs = np.nonzero(row)[0]
    if len(xs) == 0:
        return []
    segs, start, prev = [], int(xs[0]), int(xs[0])
    for x in xs[1:]:
        x = int(x)
        if x - prev > gap:
            segs.append((start, prev))
            start = x
        prev = x
    segs.append((start, prev))
    return [(a, b) for a, b in segs if b - a >= min_len]


def _hline_candidates(bw: np.ndarray) -> List[Tuple[int, int, int, int]]:
    """所有够长的横线：(y, x0, x1, 长度)。"""
    h, w = bw.shape
    need = WALL_MIN_FRAC * w
    out = []
    for y in range(h):
        for a, b in _row_runs(bw[y]):
            if b - a >= need:
                out.append((y, a, b, b - a))
    return out


def _find_axis_y(bw: np.ndarray, split: float) -> float:
    """主视图的轴线行：整行墨迹足够多、但又断成很多小段（点划线）。

    实线墙线一行只有一两段，点划线几十段——用"段数"区分很稳。
    """
    h = bw.shape[0]
    sub = bw[:, :int(split)]
    best, best_runs = 0.0, 0
    for y in range(h):
        dark = int(sub[y].sum())
        if dark < 0.2 * sub.shape[1]:
            continue
        runs = len(_row_runs(sub[y], gap=1, min_len=3))
        if runs > best_runs:
            best, best_runs = float(y), runs
    return best


def _find_cone(bw: np.ndarray) -> Optional[Tuple[float, float, float, float]]:
    """锥形变径段的顶斜线：(x左, y左, x右, y右)，x左 < x右。找不到返回 None。

    只认 20°~70° 的长斜线。样张全图只有这一条，所以"最长的那条"就够；
    真出现第二条（比如折流板的斜边）时，后面还有"两端要贴着横线"这一步兜着。
    """
    h, w = bw.shape
    min_len = max(24, int(w * 0.04))
    lines = cv2.HoughLinesP(bw * 255, 1, math.pi / 360, threshold=40,
                            minLineLength=min_len, maxLineGap=3)
    if lines is None:
        return None
    best = None
    for seg in np.asarray(lines).reshape(-1, 4):
        x1, y1, x2, y2 = [float(v) for v in seg]
        if x1 > x2:
            x1, y1, x2, y2 = x2, y2, x1, y1
        dx, dy = x2 - x1, y2 - y1
        if dx < 8:
            continue
        ang = abs(math.degrees(math.atan2(dy, dx)))
        if not (CONE_ANGLE[0] <= ang <= CONE_ANGLE[1]):
            continue
        length = math.hypot(dx, dy)
        if best is None or length > best[0]:
            best = (length, x1, y1, x2, y2)
    return best[1:] if best else None


def _weld_x(bw: np.ndarray, y: int, xa: int, xb: int, inward: int) -> int:
    """封头与圆筒的环焊缝：顶壁外侧往里的第一段"壁线内侧有墨迹"的列。

    为什么需要它：尺寸界线与顶壁共线且没有断口（样张"500"那根从 x=14 一直画到
    封头），直接取横线起点会把界线也算成圆筒。封头弧线一进入筒身就在壁线内侧
    3~15 px 处留下连续墨迹，界线没有——这是两者唯一的区别。

    inward=+1 从 xa 往右找（左端封头），-1 从 xb 往左找（右端封头）。
    找不到（弧线落在横线范围之外）时按原样返回，不硬调。
    """
    h = bw.shape[0]
    lo, hi = HEAD_BAND
    y0, y1 = max(0, y + lo), min(h, y + hi)
    if y1 <= y0:
        return xb if inward > 0 else xa

    def has(x: int) -> bool:
        return bool(bw[y0:y1, x].any())

    # 右端允许把搜索范围放到顶壁终点之外一点：右封头是往右鼓的，弧线整段都落在
    # 顶壁 x 范围以外，不往外探就永远找不到它，焊缝会被当成"没有"，反而取到筒内的
    # 尺寸线。左端则是界线把范围拉长了，不需要外探。
    pad = max(6, int(0.05 * (xb - xa)))
    far = min(int(bw.shape[1]) - 1, xb + pad)
    span = range(xa, xb + 1) if inward > 0 else range(far, xa - 1, -1)
    block: List[int] = []

    def flush() -> Optional[int]:
        if len(block) >= HEAD_MIN_COLS:
            return max(block) if inward > 0 else min(block)
        return None

    for x in span:
        if has(x):
            block.append(x)
            continue
        got = flush()
        if got is not None:
            return got
        block = []
    got = flush()
    if got is not None:
        return got
    # 弧线压根不在横线范围里（右封头常鼓在顶壁终点之外）：按原样返回，不硬调
    return xb if inward > 0 else xa


def _wall_mirror(hlines: List[Tuple[int, int, int, int]],
                 axis_y: float) -> Optional[Tuple[int, int, int, int]]:
    """上下成对的那两条圆筒壁线里最外侧的一对：(y_top, x0, x1, y_bot)。

    等径设备上没有锥段可以当锚点，得先把筒体的上下壁找出来。壁线关于轴线对称，
    成对找比"哪条横线最长"稳得多——尺寸线、折流板拉杆、点划轴线全是单边出现的，
    不会有对称的另一条。
    """
    best = None
    for c in hlines:
        if c[0] > axis_y - 6:
            continue
        mir = 2.0 * axis_y - c[0]
        mate = next((d for d in hlines if abs(d[0] - mir) <= 4.0), None)
        if mate is None:
            continue
        radius = axis_y - c[0]
        if best is None or radius > best[0]:
            best = (radius, c[0], c[1], c[2], mate[0])
    return best[1:] if best else None


def _divider_x(bw: np.ndarray, *, wall_y: float, y_bot: float,
               axis_y: float, split: float) -> Optional[float]:
    """等径（没有锥段）时的分界：管板或一对设备法兰，一条跨满筒高的竖线。

    三条判据，缺一不可，都来自"这零件多大"这个物理事实：

    1. **竖线要伸出壁线之外**。管板、设备法兰的外径比筒体大，画出来一定鼓出
       上下壁线；折流板的外径比筒体内径小，分程隔板更是只到一半。这一条就把
       筒内所有竖线排干净了——这是 `_flange_x` 当初出错的地方：样张上它抓到
       的是 x=146 那块管板，而壳程里比它高的折流板一个都过不了这一关。
    2. **竖线要横跨轴线**。整块板才横跨轴线；被管孔打断的线不会连续。
    3. **只看主视图 x < split**。左视图上的管口法兰也是"伸出壁线的双线"。

    管板两面、配对法兰的两面都是相距几像素的双线，取中点。
    """
    h = bw.shape[0]
    axis = int(round(axis_y))
    if not (0 <= axis < h):
        return None
    top, bot = int(round(wall_y)), int(round(y_bot))
    lo, hi = DIV_GAP

    span: Dict[int, int] = {}
    for x in range(int(min(split, bw.shape[1]))):
        col = bw[:, x]
        if not col[axis]:
            continue
        y0 = axis
        while y0 - 1 >= 0 and col[y0 - 1]:
            y0 -= 1
        y1 = axis
        while y1 + 1 < h and col[y1 + 1]:
            y1 += 1
        if y0 <= top - DIV_OVERHANG and y1 >= bot + DIV_OVERHANG:
            span[x] = y1 - y0 + 1

    best = None
    for x, hh in span.items():
        for d in range(lo, hi + 1):
            other = span.get(x + d)
            if other is None or abs(hh - other) > max(6, 0.25 * min(hh, other)):
                continue
            score = min(hh, other)
            if best is None or score > best[0]:
                best = (score, x + d / 2.0)
    return best[1] if best else None


# ---------------------------------------------------------------- 主流程
def analyze(pdf_path: str, *, page: Optional[int] = None,
            near: Optional[int] = None,
            azimuth: Optional[az.AzimuthResult] = None,
            codes: Optional[Sequence[str]] = None,
            functions: Optional[Dict[str, str]] = None) -> AxialResult:
    """主入口。

    page     : 图纸页（1 起）。不传就自动找
    near     : 管口表所在页（0 起），用来挑"最近的那张图"，多台设备装一份 PDF 时靠它
    azimuth  : 已经算过的方位结果，能省一次解码；页面与图直接复用
    codes    : 管口表里的代号清单。给了就只认这些代号，图上别的气泡一律不收
    functions: {管口代号: 管口功能}，只用来校验"管箱/壳体"有没有搞反
    """
    res = AxialResult()
    pil = None
    if azimuth is not None and azimuth.image is not None:
        pil, res.page = azimuth.image, azimuth.page
    else:
        pil, res.page = _load_image(pdf_path, page=page, near=near)

    if pil is None:
        res.error = "这份文件里没有管口主视图（整页都是表格，或图是分层的矢量图）"
        return res

    res.image = pil
    gray = cv2.cvtColor(np.array(pil), cv2.COLOR_RGB2GRAY)
    bw = (gray < 170).astype(np.uint8)
    split = _split_views(bw)
    res.axis_y = _find_axis_y(bw, split)
    res.split_x = split

    hlines = [c for c in _hline_candidates(bw) if c[2] < split]
    if not hlines:
        res.error = "主视图里没找到圆筒壁线（横线太短或图太小）"
        return res

    cone = _find_cone(bw)
    if cone and cone[2] > split:
        cone = None                    # 斜线落在了左视图上，不算
    if cone:
        res.cone = (cone[0], cone[2])
        res.divider = res.cone
        res.divider_from = "cone"
        left = next((c for c in hlines
                     if abs(c[0] - cone[1]) <= 6 and abs(c[2] - cone[0]) <= 16), None)
        right = next((c for c in hlines
                      if abs(c[0] - cone[3]) <= 6 and abs(c[1] - cone[2]) <= 16), None)
        if left is None or right is None:
            res.error = "找到锥段，但两侧的圆筒顶壁对不上（图纸可能只画了半剖）"
            return res
        lw = _weld_x(bw, left[0], left[1], left[2], +1)
        rw = _weld_x(bw, right[0], right[1], right[2], -1)
        res.channel = Cylinder(COMPONENT_CHANNEL, lw, cone[0], left[0])
        res.shell = Cylinder(COMPONENT_SHELL, cone[2], rw, right[0])
        divider_note = f"锥形变径段在 x={cone[0]:.0f}~{cone[2]:.0f}px，两侧圆筒从这里断开"
    else:
        pair = _wall_mirror(hlines, res.axis_y)
        if pair is None:
            res.error = ("既没找到锥形变径段，也没找到上下对称的一对圆筒壁线；"
                         "量不出筒体高度，分不清管箱与壳体")
            return res
        wall, wx0, wx1, y_bot = pair
        fx = _divider_x(bw, wall_y=float(wall), y_bot=float(y_bot),
                        axis_y=res.axis_y, split=split)
        if fx is None:
            res.error = ("这两个圆筒直径相同（图上没有锥段），该由管板或设备法兰分界，"
                         "但没找到伸出壁线之外、横跨轴线的那条竖线；分不清管箱与壳体")
            return res
        lw = _weld_x(bw, wall, wx0, wx1, +1)
        rw = _weld_x(bw, wall, wx0, wx1, -1)
        res.divider = (fx, fx)
        res.divider_from = "tube_sheet"
        res.channel = Cylinder(COMPONENT_CHANNEL, lw, fx, wall)
        res.shell = Cylinder(COMPONENT_SHELL, fx, rw, wall)
        divider_note = (f"两段等径、图上没有锥段，按管板/设备法兰 x={fx:.0f}px 分界"
                        "（这条判据比锥段粗，建议复核分界位置）")

    if res.channel.length < 20 or res.shell.length < 20:
        res.error = ("量出来的圆筒长度不合理（管箱 %.0fpx、壳体 %.0fpx），"
                     "顶壁可能选错了行" % (res.channel.length, res.shell.length))
        return res

    # 管口：主视图上的序号气泡
    bubbles = _main_view_bubbles(pil, gray, split)
    _assign(res, bubbles, functions, codes)

    res.ok = True
    res.notes = _collect_notes(res, divider_note)
    return res


def _load_image(pdf_path: str, *, page: Optional[int],
                near: Optional[int]) -> Tuple[Optional[Image.Image], int]:
    """取出图纸那一页的主视图位图。"""
    if not pdf_path or not os.path.isfile(pdf_path):
        return None, 0
    import pdfplumber

    try:
        with pdfplumber.open(pdf_path) as pdf:
            idx = (page - 1) if page else az.find_azimuth_page(pdf_path, near=near)
            if idx is None or idx < 0 or idx >= len(pdf.pages):
                return None, 0
            im = az._largest_image(pdf.pages[idx])
            if im is None:
                return None, 0
            return az._image_from_stream(im), idx + 1
    except Exception:
        return None, 0


def _main_view_bubbles(pil: Image.Image, gray: np.ndarray,
                       split: float) -> List[Tuple[str, float, float, float, float]]:
    """主视图里的序号气泡 -> [(代号, x, y, r, 识别得分)]，同一代号只留最可信的那个。"""
    try:
        from . import glyph
    except ImportError:
        return []
    best: Dict[str, Tuple[str, float, float, float, float]] = {}
    for x, y, r in az.find_bubbles(gray):
        if x >= split:                       # 左视图的标注，不管
            continue
        if az.solid_ratio(gray, x, y, r) > 0.55:
            continue
        crop = pil.crop((int(x - r), int(y - r), int(x + r), int(y + r)))
        try:
            label, score = glyph.read_image(crop)
        except Exception:
            continue
        if not label:
            continue
        if label not in best or score > best[label][4]:
            best[label] = (label, x, y, r, score)
    return list(best.values())


def _assign(res: AxialResult,
            bubbles: Sequence[Tuple[str, float, float, float, float]],
            functions: Optional[Dict[str, str]],
            codes: Optional[Sequence[str]]) -> None:
    """把气泡坐标折算成三个字段。

    归属按**分界**判，不按圆筒的横线范围判：封头鼓在顶壁范围之外，画在封头上的
    管口（样张 L5/L6 在右封头下方）x 比壳体顶壁的终点还大，按范围判会漏掉它们。
    分界两侧就两段元件，图纸上也只有这两个桶。
    """
    channel, shell = res.channel, res.shell
    gap0, gap1 = res.cone if res.cone else ((channel.x1 + shell.x0) / 2.0,) * 2
    wanted = {c.strip().upper(): c for c in (codes or [])}
    for label, x, _y, _r, score in bubbles:
        key = label.strip().upper()
        if wanted and key not in wanted:
            continue                       # 图上还有别的气泡（不是管口），别收进来
        code = wanted.get(key, label)
        x = float(x)
        if x < gap0:
            cyl = channel
        elif x > gap1:
            cyl = shell
        else:
            res.needs_review.append(code)   # 落在锥段上，两段都不算
            continue
        side, datum, distance, off = cyl.verdict(x)
        # 数字/字母各一档：单数字的气泡字号更清楚，Lx 两位更易糊
        conf = 0.85 if not any(ch.isalpha() for ch in code) else 0.70
        res.nozzles[code] = NozzleAxial(
            code=code, x=x, component=cyl.name, datum=datum, distance=distance,
            side=side, offset=off, confidence=conf, label_score=score)
    if codes:
        for c in codes:
            if c not in res.nozzles and c not in res.needs_review:
                res.needs_review.append(c)
    _orient(res, functions)


def _orient(res: AxialResult, functions: Optional[Dict[str, str]]) -> None:
    """校验"左边是管箱"。图纸反过来画时，用管口功能里的管程/壳程投票纠正。"""
    if not functions:
        return
    votes = {"管程->管箱": 0, "管程->壳体": 0, "壳程->管箱": 0, "壳程->壳体": 0}
    for code, hit in res.nozzles.items():
        fn = functions.get(code) or ""
        if "管程" in fn:
            votes["管程->管箱" if hit.component == COMPONENT_CHANNEL else "管程->壳体"] += 1
        elif "壳程" in fn:
            votes["壳程->管箱" if hit.component == COMPONENT_CHANNEL else "壳程->壳体"] += 1
    wrong = votes["管程->壳体"] + votes["壳程->管箱"]
    right = votes["管程->管箱"] + votes["壳程->壳体"]
    if wrong >= 2 and right == 0:
        res.channel, res.shell = res.shell, res.channel
        res.channel.name, res.shell.name = COMPONENT_CHANNEL, COMPONENT_SHELL
        for hit in res.nozzles.values():
            if hit.component == COMPONENT_CHANNEL:
                hit.component = COMPONENT_SHELL
            else:
                hit.component = COMPONENT_CHANNEL
            side, datum, distance, off = (res.channel if hit.component == COMPONENT_CHANNEL
                                          else res.shell).verdict(hit.x)
            hit.side, hit.datum, hit.distance, hit.offset = side, datum, distance, off
        res.notes.append("按管程/壳程管口的位置核对，这份图的管箱画在右边，已对调两段圆筒")


def _collect_notes(res: AxialResult, divider_note: str) -> List[str]:
    notes = [divider_note]
    if res.axis_y:
        notes.append(f"主视图轴线在第 {res.axis_y:.0f} 行")
    got = len(res.nozzles)
    if got:
        left = sum(1 for n in res.nozzles.values() if n.side == "left")
        center = sum(1 for n in res.nozzles.values() if n.side == "center")
        right = sum(1 for n in res.nozzles.values() if n.side == "right")
        notes.append(f"{got} 个管口已定位：中点左侧 {left}、居中 {center}、右侧 {right}"
                     f"（距中点 {CENTER_TOL:.0%} 筒长以内算居中）")
    if res.needs_review:
        notes.append("主视图上没找到这些代号的气泡（可能被遮挡或字号太小），"
                     "轴向定位留空待人工补：" + "、".join(res.needs_review))
    return notes


# ---------------------------------------------------------------- 复核图
def render_overlay(res: AxialResult, scale: float = 2.0,
                   split: Optional[float] = None) -> Optional[Image.Image]:
    """把量到的两段圆筒、中点、管口位置画回主视图。

    数字可以骗人，图不会：中点画出来落在哪儿、管口落在中点的哪一侧，一眼就能
    看出这条结论该不该信。
    """
    if res.image is None or not res.ok:
        return None
    base = res.image.convert("RGB").resize(
        (int(res.image.width * scale), int(res.image.height * scale)), Image.LANCZOS)
    arr = cv2.cvtColor(np.array(base), cv2.COLOR_RGB2BGR)

    colors = {COMPONENT_CHANNEL: (40, 120, 230), COMPONENT_SHELL: (60, 170, 60)}

    def px(v: float) -> int:
        return int(round(v * scale))

    for cyl in (res.channel, res.shell):
        if cyl is None:
            continue
        c = colors.get(cyl.name, (120, 120, 120))
        y = px(cyl.y)
        cv2.line(arr, (px(cyl.x0), y), (px(cyl.x1), y), c, 2)
        cv2.line(arr, (px(cyl.x0), y - px(10)), (px(cyl.x0), y + px(16)), c, 1)
        cv2.line(arr, (px(cyl.x1), y - px(10)), (px(cyl.x1), y + px(16)), c, 1)
        # 中点：竖直虚线拉通整个图，比写数字直观
        for yy in range(0, arr.shape[0], int(12 * scale)):
            cv2.line(arr, (px(cyl.center), yy), (px(cyl.center), yy + int(7 * scale)), c, 2)
        cv2.putText(arr, cyl.name, (px(cyl.x0) + 4, y - int(15 * scale)),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.5 * scale, c, 1, cv2.LINE_AA)

    if res.divider:
        label = "divider (cone)" if res.divider_from == "cone" else "divider (tubesheet)"
        cv2.putText(arr, label, (px(res.divider[0]), int(8 * scale)),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.45 * scale, (0, 140, 255), 1, cv2.LINE_AA)
        if res.divider_from != "cone":
            cv2.line(arr, (px(res.divider[0]), 0), (px(res.divider[0]), arr.shape[0]),
                     (0, 140, 255), 1)

    palette = {"left": (40, 40, 220), "center": (0, 160, 255), "right": (200, 90, 0)}
    for hit in res.nozzles.values():
        cv2.drawMarker(arr, (px(hit.x), px(res.axis_y)), palette.get(hit.side, (120, 120, 120)),
                       cv2.MARKER_TRIANGLE_UP, int(9 * scale), 2)
        cv2.putText(arr, hit.code, (px(hit.x) - int(4 * scale), px(res.axis_y) + int(22 * scale)),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.42 * scale, (30, 30, 30), 1, cv2.LINE_AA)

    cut = split if split is not None else res.split_x
    if cut:
        cv2.line(arr, (px(cut), 0), (px(cut), arr.shape[0]), (180, 180, 180), 1)
    return Image.fromarray(cv2.cvtColor(arr, cv2.COLOR_BGR2RGB))


if __name__ == "__main__":
    import json
    import sys

    if len(sys.argv) < 2:
        print("用法: python -m agent.axial <pdf> [页码]")
        raise SystemExit(1)
    pg = int(sys.argv[2]) if len(sys.argv) > 2 else None
    r = analyze(sys.argv[1], page=pg)
    print(r.headline())
    if r.error:
        print("错误:", r.error)
    for code, hit in r.nozzles.items():
        print(f"  {code:<3} x={hit.x:7.1f} {hit.component} / {hit.datum} / {hit.distance}"
              f"  (offset={hit.offset:+.2f})")
    for n in r.notes:
        print(" -", n)
    print(json.dumps(r.as_dict(), ensure_ascii=False, indent=2)[:600])
