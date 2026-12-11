# -*- coding: utf-8 -*-
"""
将界面参数映射为 core_calculation.compute_centers 入参，并输出与现有布管下游兼容的结果。
本地分程 Cat：1/2/4a~4c/6a~6b/8a~8d/10a~10b/12a~12b
（界面标识可为 1、2.1、4.1、8a.1 等）。
"""
from __future__ import annotations

import re
from typing import Any, Dict, Iterable, Mapping, Optional, Sequence, Tuple, Union

from .core_calculation import compute_centers

# 产品侧启用的本地分程基类（不含 12c）
LOCAL_TUBE_PASS_CATS = frozenset(
    {
        "1",
        "2",
        "4a",
        "4b",
        "4c",
        "6a",
        "6b",
        "8a",
        "8b",
        "8c",
        "8d",
        "10a",
        "10b",
        "12a",
        "12b",
    }
)

# 界面分程形式 UserRole → 算法 Cat（1~6，已与产品确认）
_UI_TUBE_PASS_TO_CAT = {
    "1": "1",
    "1.1": "1",  # 旧库兼容
    "2": "2",
    "2.1": "2",
    "4.1": "4a",
    "4.2": "4b",
    "4.3": "4c",
    "6.1": "6a",
    "6.2": "6b",
}

# 界面参数标识：图片名去扩展名，如 8a.1 / 10b.2
_LOCAL_CAT_VARIANT_RE = re.compile(
    r"^(\d+[a-d])(?:\.(\d+))?$", re.IGNORECASE
)


def normalize_local_tube_pass_cat(cat: Any) -> str:
    """
    界面标识 → 计算用基类 Cat。
    - 1 / 1.1 / 2.1 / 4.1 / 4.2 / 4.3 / 6.1 / 6.2 → 1/2/4a/4b/4c/6a/6b
    - 8a.1 / 8a.2 → 8a；已是 8a / 4a 等则原样（小写）
    """
    if cat is None:
        return ""
    text = str(cat).strip()
    if not text:
        return ""
    mapped = _UI_TUBE_PASS_TO_CAT.get(text)
    if mapped is not None:
        return mapped
    m = _LOCAL_CAT_VARIANT_RE.match(text)
    if m:
        return m.group(1).lower()
    low = text.lower()
    if low in LOCAL_TUBE_PASS_CATS:
        return low
    return text


# 各 Cat 实际用到的隔条定位参数（与 main_gui / 甲方显隐要求一致，不含 12c）
_CAT_USES_WX0 = frozenset({"8a", "8b", "10a", "12a"})
_CAT_USES_WX1 = frozenset({"12a"})
_CAT_USES_WY0 = frozenset(
    {
        "4a",
        "4c",
        "6a",
        "6b",
        "8a",
        "8b",
        "8c",
        "8d",
        "10a",
        "10b",
        "12a",
        "12b",
    }
)
_CAT_USES_WY1 = frozenset({"8c", "10b", "12b"})
_CAT_USES_WY2 = frozenset({"12b"})

# 左侧参数表参数名（与产品库一致）
PARAM_W = "隔条位置尺寸 W"  # 对应算法 Wy0
PARAM_WY1 = "竖直隔条位置尺寸 Wy1"
PARAM_WY2 = "竖直隔条位置尺寸 Wy2"
PARAM_WX0 = "水平隔条位置尺寸 Wx0"
PARAM_WX1 = "水平隔条位置尺寸 Wx1"

# 供界面按 Cat 显隐：参数名 → 需要显示该行的 Cat 集合
DIVIDER_EXTRA_PARAM_CATS = {
    PARAM_WX0: _CAT_USES_WX0,
    PARAM_WX1: _CAT_USES_WX1,
    PARAM_WY1: _CAT_USES_WY1,
    PARAM_WY2: _CAT_USES_WY2,
}

# Arr=换热管排列形式（需求：30/45/60/90）；正三角形=30、转角正三角形=60
_ARR_TEXT_TO_DEG = {
    "正三角形": 30,
    "转角正三角形": 60,
    "正方形": 90,
    "转角正方形": 45,
}

_CUT_TEXT_TO_CODE = {
    "水平上下": "HUD",
    "垂直左右": "VSR",
}

_LAYOUT_TEXT_TO_CODE = {
    "对中": "C",
    "跨中": "S",
}

_LAYOUT_TEXT_TO_LB = {
    "对中": "0",
    "跨中": "1",
    "任意": "2",
}


