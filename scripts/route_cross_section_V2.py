#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
航路垂直剖面图 V2 -- 积冰 / 颠簸 / 高空风切变 威胁诊断版
=========================================================
数据: Open-Meteo GFS (ncep_gfs_seamless), 35 个气压层分 4 批请求
诊断依据: docs/Zpjh_icing_turbulence_windshear.md

与 v1 (route_cross_section.py) 的分工:
  v1 = 大气结构剖面 (温度/风速/湿区通览);
  V2 = 威胁导向剖面, 直接标出积冰带 / 颠簸区 / 切变层 / 对流柱。
  输入解析、航路几何、请求缓存、时间对齐、地形掩蔽等成熟逻辑 import v1 复用。

[实测修正] 编码前按诊断文档第七节实测 Open-Meteo (2026-08-04),
四处与文档不符, 一律以实测为准:
  1. vertical_velocity 单位是 m/s 且正值=上升 (文档假定 Pa/s 负值=上升);
     对流判据 vv < -0.5 Pa/s 按 w = -omega/(rho*g) 换算为 vv > +0.08 m/s
  2. convective_inhibition 返回正值幅度 (实测 0~88 J/kg), 判据 cin > -50 改为 cin < 50
  3. categorical_freezing_rain 在 GFS 不存在 (freezing_rain 报错 / precipitation_type
     全空), 文档 4.1 的冻雨硬覆盖规则无法实现, 已删除
  4. wind_gusts_10m 默认单位 km/h, 本脚本统一请求 wind_speed_unit=ms

[未实现] Ellrod TI1/TI2 需要每层 3x3 水平网格算变形场, 沿航线的一维采样构不出;
        ECMWF 跨模式趋势对照 (文档第六节) 属置信度机制, 首版不纳入。

用法:
  python route_cross_section_V2.py                            # IDE 默认配置
  python route_cross_section_V2.py data/input/MU9658_40fd64b6.csv
  python route_cross_section_V2.py --icon                     # 叠加 ICON 对流云顶/云底
  python route_cross_section_V2.py --selftest                 # 离线自测, 不请求 API
依赖: pip install requests numpy matplotlib
      scipy 可选 (等值线三次样条平滑, 缺失时退回粗网格直画)