def resolve_layout_code(layout_text: Any) -> Tuple[str, str]:
    """
    界面「换热管布置方式」→ (Layout 算法码, LB_IsRangeCenter)。
    「任意」时 Layout 为占位符 A，由 run_local_tube_layout 自动在 C/S 间择优。
    """
    text = str(layout_text or "对中").strip()
    lb_code = _LAYOUT_TEXT_TO_LB.get(text, "0")
    if text == "任意":
        return "A", lb_code
    layout = _LAYOUT_TEXT_TO_CODE.get(text, "C")
    if text not in _LAYOUT_TEXT_TO_CODE and text != "任意":
        print(f"[tube_pass] 未知换热管布置方式「{text}」，默认对中(C)")
    return layout, lb_code


def is_local_tube_pass_cat(cat: Any) -> bool:
    if cat is None:
        return False
    return normalize_local_tube_pass_cat(cat) in LOCAL_TUBE_PASS_CATS


def _to_float(value: Any, default: float = 0.0) -> float:
    if value is None:
        return default
    text = str(value).strip()
    if text == "" or text == "程序推荐":
        return default
    try:
        return float(text)
    except (TypeError, ValueError):
        return default


def _params_from_dataframe_rows(rows: Union[Mapping, Iterable]) -> Dict[str, str]:
    """left_data_pd（DataFrame 或 list[dict]）→ {参数名: 参数值}。"""
    out: Dict[str, str] = {}
    if rows is None:
        return out
    # pandas DataFrame
    if hasattr(rows, "iterrows"):
        for _, row in rows.iterrows():
            name = str(row.get("参数名", "")).strip()
            if not name:
                continue
            out[name] = "" if row.get("参数值") is None else str(row.get("参数值")).strip()
        return out
    # list / iterable of dict
    for rec in rows:
        if not isinstance(rec, Mapping):
            continue
        name = str(rec.get("参数名", "")).strip()
        if not name:
            continue
        out[name] = "" if rec.get("参数值") is None else str(rec.get("参数值")).strip()
    return out


def _dim_or_fallback(raw: Any, needed: bool, fallback: float) -> float:
    """该 Cat 不需要则 0；需要则优先用户值，否则用兜底保证算法可跑。"""
    if not needed:
        return 0.0
    val = _to_float(raw, 0.0)
    return val if val > 0 else fallback


def _resolve_divider_dims(
    cat: str, D: float, param_map: Mapping[str, str]
) -> Dict[str, float]:
    """
    从左侧参数读取隔条定位尺寸。
    - 隔条位置尺寸 W → Wy0
    - 竖直隔条位置尺寸 Wy1 / Wy2、水平隔条位置尺寸 Wx0 / Wx1 → 对应维
    未填或 ≤0 时按限定圆比例兜底（无推荐表）。
    """
    base = max(float(D) * 0.15, 1.0)
    wy0 = _dim_or_fallback(
        param_map.get(PARAM_W), cat in _CAT_USES_WY0, base
    )
    wy1 = _dim_or_fallback(
        param_map.get(PARAM_WY1),
        cat in _CAT_USES_WY1,
        (wy0 * 1.75) if wy0 > 0 else (base * 1.75),
    )
    wy2 = _dim_or_fallback(
        param_map.get(PARAM_WY2),
        cat in _CAT_USES_WY2,
        (wy0 * 2.5) if wy0 > 0 else (base * 2.5),
    )
    wx0 = _dim_or_fallback(
        param_map.get(PARAM_WX0), cat in _CAT_USES_WX0, base
    )
    wx1 = _dim_or_fallback(
        param_map.get(PARAM_WX1),
        cat in _CAT_USES_WX1,
        (wx0 * 2.0) if wx0 > 0 else (base * 2.0),
    )
    return {
        "Wy0": wy0,
        "Wy1": wy1,
        "Wy2": wy2,
        "Wx0": wx0,
        "Wx1": wx1,
    }


def build_compute_kwargs(
    cat: str,
    param_map: Mapping[str, str],
    *,
    D: Optional[float] = None,
    d: Optional[float] = None,
    layout_override: Optional[str] = None,
) -> Dict[str, Any]:
    """从参数名字典构造 compute_centers 关键字参数。"""
    cat = normalize_local_tube_pass_cat(cat)
    if D is None:
        D = _to_float(param_map.get("布管限定圆 DL"), 0.0)
    if d is None:
        d = _to_float(param_map.get("换热管外径 do"), 0.0)
    S = _to_float(param_map.get("换热管中心距 S"), 0.0)
    Snv = _to_float(param_map.get("分程隔板两侧相邻管中心距（竖直）"), 0.0)
    Snh = _to_float(param_map.get("分程隔板两侧相邻管中心距（水平）"), 0.0)
    if Snv <= 0 and S > 0:
        Snv = S
    if Snh <= 0 and S > 0:
        Snh = S

    layout_text = str(param_map.get("换热管布置方式", "对中")).strip()
    if layout_override is not None:
        Layout = layout_override
        lb_is_range_center = _LAYOUT_TEXT_TO_LB.get(layout_text, "0")
    else:
        Layout, lb_is_range_center = resolve_layout_code(layout_text)

    arr_text = param_map.get("换热管排列方式", "正三角形")
    Arr = _ARR_TEXT_TO_DEG.get(arr_text, 30)

    cut_text = param_map.get("折流板切口方向", "垂直左右")
    Cut = _CUT_TEXT_TO_CODE.get(cut_text, "VSR")

    dims = _resolve_divider_dims(cat, float(D), param_map)

    return {
        "Cat": cat,
        "D": float(D),
        "Snv": float(Snv),
        "Snh": float(Snh),
        "Wx0": dims["Wx0"],
        "Wx1": dims["Wx1"],
        "Wy0": dims["Wy0"],
        "Wy1": dims["Wy1"],
        "Wy2": dims["Wy2"],
        "S": float(S),
        "d": float(d),
        "Layout": Layout,
        "Arr": int(Arr),
        "Cut": Cut,
        "layout_text": layout_text,
        "LB_IsRangeCenter": lb_is_range_center,
    }


def build_divider_sn_corrections(
    raw_calc: Mapping[str, Any], compute_kwargs: Mapping[str, Any]
) -> Dict[str, Any]:
    """
    与 tube_pass/main_gui 宽度/高度校验完全一致：
      WXA = 0.5*Snh + ColAmax  → 修正 Wx0
      WXB = 0.5*Snh + ColCmax  → 修正 Wx1
      WYA = 0.5*Snv + RowAmax  → 修正 Wy0（隔条位置尺寸 W）
      WYB = 0.5*Snv + RowBmax  → 修正 Wy1
      WYC = 0.5*Snv + RowCmax  → 修正 Wy2
    差值 > 1e-4 时记入 tip，并给出需回写的参数表项。
    """
    raw = raw_calc or {}

    def _f(key, default=0.0):
        try:
            return float(compute_kwargs.get(key) or default)
        except (TypeError, ValueError):
            return float(default)

    snv = _f("Snv")
    snh = _f("Snh")
    half_snv = 0.5 * snv
    half_snh = 0.5 * snh
    wy0, wy1, wy2 = _f("Wy0"), _f("Wy1"), _f("Wy2")
    wx0, wx1 = _f("Wx0"), _f("Wx1")

    tips: list = []
    writebacks: list = []

    def _maybe(axis_max_key, half, input_val, name, tip_axis, param_name):
        axis_max = raw.get(axis_max_key)
        if axis_max is None:
            return None
        try:
            corrected = half + float(axis_max)
        except (TypeError, ValueError):
            return None
        if abs(corrected - input_val) > 1e-4:
            tip = (
                f"程序已按{tip_axis}要求修正输入{name}值："
                f"{input_val:.3f} → {corrected:.3f}"
            )
            tips.append(tip)
            writebacks.append(
                {
                    "name": name,
                    "param_name": param_name,
                    "input": input_val,
                    "corrected": corrected,
                    "tip": tip,
                }
            )
            return corrected
        return None

    # 顺序与 main_gui 一致：先宽后高
    _maybe("ColAmax", half_snh, wx0, "Wx0", "Snh", PARAM_WX0)
    _maybe("ColCmax", half_snh, wx1, "Wx1", "Snh", PARAM_WX1)
    corrected_wy0 = _maybe("RowAmax", half_snv, wy0, "Wy0", "Snv", PARAM_W)
    _maybe("RowBmax", half_snv, wy1, "Wy1", "Snv", PARAM_WY1)
    _maybe("RowCmax", half_snv, wy2, "Wy2", "Snv", PARAM_WY2)

    return {
        "tips": tips,
        "tip": "\n".join(tips),
        "writebacks": writebacks,
        "corrected_Wy0": corrected_wy0,
        "wy0_corrected": corrected_wy0 is not None,
        # 兼容旧字段
        "input_Wy0": wy0,
    }


def build_wy0_snv_correction(
    raw_calc: Mapping[str, Any], compute_kwargs: Mapping[str, Any]
) -> Dict[str, Any]:
    """兼容旧调用：等价于 build_divider_sn_corrections 的 Wy0 子集。"""
    return build_divider_sn_corrections(raw_calc, compute_kwargs)