"""

import sys
import time
import json
import argparse
import textwrap
import datetime as _dt
from pathlib import Path

import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.lines import Line2D
from matplotlib.patches import Patch
from matplotlib.colors import to_rgba

sys.path.insert(0, str(Path(__file__).resolve().parent))
import route_cross_section as v1          # noqa: E402  (复用 v1 成熟逻辑)
import route_advisor as adv               # noqa: E402  (高度层建议优化器)

try:
    from scipy.ndimage import (zoom as _sp_zoom, uniform_filter as _sp_uniform,
                               maximum_filter as _sp_max)
except ImportError:
    _sp_zoom = _sp_uniform = _sp_max = None

L = v1.L
PROJECT_DIR = v1.PROJECT_DIR

# ======================================================================
# 0. 配置
# ======================================================================
IDE_INPUT_FILE = PROJECT_DIR / "data" / "input" / "MU9658_40fd64b6.csv"
IDE_WAYPOINTS_FILE = PROJECT_DIR / "data" / "input" / "waypoints_VHHH_ZPPP.csv"
IDE_OUTPUT_FILE = PROJECT_DIR / "route_cross_section_v2.png"
IDE_SELFTEST_OUTPUT_FILE = PROJECT_DIR / "route_cross_section_v2_selftest.png"

GFS_URL  = "https://api.open-meteo.com/v1/gfs"
HIST_URL = v1.HIST_API_URL
ICON_URL = "https://api.open-meteo.com/v1/dwd-icon"

# 层选 (诊断文档第二节)。文档为 ZPJH 场高剔除 1000/975 hPa;
# 本产品是航路剖面, 起飞端可能在海平面, 低层保留, 地下部分由 mask_subterrain 处理。
LOW_LEVELS   = [1000, 975, 950, 925, 900, 875, 850, 825, 800, 775, 750, 725, 700]
ICING_LEVELS = [675, 650, 625, 600, 575, 550, 525, 500, 475, 450, 425, 400, 375, 350]
UPPER_LEVELS = [325, 300, 275, 250, 225, 200, 175, 150]
ALL_LEVELS   = LOW_LEVELS + ICING_LEVELS + UPPER_LEVELS      # 35 层
VV_LEVEL     = 500                                            # 对流判据取 500 hPa

PROFILE_VARS = ["temperature", "relative_humidity", "wind_speed",
                "wind_direction", "geopotential_height", "cloud_cover"]
SURFACE_VARS = ["cape", "convective_inhibition", "lifted_index",
                "wind_gusts_10m", "freezing_level_height"]

# --- 诊断阈值 (来源: 诊断文档第四节; 标注者为实测换算后的值) ---
ICING_BINS  = (0.1, 0.3, 0.6)     # 三因子乘积 -> 轻/中/强
RI_UNSTABLE = 0.25                # Ri < 0.25 K-H 不稳定, 颠簸高概率
RI_MARGINAL = 1.0                 # 0.25 ~ 1.0 可能颠簸
VWS_BINS    = [0.005, 0.010, 0.015]   # s^-1: 轻 / 中 / 重 (~3/6/9 kt per 1000ft)
CONV_CAPE   = 1000.0              # J/kg
CONV_CIN    = 50.0                # J/kg, 实测 CIN 为正值幅度 -> 小于该值才算弱抑制
CONV_LI     = -2.0
CONV_VV_MS  = 0.08                # m/s, 由文档 -0.5 Pa/s 换算 (rho*g ~ 6.4 Pa/m @500hPa)
GUST_MS     = 30.0 / v1.KT_PER_MS  # 30 kt 强阵风

SAMPLE_STEP_KM = 25.0
Y_TOP_M = 16000
BATCH_SLEEP_S = 5                 # 批间隔, 缓解分钟级配额
RETRY_429_S   = 65

# --- 配色 ---
# 三类威胁各占一个色系, 同色系内用深浅表示量级 (顺序色阶, 非多色相);
# 经 dataviz 验证器校验: 三阶亮度均严格单调, 深端最差色盲分离 dE 12.9。
C_ICING   = ["#d7edf2", "#86c6d4", "#1f8fa3"]   # 青: 轻/中/强
C_TURB    = ["#d1495b", "#f7d3cd"]              # 红: 深=Ri<0.25, 浅=0.25~1.0
                                                #     (contourf 层序由低到高故深在前)
C_SHEAR   = ["#f7d6ee", "#e191cd", "#b5179e"]   # 洋红: 5/10/15 (m/s)/km
C_TURB_MARK = C_TURB[0]
C_GUST_MARK = "#e8a33d"
C_SIM     = "#2b6fbb"      # 模拟航线 (与 v1 一致)
C_ACT     = "#3cb371"      # ADS-B 实际高度 (与 v1 一致)
C_ISO     = "#5a5a5a"      # 0 / -20 度参考等温线 (中性, 退居背景)
C_BARB    = "#4a4f55"
C_ICON    = "#6d4c9f"      # ICON 对流云顶/云底 (仅 --icon)


# ======================================================================
# 1. 请求: 分批 / 429 重试 / 400 剔层
# ======================================================================
def level_params(levels, variables):
    return [f"{v}_{p}hPa" for v in variables for p in levels]


def _request(api_url, params, tag):
    """v1._cached_get 之上加 429 等待重试 (V2 一次跑 4 批, 更易撞分钟配额)"""
    for attempt in range(3):
        data, status = v1._cached_get(api_url, params, tag)
        if status != 429:
            return data, status
        if attempt < 2:
            print(f"[429] 分钟配额已满, 等待 {RETRY_429_S}s 后重试 ...")
            time.sleep(RETRY_429_S)
    return data, status


def fetch_batch(lats, lons, var_names, base_params, api_url, tag):
    """单批请求; 400 时解析 reason 剔除违规变量后重试 (最多 3 轮)"""
    names = list(var_names)
    for attempt in range(3):
        params = dict(base_params)
        params["latitude"] = ",".join(map(str, lats))
        params["longitude"] = ",".join(map(str, lons))
        params["hourly"] = ",".join(names)
        data, status = _request(api_url, params, tag)
        if status == 200:
            return [data] if isinstance(data, dict) else data
        if status == 400:
            reason = (data or {}).get("reason", "")
            bad = [n for n in names if n in reason]
            if bad:
                print(f"[400] API 不支持 {bad}, 剔除后重试")
                names = [n for n in names if n not in bad]
                if not names:
                    raise RuntimeError(f"{tag}: 全部变量被剔除")
                continue
            raise RuntimeError(f"{tag}: API 400 无法定位违规变量: {reason[:160]}")
        raise RuntimeError(f"{tag}: API HTTP {status}: {str(data)[:160]}")
    raise RuntimeError(f"{tag}: 重试 3 次仍失败")


def fetch_all(lats, lons, time_params, api_url, tag_prefix):
    """35 层 x 6 变量 = 210 个参数名, 单次请求 URL 必超长, 拆 4 批后按点合并"""
    base = {"timezone": "UTC", "wind_speed_unit": "ms"}
    base.update(time_params)

    batches = [
        ("A_low",   level_params(LOW_LEVELS, PROFILE_VARS)),
        ("B_icing", level_params(ICING_LEVELS, PROFILE_VARS)),
        ("C_upper", level_params(UPPER_LEVELS, PROFILE_VARS)
                    + [f"vertical_velocity_{VV_LEVEL}hPa"]),
        ("D_sfc",   list(SURFACE_VARS)),
    ]

    merged = None
    for i, (name, names) in enumerate(batches):
        print(f"[GFS] 批 {name}: {len(lats)} 点 x {len(names)} 变量 ...")
        resp = fetch_batch(lats, lons, names, base, api_url, f"{tag_prefix}_{name}")
        if len(resp) != len(lats):
            raise RuntimeError(
                f"批 {name} 返回点数 {len(resp)} != 请求 {len(lats)}; "
                f"常见原因是采样点坐标四舍五入后重复被 API 去重")
        if merged is None:
            merged = resp
        else:
            for pt_dst, pt_src in zip(merged, resp):
                if pt_src["hourly"]["time"] != pt_dst["hourly"]["time"]:
                    raise RuntimeError(f"批 {name} 时间序列与首批不一致")
                pt_dst["hourly"].update(pt_src["hourly"])
                pt_dst["hourly_units"].update(pt_src.get("hourly_units", {}))
        if i < len(batches) - 1:
            time.sleep(BATCH_SLEEP_S)
    return merged


def fetch_icon(lats, lons, time_params):
    """ICON 对流几何 (GFS 没有的云顶/云底)。层结构不参与任何垂直诊断。"""
    base = {"timezone": "UTC", "models": "icon_global"}
    base.update(time_params)
    try:
        resp = fetch_batch(lats, lons,
                           ["convective_cloud_top", "convective_cloud_base"],
                           base, ICON_URL, "icon")
        print(f"[ICON] 对流云顶/云底获取成功 ({len(resp)} 点)")
        return resp
    except Exception as e:
        print(f"[warn] ICON 对流几何获取失败, 跳过该图层: {e}")
        return None


def assert_units_v2(data, levels):
    """沿用 v1 [P0-2] 思路, 补充 V2 新增变量的单位断言"""
    u = data[0].get("hourly_units", {})
    lv = levels[0]
    expect = {
        f"temperature_{lv}hPa": {"°C", "celsius"},
        f"wind_speed_{lv}hPa": {"m/s", "ms"},
        f"geopotential_height_{lv}hPa": {"m", "meter", "gpm"},
        f"relative_humidity_{lv}hPa": {"%"},
        f"cloud_cover_{lv}hPa": {"%"},
        f"vertical_velocity_{VV_LEVEL}hPa": {"m/s", "ms"},
        "wind_gusts_10m": {"m/s", "ms"},
        "cape": {"J/kg"},
        "convective_inhibition": {"J/kg"},
    }
    checked = {}
    for k, ok in expect.items():
        got = u.get(k)
        if got is None:
            continue
        if got not in ok:
            raise RuntimeError(
                f"单位断言失败: {k} 返回 '{got}', 期望 {ok}. "
                f"继续将导致全图数值静默错误, 已中止")
        checked[k] = got
    print(f"[单位断言] 通过 {len(checked)} 项:",
          {k: checked[k] for k in list(checked)[:4]}, "...")


# ======================================================================
# 2. 矩阵组装
# ======================================================================
def _grab(hourly, name, ti):
    arr = hourly.get(name)
    if arr is None or ti >= len(arr) or arr[ti] is None:
        return np.nan
    return float(arr[ti])


def build_matrices_v2(data, idx):
    """按各采样点自己的时次抽取 -> (层, 点) 矩阵; 整层无数据的层剔除"""
    hourly0 = data[0]["hourly"]
    levels = [lv for lv in ALL_LEVELS
              if f"geopotential_height_{lv}hPa" in hourly0]
    if len(levels) < 6:
        raise RuntimeError(f"可用气压层仅 {len(levels)} 层, 不足以诊断")

    keys = {"T": "temperature", "RH": "relative_humidity", "WS": "wind_speed",
            "WD": "wind_direction", "GH": "geopotential_height",
            "CC": "cloud_cover"}
    nz, nx = len(levels), len(data)
    mats = {k: np.full((nz, nx), np.nan) for k in keys}
    for j, pt in enumerate(data):
        h, ti = pt["hourly"], int(idx[j])
        for i, lv in enumerate(levels):
            for k, var in keys.items():
                mats[k][i, j] = _grab(h, f"{var}_{lv}hPa", ti)

    keep = [i for i in range(nz) if not np.all(np.isnan(mats["GH"][i]))]
    dropped = [levels[i] for i in range(nz) if i not in keep]
    if dropped:
        print(f"[info] 整层无数据已剔除: {dropped} hPa")
    levels = [levels[i] for i in keep]
    for k in mats:
        mats[k] = mats[k][keep]

    cols = {v: np.array([_grab(pt["hourly"], v, int(idx[j]))
                         for j, pt in enumerate(data)])
            for v in SURFACE_VARS}
    cols["vv"] = np.array([_grab(pt["hourly"], f"vertical_velocity_{VV_LEVEL}hPa",
                                 int(idx[j])) for j, pt in enumerate(data)])
    return levels, mats, cols


# ======================================================================
# 3. 诊断模块 (诊断文档第四节)
# ======================================================================
def icing_score_grid(T, RH, CC):
    """三因子乘积: 温度窗(峰值-12C) x 湿度爬坡(70%起) x 云量。
    仅 -20 <= T <= 0 有效。返回连续分值 (分级在绘图时按 ICING_BINS 取等值线)。
    天花板: 温湿代理, 不含云中液态水含量, -15C 以下对冰晶云会虚警。"""
    with np.errstate(invalid="ignore"):
        f_T = np.clip(1.0 - np.abs(T + 12.0) / 12.0, 0.0, None)
        f_RH = np.clip((RH - 70.0) / 30.0, 0.0, None)
        f_CC = np.clip(CC / 100.0, 0.0, 1.0)
        score = f_T * f_RH * f_CC
        score = np.where((T >= -20.0) & (T <= 0.0), score, 0.0)
    return np.where(np.isfinite(T) & np.isfinite(RH) & np.isfinite(CC),
                    score, np.nan)


def richardson_grid(T, GH, U, V, levels):
    """梯度理查森数 Ri = N^2 / |dV/dz|^2, 相邻层之间。层序为气压降序(高度升序)。"""
    P = np.array(levels, dtype=float)[:, None]
    theta = (T + 273.15) * (1000.0 / P) ** 0.286
    dz = np.diff(GH, axis=0)
    with np.errstate(invalid="ignore", divide="ignore"):
        N2 = (9.81 / theta[:-1]) * np.diff(theta, axis=0) / dz
        shear2 = (np.diff(U, axis=0) / dz) ** 2 + (np.diff(V, axis=0) / dz) ** 2
        Ri = N2 / np.where(shear2 <= 0, np.nan, shear2)
    return Ri, (GH[:-1] + GH[1:]) / 2.0


def turbulence_potential(Ri):
    """Ri -> 有界颠簸潜势 TP = 1/(1+max(Ri,0)): Ri=0.25 对应 0.8, Ri=1.0 对应 0.5。
    直接对 Ri 取阈值出图有两个毛病: Ri 是比值, 平滑它会把不稳定薄层抹平;
    不平滑又会在阈值附近逐格翻转, 出现棋盘状碎斑。改用有界的 TP, 先在窗口内
    取大 (层内包络) 再平滑边缘, 薄层得以保留且成片。
    语义随之变为"该区域内存在颠簸层", 而非"区域内每点都颠簸"。"""
    with np.errstate(invalid="ignore"):
        TP = 1.0 / (1.0 + np.clip(Ri, 0.0, None))
    if _sp_max is None:
        return TP
    mask = ~np.isfinite(TP)
    # 只做窗口取大, 不可再取均值 —— 均值会把刚膨胀出来的潜势又压回阈值以下,
    # 使不稳定薄层整片消失; 边缘的圆滑交给后续三次样条上采样。
    out = _sp_max(v1._fill_nan_columns(TP), size=(3, 3), mode="nearest")
    out[mask] = np.nan
    return out


TP_MARGINAL = 1.0 / (1.0 + RI_MARGINAL)     # 0.50
TP_UNSTABLE = 1.0 / (1.0 + RI_UNSTABLE)     # 0.80


def vws_grid(U, V, GH):
    """垂直风切变: 矢量差 / 层厚 (s^-1)。必须用矢量差, 标量风速差会漏掉纯转向切变。"""
    dz = np.diff(GH, axis=0)
    with np.errstate(invalid="ignore", divide="ignore"):
        return np.hypot(np.diff(U, axis=0), np.diff(V, axis=0)) / np.abs(dz)


def column_flags(cols):
    """逐采样点标记。分两级呈现, 而非只给文档的四条件与判据:
      全条件 = 热力条件 ∩ 强格点上升 (文档 4.2③ 原判据)
      热力   = CAPE/CIN/LI 三项满足但缺强上升触发
    分级的理由: 四条件全与很少同时成立, 只画它会让 CAPE 1450 J/kg、LI -5 的
    不稳定气团在图上完全不显示, 读成"无对流威胁"。两级并存不改动原阈值。
    [实测修正] CIN 为正值幅度故取 < CONV_CIN; 垂直速度 m/s 正值=上升故取 > CONV_VV_MS。"""
    with np.errstate(invalid="ignore"):
        thermo = ((cols["cape"] > CONV_CAPE)
                  & (cols["convective_inhibition"] < CONV_CIN)
                  & (cols["lifted_index"] < CONV_LI))
        full = thermo & (cols["vv"] > CONV_VV_MS)
        gust = cols["wind_gusts_10m"] > GUST_MS
    b = lambda a: np.nan_to_num(a, nan=0).astype(bool)
    return b(full), b(thermo) & ~b(full), b(gust)


# ======================================================================
# 4. 绘图
# ======================================================================

def _upsample(fields, GH, dist, terrain, target_z=200, target_x=360):
    """三次样条上采样; NaN 先逐列填充, 插值后按细网格地形重新掩蔽。
    坐标 GH 是逐列变化的曲线网格, 必须与物理量同步插值。"""
    nz, nx = GH.shape
    if _sp_zoom is None:
        return np.tile(dist, (nz, 1)), GH, dict(fields)
    zf = (max(1, round(target_z / nz)), max(1, round(target_x / nx)))
    x_f = np.linspace(dist[0], dist[-1], nx * zf[1])
    GH_f = _sp_zoom(v1._fill_nan_columns(GH), zf, order=3)
    out = {k: _sp_zoom(v1._fill_nan_columns(A), zf, order=3)
           for k, A in fields.items()}
    below = GH_f < np.interp(x_f, dist, terrain)[None, :]
    for A in out.values():
        A[below] = np.nan
    return np.tile(x_f, (GH_f.shape[0], 1)), GH_f, out


def compute_hazards(mats, cols, levels):
    """在【原始网格】上算出全部诊断场, 供绘图与 route_advisor 共用。

    细网格上采样只属于呈现层 —— 优化器必须在原始列上积分, 否则暴露里程会被
    插值密度影响。turb_sev / ice_sev 是分级后的整数场, 与图上填色分档一一对应:
    建议线若穿过图上的红块, 产品就自相矛盾了, 故二者必须同源。"""
    T, RH, WS, WD = mats["T"], mats["RH"], mats["WS"], mats["WD"]
    GH, CC = mats["GH"], mats["CC"]
    U, V = v1.wind_uv(WS, WD)

    score = icing_score_grid(T, RH, CC)
    # 一律用原始场求诊断: 实测平滑风廓线会把 Ri<0.25 的格点从 0.59% 压到 0.00%,
    # 因为被平滑掉的薄层切变正是 Ri 要测量的信号本身。碎斑问题在呈现层用
    # 有界的颠簸潜势 + 层内包络解决 (见 turbulence_potential)。
    Ri, GH_mid = richardson_grid(T, GH, U, V, levels)
    TP = turbulence_potential(Ri)
    VWS = vws_grid(U, V, GH)
    conv_flag, thermo_flag, gust_flag = column_flags(cols)

    turb_sev = np.where(TP >= TP_UNSTABLE, 2.0,
                        np.where(TP >= TP_MARGINAL, 1.0, 0.0))
    turb_sev = np.where(np.isfinite(TP), turb_sev, np.nan)
    ice_sev = np.zeros_like(score)
    for i, b in enumerate(ICING_BINS):
        ice_sev = np.where(score > b, float(i + 1), ice_sev)
    ice_sev = np.where(np.isfinite(score), ice_sev, np.nan)

    return {"score": score, "T": T, "TP": TP, "VWS": VWS, "U": U, "V": V,
            "GH": GH, "gh": GH, "GH_mid": GH_mid, "gh_mid": GH_mid,
            "turb_sev": turb_sev, "ice_sev": ice_sev,
            "conv_flag": conv_flag, "thermo_flag": thermo_flag,
            "gust_flag": gust_flag}


def _option_lines(options, notes):
    """方案对比文本块。对外只报分项暴露里程 —— 里程能直接对应处置动作,
    合成分值不能, 故合成分只以相对增量出现且明确标注为"综合"。"""
    out = []
    for i, o in enumerate(options):
        tag = L("主推荐", "PRIMARY") if o.get("primary") else L(f"备选{i}", f"ALT{i}")
        ex = []
        if o["turb_severe"] > 1:
            ex.append(L(f"重颠簸 {o['turb_severe']:.0f} km",
                        f"sev turb {o['turb_severe']:.0f} km"))
        if o["turb_moderate"] > 1:
            ex.append(L(f"颠簸 {o['turb_moderate']:.0f} km",
                        f"turb {o['turb_moderate']:.0f} km"))
        if o["icing_mod_plus"] > 1:
            ex.append(L(f"中度以上积冰 {o['icing_mod_plus']:.0f} km",
                        f"icing {o['icing_mod_plus']:.0f} km"))
        body = "、".join(ex) if ex else L("无显著威胁暴露", "no significant exposure")
        delta = "" if o.get("primary") or o.get("delta", 0) <= 0 else \
            L(f"  (综合暴露 +{o['delta']:.0f})", f"  (+{o['delta']:.0f})")
        out.append(f"{tag}  {o['label']}  —  {body}{delta}")
    if options and options[0].get("reason"):
        out.append(L(f"  依据: {options[0]['reason']}",
                     f"  basis: {options[0]['reason']}"))
    for n in (notes or [])[:2]:
        out.append(f"  {L('注', 'note')}: {n}")
    return out


def _footer_text(options=None):
    """图面页脚声明。文案与抽离前 draw_v2 内联字符串逐字相同。"""
    foot = L(
        "积冰为温湿代理 (无云中液态水含量), -15°C 以下对冰晶云会虚警; "
        "Ri/切变阈值为通用值, 未经本场 PIREP/QAR 回标, 且受层距限制; "
        "颠簸区为层内包络 (窗口内取最不稳定值), 表示该区域内存在颠簸层而非每点均颠簸; "
        f"对流标记 实心=CAPE>{CONV_CAPE:.0f} ∩ CIN<{CONV_CIN:.0f} ∩ "
        f"LI<{CONV_LI:.0f} ∩ w{VV_LEVEL}hPa>{CONV_VV_MS} m/s, 空心=前三项满足但无强上升",
        "Icing is a T/RH proxy (no LWC); Ri & shear thresholds not locally "
        "calibrated; hollow marker = thermodynamics only")
    if options:
        foot += L("; 建议基于单一模式确定性预报, 未含多模式一致性; "
                  "高度层为中国米制 RVSM, 仅适用于境内航段; "
                  "下限为地形+600 m 余度, 非航图 MEA",
                  "; single-model deterministic forecast; China metric RVSM levels; "
                  "floor = terrain+600 m, not MEA")
    return foot


def draw_v2(dist, levels, mats, cols, terrain, wpts, wp_dist, time_note,
            out_png, route_title=None, actual_profile=None, icon=None,
            hz=None, options=None, notes=None, now_marker=None):
    GH = mats["GH"]
    if hz is None:
        hz = compute_hazards(mats, cols, levels)
    score, T, TP, VWS = hz["score"], hz["T"], hz["TP"], hz["VWS"]
    U, V, GH_mid = hz["U"], hz["V"], hz["GH_mid"]
    conv_flag, thermo_flag, gust_flag = (hz["conv_flag"], hz["thermo_flag"],
                                         hz["gust_flag"])

    Xf, GHf, F = _upsample({"score": score, "T": T}, GH, dist, terrain)
    Xm, GHm, M = _upsample({"TP": TP, "VWS": VWS}, GH_mid, dist, terrain)

    # 有建议时图更高: 顶部要留出方案对比文本块的位置
    fig, (ax, axf) = plt.subplots(
        2, 1, figsize=(17, 9.4 if options else 8.2), height_ratios=[11, 1],
        sharex=True, gridspec_kw={"hspace": 0.06})

    # 三类威胁统一为柔和填色团块 + 细轮廓, 同色系深浅表示量级。
    # 透明度随量级递增: 轻档面积大, 压低它才不会盖过关键的重档。
    rgba = lambda cs, alphas: [to_rgba(c, a) for c, a in zip(cs, alphas)]

    # --- 1) 风切变 (面积最大, 垫底): 洋红三档 ---
    ax.contourf(Xm, GHm, M["VWS"], levels=VWS_BINS + [99],
                colors=rgba(C_SHEAR, (0.30, 0.55, 0.75)), zorder=1)
    ax.contour(Xm, GHm, M["VWS"], levels=VWS_BINS, colors=C_SHEAR[2],
               linewidths=0.5, alpha=0.6, zorder=1.1)

    # --- 2) 积冰: 青色三档 ---
    ax.contourf(Xf, GHf, F["score"], levels=list(ICING_BINS) + [99],
                colors=rgba(C_ICING, (0.55, 0.75, 0.9)), zorder=2)
    ax.contour(Xf, GHf, F["score"], levels=list(ICING_BINS), colors=C_ICING[2],
               linewidths=0.5, alpha=0.7, zorder=2.1)

    # --- 3) 颠簸 (最关键, 置顶): 红色两档, 用颠簸潜势 TP 而非直接对 Ri 取阈值 ---
    # 上界取 9 而非 1.01: 三次样条在陡边缘会过冲到 1 以上, 卡着上界会在
    # 团块内部留下白洞
    ax.contourf(Xm, GHm, M["TP"], levels=[TP_MARGINAL, TP_UNSTABLE, 9],
                colors=rgba(C_TURB[::-1], (0.45, 0.75)), zorder=3)
    ax.contour(Xm, GHm, M["TP"], levels=[TP_MARGINAL, TP_UNSTABLE],
               colors=C_TURB[0], linewidths=0.5, alpha=0.7, zorder=3.1)

    # --- 4) 0 / -20 度参考等温线 (中性色, 退居背景, 界定积冰带上下沿) ---
    cs_0 = ax.contour(Xf, GHf, F["T"], levels=[0], colors=C_ISO,
                      linewidths=1.4, zorder=5)
    ax.clabel(cs_0, fmt="0°C", fontsize=7, colors=C_ISO)
    cs_20 = ax.contour(Xf, GHf, F["T"], levels=[-20], colors=C_ISO,
                       linewidths=1.0, linestyles="dashed", zorder=5)
    ax.clabel(cs_20, fmt="-20°C", fontsize=7, colors=C_ISO)

    # --- 5) ICON 对流云顶/云底 (可选) ---
    if icon is not None:
        ax.plot(dist, icon["top"], color=C_ICON, lw=1.6, ls=(0, (5, 2)), zorder=6)
        ax.plot(dist, icon["base"], color=C_ICON, lw=1.2, ls=(0, (2, 2)), zorder=6)

    # --- 6) 风羽 / 地形 / 航线 ---
    # 35 层全画会形成压过诊断图层的"纹理墙", 只取常规重要层
    barb_rows = [levels.index(lv) for lv in
                 (1000, 925, 850, 700, 600, 500, 400, 300, 250, 200, 150)
                 if lv in levels]
    kx = max(1, len(dist) // 22)
    sl = slice(0, None, kx)
    X = np.tile(dist, (len(levels), 1))
    ax.barbs(X[np.ix_(barb_rows, range(len(dist)))][:, sl],
             GH[np.ix_(barb_rows, range(len(dist)))][:, sl],
             U[np.ix_(barb_rows, range(len(dist)))][:, sl] * v1.KT_PER_MS,
             V[np.ix_(barb_rows, range(len(dist)))][:, sl] * v1.KT_PER_MS,
             length=5.0, linewidth=0.5, color=C_BARB,
             barb_increments=dict(half=5, full=10, flag=50), zorder=7)
    ax.fill_between(dist, 0, terrain, color="0.45", zorder=8)
    # 蓝=建议, 绿=事实。备选与主推荐同色相, 靠线型与线宽区分 (二次编码, 不引入新色相)
    if options:
        for o in reversed(options):          # 主推荐最后画, 压在备选之上
            p = o.get("primary")
            ax.plot(o["dist"], o["alt"], color=C_SIM, lw=2.6 if p else 1.3,
                    ls="-" if p else (0, (5, 3)), alpha=1.0 if p else 0.8,
                    zorder=9.1 if p else 9.0)
    else:
        ax.plot(dist, v1.plan_profile(dist, terrain, v1.CRUISE_ALT_M,
                                      v1.CLIMB_DIST_KM, v1.DESC_DIST_KM),
                color=C_SIM, lw=2.4, zorder=9)
    if actual_profile is not None:
        ax.plot(actual_profile[0], actual_profile[1], color=C_ACT, lw=2.6,
                zorder=9.2)
    if now_marker is not None:
        x_now, alt_now, nlab = now_marker
        ax.axvline(x_now, color="0.25", lw=1.1, ls=(0, (4, 3)), zorder=9.3)
        ax.plot([x_now], [alt_now], "o", color="0.15", ms=5, zorder=9.4)
        ax.annotate(nlab, (x_now, alt_now), textcoords="offset points",
                    xytext=(7, 9), fontsize=8, color="0.15", zorder=9.4)

    # --- 坐标轴 ---
    ax.set_ylim(0, Y_TOP_M)
    ax.set_yticks(np.arange(0, Y_TOP_M + 1, 2000))
    ax.set_yticklabels([str(v // 1000) for v in range(0, Y_TOP_M + 1, 2000)])
    ax.set_ylabel(L("高度 (km)", "Height (km)"))
    ax.grid(axis="y", ls="--", lw=0.4, alpha=0.35)

    ax2 = ax.twinx()          # 同一垂直坐标的换算刻度 (非双测度轴)
    ax2.set_ylim(0, Y_TOP_M)
    gh_mean = np.nanmean(GH, axis=1)
    keep = [i for i, g in enumerate(gh_mean)
            if np.isfinite(g) and g <= Y_TOP_M and levels[i] in
            (1000, 900, 850, 800, 700, 600, 500, 400, 300, 250, 200, 150)]
    ax2.set_yticks([gh_mean[i] for i in keep])
    ax2.set_yticklabels([str(levels[i]) for i in keep], fontsize=8)
    ax2.set_ylabel("(hPa)")

    # --- 7) 底部标记条: 对流颠簸 / 强阵风 逐采样点 ---
    axf.set_ylim(0, 1)
    axf.set_yticks([])
    for sp in ("left", "right", "top"):
        axf.spines[sp].set_visible(False)
    if thermo_flag.any():          # 空心 = 热力条件具备, 缺强上升触发
        axf.plot(dist[thermo_flag], np.full(thermo_flag.sum(), 0.68), "^",
                 mfc="none", mec=C_TURB_MARK, mew=1.1, ms=6, ls="none")
    if conv_flag.any():            # 实心 = 文档四条件全满足
        axf.plot(dist[conv_flag], np.full(conv_flag.sum(), 0.68), "^",
                 color=C_TURB_MARK, ms=6, ls="none")
    if gust_flag.any():
        axf.plot(dist[gust_flag], np.full(gust_flag.sum(), 0.28), "s",
                 color=C_GUST_MARK, ms=5, ls="none")
    axf.text(-0.004, 0.68, L("对流", "CONV"), transform=axf.get_yaxis_transform(),
             ha="right", va="center", fontsize=7.5, color=C_TURB_MARK)
    axf.text(-0.004, 0.28, L("阵风", "GUST"), transform=axf.get_yaxis_transform(),
             ha="right", va="center", fontsize=7.5, color=C_GUST_MARK)

    tick_pos, tick_lab = v1.stagger_ticks(list(wp_dist),
                                          [w["code"] for w in wpts],
                                          v1.MIN_TICK_GAP_KM)
    # 45 度斜排下单倍换行仍会斜向叠字, 加倍行距
    axf.set_xticks(tick_pos)
    axf.set_xticklabels([s.replace("\n", "\n\n") for s in tick_lab],
                        rotation=45, ha="right", fontsize=8)
    axf.set_xlim(dist[0], dist[-1])

    # --- 图例: 身份不靠颜色单独承担, 每项都有文字 ---
    handles = [
        Patch(facecolor=C_ICING[0], label=L("积冰 轻", "Icing lgt")),
        Patch(facecolor=C_ICING[1], label=L("积冰 中", "Icing mod")),
        Patch(facecolor=C_ICING[2], label=L("积冰 强", "Icing sev")),
        Patch(facecolor=C_TURB[1], label=L("颠簸 可能 Ri<1.0", "Turb Ri<1.0")),
        Patch(facecolor=C_TURB[0], label=L("颠簸 高概率 Ri<0.25", "Turb Ri<0.25")),
        Patch(facecolor=C_SHEAR[0], label=L("切变 5 (m/s)/km", "Shear 5")),
        Patch(facecolor=C_SHEAR[1], label=L("切变 10", "Shear 10")),
        Patch(facecolor=C_SHEAR[2], label=L("切变 15", "Shear 15")),
        Line2D([], [], color=C_ISO, lw=1.4, label="0 / -20°C"),
    ]
    if options:
        handles.append(Line2D([], [], color=C_SIM, lw=2.6,
                              label=L("建议高度 (主)", "Advised (primary)")))
        if len(options) > 1:
            handles.append(Line2D([], [], color=C_SIM, lw=1.3, ls=(0, (5, 3)),
                                  label=L("备选", "Alternative")))
    else:
        handles.append(Line2D([], [], color=C_SIM, lw=2.4,
                              label=L("模拟航线", "Simulated")))
    if actual_profile is not None:
        handles.append(Line2D([], [], color=C_ACT, lw=2.6,
                              label=L("实际高度 (ADS-B)", "Actual (ADS-B)")))
    if icon is not None:
        handles.append(Line2D([], [], color=C_ICON, lw=1.6, ls=(0, (5, 2)),
                              label=L("ICON 对流云顶/底", "ICON conv cloud")))
    # 图例置于绘图区之上, 不遮挡诊断图层
    ax.legend(handles=handles, loc="lower left", bbox_to_anchor=(0.0, 1.005),
              fontsize=7.5, ncol=5, frameon=False, handlelength=1.8,
              columnspacing=1.2)

    rt = route_title or f"{wpts[0]['code']}→{wpts[-1]['code']}"
    fig.suptitle(
        L(f"航路天气剖面图  {rt}  {v1.bjt_stamp()}",
          f"Route Wx Cross-Section  {rt}  {v1.bjt_stamp()}"),
        fontsize=12, y=0.985)
    # time_note (数据源/POS/GS/ETA/retrieved) 按产品要求不上图, 仅留终端日志
    print(f"[info] {rt}  GFS 0.25° (Open-Meteo)  {time_note}")

    foot = _footer_text(options)
    if options:
        # twinx 会让 tight_layout 的 rect 失效 (实测顶部仍被占满), 故显式布局:
        # 顶部留给标题/方案块/图例, 底部留给横轴标签与脚注
        fig.subplots_adjust(left=0.045, right=0.952, top=0.79, bottom=0.185,
                            hspace=0.06)
        for i, line in enumerate(_option_lines(options, notes)):
            fig.text(0.010, 0.957 - i * 0.019, line, fontsize=8.6,
                     color="0.12" if i == 0 else "0.38")
        for i, line in enumerate(textwrap.wrap(foot, width=112)[:3]):
            fig.text(0.5, 0.052 - i * 0.017, line, fontsize=7, color="0.4",
                     ha="center")
    else:
        axf.set_xlabel(foot, fontsize=7, color="0.35", labelpad=8)
        plt.tight_layout()
    fig.savefig(out_png, dpi=150)
    plt.close(fig)
    print(f"Saved: {out_png}")


# ======================================================================
# 5. 离线自测
# ======================================================================
def selftest(out_png=IDE_SELFTEST_OUTPUT_FILE):
    print("=== SELFTEST V2: 合成数据离线验证诊断与绘图链路 ===")
    codes = ["VHHH", "DOMGO", "BSE", "ADBAG", "LXI", "IGRID", "XSJ",
             "GODUL", "ZPPP"]
    wd = np.array([0, 380, 900, 1080, 1230, 1300, 1345, 1360, 1420], float)
    wpts = [{"code": c, "name": c, "lat": 0, "lon": 0} for c in codes]

    dist = np.linspace(0, 1420, 58)
    levels = ALL_LEVELS
    P = np.array(levels, float)
    gh0 = 44330.0 * (1 - (P / 1013.25) ** 0.1903)
    nz, nx = len(levels), len(dist)
    GH = np.tile(gh0[:, None], (1, nx))

    # 温度: 标准递减 + 平流层等温化
    T = 28.0 - 6.5 * GH / 1000.0
    T = np.where(GH > 12000, T + 0.0025 * (GH - 12000), T)

    # 湿度/云量: 3~6 km 一片高湿云区 (落在 0 ~ -20C 之间 -> 触发积冰各档)
    wet = np.exp(-((GH - 4600) / 1300.0) ** 2)[:, :] * \
        np.exp(-((dist - 700) / 320.0) ** 2)[None, :]
    RH = np.clip(30 + 70 * wet, 5, 100)
    CC = np.clip(100 * wet, 0, 100)

    # 风: 11.5 km 急流 -> 强垂直切变 -> Ri 小; 低层仅弱背景切变 + 强稳定 -> Ri 大
    # (背景切变不可为 0, 否则 Ri 分母为零成 NaN, 与真实大气不符)
    jet = 55 * np.exp(-((GH - 11500) / 1400.0) ** 2) * \
        np.exp(-((dist - 800) / 500.0) ** 2)[None, :]
    WS = 5 + 0.4 * GH / 1000.0 + jet
    WD = np.full((nz, nx), 250.0)
    # 纯转向切变列 (风速恒定, 风向随高度转 90 度) -> 验证矢量法
    turn_col = 5
    WS[:, turn_col] = 20.0
    WD[:, turn_col] = np.linspace(180, 270, nz)

    terrain = 800 * np.exp(-((dist - 1200) / 260.0) ** 2) + 40
    terrain[0] = 8
    terrain[-1] = 2100

    mats = {"T": T, "RH": RH, "WS": WS, "WD": WD, "GH": GH, "CC": CC}
    mats = v1.mask_subterrain(mats, terrain)
    mats["CC"] = np.where(mats["GH"] < terrain[None, :], np.nan, mats["CC"])

    # 列诊断量: 第 30 点设为对流柱
    cols = {"cape": np.full(nx, 200.0), "convective_inhibition": np.full(nx, 10.0),
            "lifted_index": np.full(nx, 1.0), "wind_gusts_10m": np.full(nx, 5.0),
            "freezing_level_height": np.full(nx, 4800.0),
            "vv": np.full(nx, 0.01)}
    conv_i = 30                                   # 四条件全满足 -> 实心标记
    cols["cape"][conv_i] = 2200.0
    cols["lifted_index"][conv_i] = -4.5
    cols["vv"][conv_i] = 0.9
    thermo_i = 34                                 # 热力具备但无强上升 -> 空心标记
    cols["cape"][thermo_i] = 1500.0
    cols["lifted_index"][thermo_i] = -3.0
    cols["vv"][thermo_i] = 0.01
    gust_i = 44
    cols["wind_gusts_10m"][gust_i] = 18.0        # m/s ~ 35 kt

    draw_v2(dist, levels, mats, cols, terrain, wpts, wd,
            "SELFTEST synthetic", out_png)

    # ---------------- 断言 ----------------
    U, V = v1.wind_uv(mats["WS"], mats["WD"])
    score = icing_score_grid(mats["T"], mats["RH"], mats["CC"])
    Ri, _ = richardson_grid(mats["T"], mats["GH"], U, V, levels)
    VWS = vws_grid(U, V, mats["GH"])
    conv, thermo, gust = column_flags(cols)

    # 1. 积冰只出现在 -20 ~ 0 C 区间
    hit = np.isfinite(score) & (score > ICING_BINS[0])
    assert np.all((mats["T"][hit] >= -20) & (mats["T"][hit] <= 0)), \
        "积冰分值出现在 -20~0C 区间之外"
    assert hit.any(), "合成云区未触发任何积冰分级, 自测场设计有误"

    # 2. 急流层 Ri 小 (K-H 不稳定), 低层稳定弱风层 Ri 大
    jet_row = int(np.argmin(np.abs(gh0 - 10500)))
    low_row = int(np.argmin(np.abs(gh0 - 1500)))
    ri_jet = np.nanmin(Ri[jet_row - 1:jet_row + 2, 20:40])
    ri_low = np.nanmedian(Ri[low_row, 20:40])
    assert ri_jet < RI_UNSTABLE, f"急流层 Ri={ri_jet:.2f} 未落入不稳定档"
    assert ri_low > RI_MARGINAL, f"低层稳定区 Ri={ri_low:.2f} 未大于 1"

    # 3. 纯转向切变: 风速标量差为 0, 矢量法仍须给出正切变
    assert np.allclose(np.diff(mats["WS"][:, turn_col]), 0, atol=1e-9), \
        "自测场纯转向列的风速不恒定"
    assert np.nanmin(VWS[:, turn_col]) > 0, "矢量法未能检出纯转向切变"

    # 4. 地下格点诊断值全为 NaN
    below = mats["GH"] < terrain[None, :]
    assert np.all(np.isnan(score[below])), "地下格点积冰分值未掩蔽"

    # 5. 列标记只在设定列命中, 且两级互斥 (全条件列不重复计入热力级)
    assert conv[conv_i] and conv.sum() == 1, "对流全条件标记未按预期命中唯一列"
    assert thermo[thermo_i] and thermo.sum() == 1, "对流热力级标记未按预期命中唯一列"
    assert not thermo[conv_i], "全条件列被重复计入热力级, 两级未互斥"
    assert gust[gust_i] and gust.sum() == 1, "阵风标记未按预期命中唯一列"

    print(f"  积冰命中格点 {int(hit.sum())} 个; 急流 Ri={ri_jet:.2f}; "
          f"低层 Ri={ri_low:.1f}; 转向切变 min={np.nanmin(VWS[:, turn_col]):.5f} s^-1")
    print("=== SELFTEST V2 全部断言通过 ===")


# ======================================================================
# 6. main
# ======================================================================
INFLIGHT_MAX_AGE_MIN = 45      # 末报文距今超过该值即视为已落地
PROJ_MATCH_KM = 60.0           # ADS-B 点投影到计划航路轴的最大容许偏离
# 离场 SID 未汇入计划航路: 最近邻落在起点附近且残差偏大时, 禁止把机位钉在 0 km
JOIN_RESID_KM = 15.0           # 到计划轴残差超过该值, 视为未汇合
JOIN_NEAR_X_KM = 100.0         # 最近邻计划里程仍在起飞端窗口内才走 SID 分支
PLAN_DIR = PROJECT_DIR / "plans"
# 复盘模式取的是已飞航班的过去时段数据, 内容不再变化, 没有理由沿用 1 小时 TTL
# 每次重取 —— 这既拖慢复盘也是 API 配额的主要浪费来源
CACHE_TTL_ARCHIVE_S = 30 * 86400


def parse_args(argv=None):
    ap = argparse.ArgumentParser(description="航路威胁剖面 V2 (积冰/颠簸/风切变)")
    ap.add_argument("input", nargs="?", type=Path, default=IDE_INPUT_FILE,
                    help=f"ADS-B 轨迹 CSV 或导航点文件; 默认 {IDE_INPUT_FILE}")
    ap.add_argument("--waypoints", type=Path, default=IDE_WAYPOINTS_FILE,
                    help="导航点文件 (飞行中场景必需: 剩余航段几何取自它)")
    ap.add_argument("--mode", choices=["plan", "inflight", "review"],
                    help="场景; 缺省按输入自动判定")
    ap.add_argument("--dep", help="起飞前场景的离场时刻 ISO, 如 2026-08-04T13:15Z")
    ap.add_argument("--gs", type=float, default=450.0, help="假定地速 kt")
    ap.add_argument("--now", help="飞行中场景演示用: 把 ADS-B 截断到该 ISO 时刻")
    ap.add_argument("--aircraft", default="b738", choices=sorted(adv.AIRCRAFT),
                    help="机型档 (升限/巡航带/爬降梯度)")
    ap.add_argument("--options", type=int, default=0,
                    help="建议条数; 0 = 按场景默认 (起飞前 3, 其余 1)")
    ap.add_argument("--icon", action="store_true",
                    help="叠加 ICON 对流云顶/云底 (额外一次 API 请求)")
    ap.add_argument("--selftest", action="store_true", help="离线自测, 不请求 API")
    ap.add_argument("--no-cache", action="store_true", help="禁用响应缓存")
    ap.add_argument("-o", "--output", type=Path, help="输出 PNG 路径")
    return ap.parse_args(argv)


def _parse_iso(s):
    """接受 ...Z / ...+00:00 / 无时区 (按 UTC 解释)"""
    t = _dt.datetime.fromisoformat(str(s).strip().replace("Z", "+00:00"))
    return t if t.tzinfo else t.replace(tzinfo=_dt.timezone.utc)


def _now():
    return _dt.datetime.now(_dt.timezone.utc)


def _bearing(lat1, lon1, lat2, lon2):
    """大圆起始真航线角, 用于选东向/西向高度层集"""
    p1, p2 = np.radians([lat1, lat2])
    dl = np.radians(lon2 - lon1)
    return float((np.degrees(np.arctan2(
        np.sin(dl) * np.cos(p2),
        np.cos(p1) * np.sin(p2) - np.sin(p1) * np.cos(p2) * np.cos(dl))) + 360)
        % 360)


def _forecast_days(last_dt):
    """[R2] 覆盖到 last_dt 所需的预报天数; 写死 2 会让 --dep 指定后天时缺数据"""
    days = (last_dt.date() - _now().date()).days
    return int(max(2, min(16, days + 2)))


def project_track(track, r_lat, r_lon):
    """把 ADS-B 轨迹投影到计划航路轴: 逐航路列取最近的轨迹点。
    返回 (偏离 km, 过点 epoch, 高度 m) 三条与航路列同长的序列。"""
    t_lat = np.array([p["lat"] for p in track])
    t_lon = np.array([p["lon"] for p in track])
    t_ep = np.array([p["t"] for p in track], float)
    t_al = np.array([p["alt_m"] for p in track], float)
    n = len(r_lat)
    dmin, ep, al = np.empty(n), np.empty(n), np.empty(n)
    for j in range(n):
        d = v1.haversine_km(r_lat[j], r_lon[j], t_lat, t_lon)
        k = int(np.argmin(d))
        dmin[j], ep[j], al[j] = d[k], t_ep[k], t_al[k]
    return dmin, ep, al


def _along_track_km(track):
    """ADS-B 沿迹累积距离 (km), 起点为掐地后首个空中点。"""
    lat = np.array([p["lat"] for p in track], float)
    lon = np.array([p["lon"] for p in track], float)
    if len(lat) < 2:
        return np.zeros(len(lat))
    seg = v1.haversine_km(lat[:-1], lon[:-1], lat[1:], lon[1:])
    return np.concatenate([[0.0], np.cumsum(np.asarray(seg, float))])


def _sid_not_joined(residual_km, x_nearest):
    """离场 SID 尚未汇入计划航路。

    最近邻落在起飞端窗口内且到计划轴残差偏大 → 未汇合。
    中段旁偏 (x 已较大) 不走此分支, 仍用最近邻投影。
    """
    return residual_km > JOIN_RESID_KM and x_nearest < JOIN_NEAR_X_KM


def _pin_profile_start(opts, x_now, alt_now):
    """建议剖面钉在当前机位: advisor 的 j0=searchsorted 可能落在下一采样列,
    左端与 now 标记之间会留空。在每条 option 前端插入 (x_now, alt_now)。"""
    x_now, alt_now = float(x_now), float(alt_now)
    out = []
    for o in opts:
        d = np.asarray(o["dist"], float)
        a = np.asarray(o["alt"], float)
        if len(d) == 0 or abs(d[0] - x_now) < 0.05:
            out.append(o)
            continue
        if d[0] < x_now - 0.05:
            # 不应出现: recommend(start=) 已裁掉左侧; 兜底再裁一次
            m = d >= x_now - 1e-6
            d, a = d[m], a[m]
            if len(d) == 0:
                out.append(o)
                continue
        o = dict(o)
        o["dist"] = np.concatenate([[x_now], d])
        o["alt"] = np.concatenate([[alt_now], a])
        out.append(o)
    return out


def save_plan(route_key, dep_dt, opts, notes, meta):
    """[I4] 场景①落盘, 供事后作真·事前对照 (只存数字, 不存图)"""
    PLAN_DIR.mkdir(exist_ok=True)
    fp = PLAN_DIR / f"route_plan_{route_key}_{dep_dt.date().isoformat()}.json"
    body = {"route": route_key, "dep_utc": dep_dt.isoformat(),
            "generated_utc": _now().isoformat(), "notes": notes, "meta": meta,
            "options": [{k: o[k] for k in
                         ("label", "levels", "score", "turb_severe",
                          "turb_moderate", "icing_mod_plus", "reason")}
                        for o in opts]}
    with open(fp, "w", encoding="utf-8") as f:
        json.dump(body, f, ensure_ascii=False, indent=1)
    print(f"[plan] 已落盘事前计划: {fp}")


def load_plan(route_key, flight_date):
    fp = PLAN_DIR / f"route_plan_{route_key}_{flight_date.isoformat()}.json"
    if not fp.is_file():
        return None
    with open(fp, encoding="utf-8") as f:
        return json.load(f)


def _time_params_for(track_dates, use_hist):
    d0, d1 = track_dates
    if use_hist:
        return {"start_date": d0.isoformat(), "end_date": d1.isoformat(),
                "models": "gfs_seamless"}, HIST_URL, "v2hist"
    age = (_now().date() - d1).days
    return ({"past_days": max(0, min(age + 2, 92)), "forecast_days": 2,
             "models": "ncep_gfs_seamless"}, GFS_URL, "v2fc")


def _prepare(lats, lons, epochs, tp, url, tag, label):
    """取数 -> 单位断言 -> 时间对齐 -> 矩阵 -> 地形掩蔽 -> 诊断场 (三场景共用)"""
    data = fetch_all(lats, lons, tp, url, tag)
    probe = [lv for lv in ALL_LEVELS
             if f"geopotential_height_{lv}hPa" in data[0]["hourly"]]
    assert_units_v2(data, probe)
    idx, used = v1.actual_time_indices(data[0]["hourly"]["time"], epochs)
    print(f"[{label}] 覆盖时次: {used}")
    levels, mats, cols = build_matrices_v2(data, idx)
    print(f"有效气压层 {len(levels)} 层: {levels[0]}-{levels[-1]} hPa")
    terrain = v1.fetch_terrain(lats, lons)
    mats = v1.mask_subterrain(mats, terrain)
    mats["CC"] = np.where(mats["GH"] < terrain[None, :], np.nan, mats["CC"])
    hz = compute_hazards(mats, cols, levels)
    return idx, used, levels, mats, cols, terrain, hz


def _icon_for(args, lats, lons, tp, idx):
    if not args.icon:
        return None
    resp = fetch_icon(lats, lons, tp)
    if not resp:
        return None
    return {k: np.array([_grab(p["hourly"], f"convective_cloud_{k}", int(idx[j]))
                         for j, p in enumerate(resp)]) for k in ("top", "base")}


def _advise(args, dist, terrain, hz, lats, lons, n_default, start=None):
    """调用优化器; 对流告警并入 notes ([I2] 高度调整不可规避, 必须单独说明)"""
    n = args.options if args.options > 0 else n_default
    opts, notes = adv.recommend(
        dist, terrain, hz, _bearing(lats[0], lons[0], lats[-1], lons[-1]),
        float(terrain[0]), float(terrain[-1]), aircraft=args.aircraft,
        n_options=n, start=start)
    warn = adv.convective_warning(dist, hz["conv_flag"], hz["thermo_flag"])
    if warn:
        notes.insert(0, warn)
    print(f"[建议] 主推荐 {opts[0]['label']}: {opts[0].get('reason', '')}")
    for o in opts[1:]:
        print(f"       备选 {o['label']} (综合暴露 +{o['delta']:.0f})")
    for nt in notes:
        print(f"       注: {nt}")
    return opts, notes


def _route_key(wpts):
    return f"{wpts[0]['code']}-{wpts[-1]['code']}"


# ---------------------------------------------------------------- 场景①
def run_plan(args):
    wp_file = args.waypoints if v1.is_adsb_csv(args.input) else args.input
    wpts = v1.parse_waypoint_table(wp_file)
    print(f"[plan] 导航点 {len(wpts)} 个: {wpts[0]['code']} -> {wpts[-1]['code']}")
    dist, lats, lons, wp_dist = v1.build_route_samples(wpts, SAMPLE_STEP_KM)

    dep = (_parse_iso(args.dep) if args.dep else
           (_now() + _dt.timedelta(hours=1)).replace(minute=0, second=0,
                                                     microsecond=0))
    gs_kmh = args.gs * 1.852
    hrs = dist / gs_kmh
    # [R1] ETO 合成绝对 epoch 后交给 actual_time_indices; 按小时数对齐会在跨日时错取
    epochs = dep.timestamp() + hrs * 3600.0
    arrive = dep + _dt.timedelta(hours=float(hrs[-1]))
    print(f"[plan] 航路 {dist[-1]:.0f} km / {len(dist)} 点, "
          f"离场 {dep:%Y-%m-%d %H:%M}Z, 预计到达 {arrive:%H:%M}Z "
          f"(GS {args.gs:.0f}kt)")

    tp = {"forecast_days": _forecast_days(arrive), "models": "ncep_gfs_seamless"}
    if dep < _now():
        tp["past_days"] = int(min(92, (_now().date() - dep.date()).days + 1))
    idx, used, levels, mats, cols, terrain, hz = _prepare(
        lats, lons, epochs, tp, GFS_URL, "v2plan", "ETO 时刻取数")

    opts, notes = _advise(args, dist, terrain, hz, lats, lons, 3)
    save_plan(_route_key(wpts), dep, opts, notes,
              {"gs_kt": args.gs, "aircraft": args.aircraft,
               "wx_times": [used[0], used[-1]]})

    draw_v2(dist, levels, mats, cols, terrain, wpts, wp_dist,
            f"DEP {dep:%m-%d %H:%M}Z  ETO {used[0][11:]}-{used[-1][11:]}Z  "
            f"GS {args.gs:.0f}kt  retrieved {_now():%m-%d %H:%M}Z",
            args.output or IDE_OUTPUT_FILE,
            route_title=f"{wpts[0]['code']}→{wpts[-1]['code']}  "
                        f"{L('起飞前', 'PRE-FLIGHT')}",
            icon=_icon_for(args, lats, lons, tp, idx), hz=hz,
            options=opts, notes=notes)


# ---------------------------------------------------------------- 场景②
def run_inflight(args):
    track = v1.parse_adsb_track(args.input)
    if args.now:
        cut = _parse_iso(args.now)
        track = [p for p in track if p["t"] <= cut.timestamp()]
        if len(track) < 10:
            raise RuntimeError(f"--now {args.now} 之前的空中报文不足 10 个")
        print(f"[inflight] 演示: ADS-B 截断至 {cut:%Y-%m-%d %H:%M}Z, "
              f"余 {len(track)} 点")
    # 参考时刻取【末报文时刻】而非墙钟时间: 位置来自末报文, 若用墙钟推算剩余航段,
    # 等于假设飞机在数据延迟期间原地不动, 前后不自洽。数据延迟另行标注。
    now_dt = _dt.datetime.fromtimestamp(track[-1]["t"], _dt.timezone.utc)
    lag_min = (_now() - now_dt).total_seconds() / 60.0
    if lag_min > 2:
        print(f"[inflight] ADS-B 数据延迟 {lag_min:.0f} min "
              f"(末报文 {now_dt:%H:%M}Z), 建议按该时刻的位置给出")
    if not (args.waypoints and args.waypoints.is_file()):
        raise FileNotFoundError(
            "飞行中场景需要导航点文件: 剩余航段的几何取自计划航路 (--waypoints)")
    wpts = v1.parse_waypoint_table(args.waypoints)
    dist, lats, lons, wp_dist = v1.build_route_samples(wpts, SAMPLE_STEP_KM)

    # [I3] 统一到计划航路距离轴: 已飞段由 ADS-B 投影得到, 剩余段几何天然存在。
    # 当前位置取【最后一个报文】的投影, 而不是"匹配上的最远列" —— 离场爬升段
    # 飞机常在 SID 上背离航路, 后者会把当前高度取成航路起点附近的低空值。
    #
    # [I5] SID 未汇合: 最近邻常塌到 VHHH@0 km, 却带着已爬升高度, 图上像「机场
    # 上空 3500 m」。未汇合时:
    #   - 绿线 = 沿迹实际高度 (起飞端示意, 非计划进度)
    #   - 蓝线/建议 = 从当前机位起的剩余计划剖面, 不再从 VHHH@0 重画整段爬升
    #   - 底图气象仍沿完整计划轴取数 (威胁场要覆盖全程)
    dmin, ep, al = project_track(track, lats, lons)
    d_last = v1.haversine_km(track[-1]["lat"], track[-1]["lon"],
                             np.asarray(lats, float), np.asarray(lons, float))
    j_nn = int(np.argmin(d_last))
    residual = float(d_last[j_nn])
    x_nn = float(dist[j_nn])
    alt_now = float(track[-1]["alt_m"])
    t_cum = _along_track_km(track)
    t_alt = np.array([p["alt_m"] for p in track], float)
    if residual > PROJ_MATCH_KM:
        raise RuntimeError(
            f"当前位置距该航路最近点 {residual:.0f} km, 超过 "
            f"{PROJ_MATCH_KM:.0f} km —— 请检查是否配错了航路文件")

    not_joined = _sid_not_joined(residual, x_nn)
    if not_joined:
        flown = np.zeros(len(dist), dtype=bool)
        # 沿迹里程作起飞端进度代理, 供机位标记 + 蓝线起点; 不是计划轴真进度
        marker_x = float(min(t_cum[-1], JOIN_NEAR_X_KM)) if len(t_cum) else 0.0
        x_now = marker_x
        now_lab = L(f"SID未汇合 {alt_now:.0f}m 残差{residual:.0f}km",
                    f"SID unjoined {alt_now:.0f}m off {residual:.0f}km")
        act_x = np.minimum(t_cum, JOIN_NEAR_X_KM) if len(t_cum) else t_cum
        actual_profile = (act_x, t_alt) if len(t_cum) >= 2 else None
        print(f"[inflight] SID/未汇合: 距计划轴 {residual:.0f} km "
              f"(最近邻计划里程 {x_nn:.0f} km), 沿迹 {float(t_cum[-1]):.0f} km "
              f"@ {alt_now:.0f} m; 绿线=沿迹, 蓝线/建议自 {marker_x:.0f} km 起")
    else:
        x_now = x_nn
        flown = (dmin <= PROJ_MATCH_KM) & (ep <= now_dt.timestamp() + 60)
        j_cut = int(np.searchsorted(dist, x_now))
        flown[j_cut + 1:] = False           # 当前位置之后一律按未飞处理
        marker_x = x_now
        now_lab = L(f"当前 {alt_now:.0f}m {now_dt:%H:%M}Z",
                    f"now {alt_now:.0f}m")
        if j_cut >= 1:
            actual_profile = (dist[:j_cut + 1], al[:j_cut + 1])
        elif len(t_cum) >= 2:
            # 刚离地、最近邻仍在 0: 仍画沿迹绿线, 避免绿线消失
            actual_profile = (t_cum, t_alt)
        else:
            actual_profile = None

    k = min(6, len(track))
    seg = float(v1.haversine_km(track[-k]["lat"], track[-k]["lon"],
                                track[-1]["lat"], track[-1]["lon"]))
    dt_h = max(1e-6, (track[-1]["t"] - track[-k]["t"]) / 3600.0)
    gs_kmh = seg / dt_h if seg > 1.0 else args.gs * 1.852
    print(f"[inflight] 当前 {x_now:.0f} km / {alt_now:.0f} m @ {now_dt:%H:%M}Z"
          f"{' (SID未汇合·沿迹代理)' if not_joined else ''}, "
          f"实测地速 {gs_kmh / 1.852:.0f} kt, 剩余 {dist[-1] - x_now:.0f} km")

    # 未汇合: 计划轴上尚无真实已飞列, 全程按「从现在起飞剩余」给气象时次;
    # 建议剖面的裁剪由 start=(x_now, alt_now) 负责, 与 epoch 起点解耦。
    if not_joined:
        epochs = np.full(len(dist), now_dt.timestamp()) + (dist - x_now) / gs_kmh * 3600.0
        # 起飞端 dist < x_now 的列会得到过去时刻: 钳到 now, 避免历史空洞
        epochs = np.maximum(epochs, now_dt.timestamp())
    else:
        epochs = np.where(flown, ep,
                          now_dt.timestamp() + (dist - x_now) / gs_kmh * 3600.0)
    t0 = _dt.datetime.fromtimestamp(float(np.min(epochs)), _dt.timezone.utc)
    t1 = _dt.datetime.fromtimestamp(float(np.max(epochs)), _dt.timezone.utc)
    tp = {"past_days": int(min(92, max(1, (_now().date() - t0.date()).days + 1))),
          "forecast_days": _forecast_days(t1),
          "models": "ncep_gfs_seamless"}
    idx, used, levels, mats, cols, terrain, hz = _prepare(
        lats, lons, epochs, tp, GFS_URL, "v2infl", "已飞实际+剩余推算")

    # 蓝线/高度建议: 一律从当前机位起, 不再从机场重画爬升段
    opts, notes = _advise(args, dist, terrain, hz, lats, lons, 1,
                          start=(x_now, alt_now))
    opts = _pin_profile_start(opts, x_now, alt_now)
    if not_joined:
        notes.insert(0, L(
            f"离场 SID 尚未汇入计划航路 (距轴 {residual:.0f} km); "
            f"绿线=沿迹实际, 蓝线=自当前位置起的剩余建议 (非从 VHHH 重画)",
            f"SID not joined (off-axis {residual:.0f} km); "
            f"green=along-track, blue=remaining advise from now"))
    cs = track[0].get("callsign") or "ADS-B"
    draw_v2(dist, levels, mats, cols, terrain, wpts, wp_dist,
            f"POS {now_dt:%m-%d %H:%M}Z"
            + (f" (+{lag_min:.0f}min lag)" if lag_min > 2 else "")
            + f"  GS {gs_kmh / 1.852:.0f}kt  retrieved {_now():%m-%d %H:%M}Z",
            args.output or IDE_OUTPUT_FILE,
            route_title=f"{wpts[0]['code']}→{wpts[-1]['code']}  {cs}  "
                        f"{L('飞行中', 'IN-FLIGHT')}",
            actual_profile=actual_profile,
            icon=_icon_for(args, lats, lons, tp, idx), hz=hz,
            options=opts, notes=notes,
            now_marker=(marker_x, alt_now, now_lab))


# ---------------------------------------------------------------- 场景③
def run_review(args):
    if v1.CACHE_TTL_S > 0:              # --no-cache 时不覆盖
        v1.CACHE_TTL_S = CACHE_TTL_ARCHIVE_S
    track = v1.parse_adsb_track(args.input)
    cs = track[0]["callsign"] or "ADS-B"
    dist, lats, lons, s_epochs, full = v1.build_track_samples(
        track, SAMPLE_STEP_KM)
    print(f"[review] 航迹总长 {dist[-1]:.0f} km, 气象采样 {len(dist)} 点")

    d0 = _dt.datetime.fromtimestamp(track[0]["t"], _dt.timezone.utc).date()
    d1 = _dt.datetime.fromtimestamp(track[-1]["t"], _dt.timezone.utc).date()
    age = (_now().date() - d1).days
    tp, url, tag = _time_params_for((d0, d1), age >= v1.HIST_MIN_AGE_D)
    if url is HIST_URL:
        print(f"[review] 航班日期 {d0} 距今 {age} 天, 使用历史预报存档 API")
    idx, used, levels, mats, cols, terrain, hz = _prepare(
        lats, lons, s_epochs, tp, url, tag, "实际过点时刻取数")

    opts, notes = _advise(args, dist, terrain, hz, lats, lons, 1)
    opts[0]["label"] += L(" (事后最优)", " (hindsight)")

    # [R9] 实际航迹暴露量: 把 ADS-B 高度代入同一积分
    act = adv.exposure_of(np.interp(dist, full["cum"], full["alt"]), dist, hz)
    notes.append(L(
        f"实际飞行: 重颠簸 {act['turb_severe']:.0f} km、"
        f"颠簸 {act['turb_moderate']:.0f} km、"
        f"中度以上积冰 {act['icing_mod_plus']:.0f} km (综合 {act['score']:.0f})",
        f"actual exposure: {act['score']:.0f}"))

    wpts = None
    if args.waypoints and args.waypoints.is_file():
        wpts = v1.parse_waypoint_table(args.waypoints)
        # [I4] 事前计划对照只比数字: 两者距离轴不同源, 叠线是几何谎言
        pre = load_plan(_route_key(wpts), d0)
        if pre and pre.get("options"):
            p0 = pre["options"][0]
            notes.append(L(
                f"事前计划 ({pre['generated_utc'][:16]}Z 生成) {p0['label']}: "
                f"综合 {p0['score']:.0f} —— 与实际非同一距离轴, 仅作数字对照",
                f"pre-flight plan {p0['label']}: {p0['score']:.0f}"))

    t_off, t_on = track[0]["utc"][11:16], track[-1]["utc"][11:16]
    wp_ticks = (v1.match_waypoints_to_track(wpts, full["cum"], full["lat"],
                                            full["lon"], v1.WP_MATCH_KM)
                if wpts else [])
    end = float(dist[-1])
    head = L(f"起飞{t_off}Z", f"T/O {t_off}Z")
    tail = L(f"末报{t_on}Z", f"last {t_on}Z")
    if wp_ticks and wp_ticks[0][0] < 20:
        head, wp_ticks = f"{wp_ticks[0][1]} {head}", wp_ticks[1:]
    if wp_ticks and end - wp_ticks[-1][0] < 20:
        tail, wp_ticks = f"{wp_ticks[-1][1]} {tail}", wp_ticks[:-1]
    ticks = [(0.0, head)] + wp_ticks + [(end, tail)]

    draw_v2(dist, levels, mats, cols, terrain,
            [{"code": c, "name": c, "lat": 0, "lon": 0} for _, c in ticks],
            np.array([d for d, _ in ticks]),
            f"{d0} ATO {t_off}-{t_on}Z (ADS-B)  retrieved {_now():%m-%d %H:%M}Z",
            args.output or IDE_OUTPUT_FILE,
            route_title=(f"{wpts[0]['code']}→{wpts[-1]['code']}  " if wpts
                         else "") + f"{cs}  {L('飞行后', 'POST-FLIGHT')}",
            actual_profile=(full["cum"], full["alt"]),
            icon=_icon_for(args, lats, lons, tp, idx), hz=hz,
            options=opts, notes=notes)


def detect_mode(args):
    """非 ADS-B 输入 -> plan; 末报文新鲜且仍在空中 -> inflight; 其余 -> review"""
    if not v1.is_adsb_csv(args.input):
        return "plan"
    if args.now:
        return "inflight"
    track = v1.parse_adsb_track(args.input)
    age_min = (_now().timestamp() - track[-1]["t"]) / 60.0
    return "inflight" if (0 <= age_min <= INFLIGHT_MAX_AGE_MIN
                          and track[-1]["alt_m"] > 300) else "review"


def main(argv=None):
    args = parse_args(argv)
    if args.selftest:
        selftest(args.output or IDE_SELFTEST_OUTPUT_FILE)
        return
    if args.no_cache:
        v1.CACHE_TTL_S = -1
    if not args.input.is_file():
        raise FileNotFoundError(f"输入文件不存在: {args.input}")
    mode = args.mode or detect_mode(args)
    print(f"=== 场景: {mode} ===")
    {"plan": run_plan, "inflight": run_inflight,
     "review": run_review}[mode](args)


if __name__ == "__main__":
    main()