# TODO run_local_tube_layout — 布管适配层
def run_local_tube_layout(
    cat: str,
    param_source: Union[Mapping, Iterable],
    *,
    D: Optional[float] = None,
    d: Optional[float] = None,
    DN: Optional[float] = None,
) -> Dict[str, Any]:
    """
    执行本地布管，返回：
      centers: List[Tuple[x,y]]
      target_list: [{X,Y,R}, ...]
      result: 近似 parse_heat_exchanger_json 结构（供存库/下游）
      raw_calc: compute_centers 原始 dict
      kwargs: 实际入参
    """
    cat = normalize_local_tube_pass_cat(cat)
    if not is_local_tube_pass_cat(cat):
        raise ValueError(f"非本地分程 Cat: {cat}")

    param_map = (
        dict(param_source)
        if isinstance(param_source, Mapping)
        and "参数名" not in param_source
        and not hasattr(param_source, "iterrows")
        else _params_from_dataframe_rows(param_source)
    )
    kwargs = build_compute_kwargs(cat, param_map, D=D, d=d)
    if kwargs["D"] <= 0 or kwargs["d"] <= 0 or kwargs["S"] <= 0:
        raise ValueError(
            f"本地布管参数无效: D={kwargs['D']}, d={kwargs['d']}, S={kwargs['S']}"
        )
    if kwargs["D"] <= kwargs["d"]:
        raise ValueError(f"布管限定圆 D 必须大于管径 d: D={kwargs['D']}, d={kwargs['d']}")

    layout_text = kwargs.get("layout_text", "对中")
    compute_kwargs = {k: v for k, v in kwargs.items() if k not in ("layout_text", "LB_IsRangeCenter")}

    if compute_kwargs.get("Layout") == "A":
        kwargs_c = build_compute_kwargs(cat, param_map, D=D, d=d, layout_override="C")
        kwargs_s = build_compute_kwargs(cat, param_map, D=D, d=d, layout_override="S")
        kw_c = {k: v for k, v in kwargs_c.items() if k not in ("layout_text", "LB_IsRangeCenter")}
        kw_s = {k: v for k, v in kwargs_s.items() if k not in ("layout_text", "LB_IsRangeCenter")}
        raw_c = compute_centers(**kw_c)
        raw_s = compute_centers(**kw_s)
        n_c = len(raw_c.get("XY") or [])
        n_s = len(raw_s.get("XY") or [])
        if n_s > n_c:
            compute_kwargs = kw_s
            raw = raw_s
            chosen = "S"
        else:
            compute_kwargs = kw_c
            raw = raw_c
            chosen = "C"
        kwargs["Layout"] = chosen
        kwargs["layout_auto_chosen"] = chosen
        print(
            f"[tube_pass] 任意布置: C管数={n_c}, S管数={n_s}, 选用={'跨中' if chosen == 'S' else '对中'}({chosen})"
        )
    else:
        raw = compute_centers(**compute_kwargs)
        kwargs["Layout"] = compute_kwargs["Layout"]

    print(
        f"[tube_pass] Cat={cat}, 布置方式={layout_text}, Layout={kwargs['Layout']}, "
        f"LB_IsRangeCenter={kwargs.get('LB_IsRangeCenter')}, Arr={compute_kwargs.get('Arr')}"
    )
    xy: Sequence[Sequence[float]] = raw.get("XY") or []
    r_tube = float(compute_kwargs["d"]) * 0.5
    centers: list = []
    target_list = []
    script_items = []
    for pt in xy:
        if not pt or len(pt) < 2:
            continue
        x, y = float(pt[0]), float(pt[1])
        centers.append((x, y))
        target_list.append({"X": x, "Y": y, "R": r_tube})
        script_items.append({"CenterPt": {"X": x, "Y": y}, "R": r_tube})

    dn_val = float(DN) if DN is not None else float(compute_kwargs["D"])
    dl_val = float(compute_kwargs["D"])
    divider_corrections = build_divider_sn_corrections(raw, compute_kwargs)
    # 结果中的 W：有 Snv 修正 Wy0 则用修正后的值，否则仍为入参 Wy0/Wx0
    w_out = compute_kwargs.get("Wy0") or compute_kwargs.get("Wx0") or 0.0
    if (
        divider_corrections.get("wy0_corrected")
        and divider_corrections.get("corrected_Wy0") is not None
    ):
        w_out = float(divider_corrections["corrected_Wy0"])
    result = {
        "small_r": r_tube,
        "big_r_wai": dn_val * 0.5,
        "big_r_nei": dl_val * 0.5,
        "centers": centers,
        "dummy_tubes": [],
        "tie_rods": [],
        "raw": {
            "TubesParam": [{"ScriptItem": script_items}],
            "DNs": {"R": dn_val},
            "DLs": {"R": dl_val},
            "S": compute_kwargs["S"],
            "W": w_out,
            "local_tube_pass": True,
            "Cat": cat,
            "Layout": kwargs["Layout"],
            "LB_IsRangeCenter": kwargs.get("LB_IsRangeCenter", "0"),
        },
    }
    return {
        "centers": centers,
        "target_list": target_list,
        "result": result,
        "raw_calc": raw,
        "kwargs": kwargs,
        "divider_corrections": divider_corrections,
        # 兼容旧字段名
        "wy0_correction": divider_corrections,
    }
