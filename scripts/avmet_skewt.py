#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
avmet_skewt —— Skew-T log-P 探空图（MetPy 复杂版式 · 航空增强版）
==================================================================
固定地点、固定时刻的大气垂直廓线【快照】+ 热力学诊断，面向航空（积冰 / 颠簸 /
对流 / 云顶 / 高空风）。版式参考 MetPy 官方 "Advanced Sounding With Complex Layout"。

布局：
  - 左：Skew-T —— 温度 T / 露点 Td / 湿球温度 Tw / 抬升气块路径；CAPE/CIN 阴影；
        LCL；干/湿绝热与等饱和混合比背景线；右侧风羽；
        并在右缘直接标注关键技能层：0°C(FZL) / −20°C / LCL / LFC / EL，
        以及飞行高度层 FL100/180/240/340 参考线。
  - 中（窄条）：推断温度平流（°C/hr，红=暖平流 WAA，蓝=冷平流 CAA）—— 单站由风随高
        度转向 + 热成风关系推得，用于判断暖湿平流（层状云/积冰）或冷平流（不稳定）。
  - 右上：Hodograph —— 按 AGL 高度分段着色（0-3 红 / 3-6 绿 / 6-9 橙 / 9-12 青）+
        Bunkers 风暴运动 RM/LM/MW。
  - 右下：诊断指数面板（三栏）
        热力/不稳定：SBCAPE / SBCIN / MUCAPE / MLCAPE / DCAPE / LI / SI / K / TT
        高度/水汽/积冰：LCL / LFC / EL / 0°C高度 / −20°C高度 / WBZ / PW / 两个递减率
        动力/切变：0-1/0-3/0-6 km 整层切变、0-1/0-3 km SRH

相对 SPC/SHARPpy 全要素探空，本工具【刻意不做】美国强对流/龙卷专用件
（STP、SARS 探空相似、SHIP、EF 级龙卷概率、Critical Angle、Supercell Composite、
Corfidi 矢量等）——它们服务于龙卷/冰雹预警，对中国通航/签派价值低且易因缺有效层失效；
本工具聚焦跨任务通用诊断 + 航空危害（积冰带高度、下击暴流 DCAPE、云顶 EL、温度平流、湿球零度）。

对照「时间-气压剖面图（avmet_xsection.py）」：剖面图定位威胁时间窗，本图诊断某一时刻。

数据：Open-Meteo（默认 gfs_seamless；本图不需 vertical_velocity，可 --model ecmwf_ifs 取更高质量廓线）。
依赖：pip install metpy matplotlib numpy
用法：
    python avmet_skewt.py --location ZULZ --date 2026-05-28 --hour 0 --save
"""

import argparse
from datetime import date as _date, timedelta

import numpy as np

import avmet_core as core

# ============================ CONFIG ============================
LEVELS = [1000, 975, 950, 925, 900, 850, 800, 700, 600, 500,
          400, 300, 250, 200, 150, 100]

OMEGA = 7.292115e-5      # 地球自转角速度 (rad/s)
G = 9.80665

# 飞行高度层参考（标准大气气压，hPa）
FL_MARKS = {"FL100": 100, "FL180": 180, "FL240": 240, "FL340": 340}
# 积冰相关温度层
ICE_LEVELS = [0, -20]

DEFAULT_HOUR = 0
SHOW = True
SAVE = False


# ------------------------------ 取数 ------------------------------
def fetch(location, day, hour, model):
    lat, lon, label, meta = core.resolve_location(location)
    dat = core.fetch_pressure_hourly(
        lat, lon, day, day, LEVELS,
        variables=["temperature", "dew_point", "wind_speed",
                   "wind_direction", "geopotential_height"],
        surface_vars=["temperature_2m", "surface_pressure"],
        model=model)

    V = dat["vars"]; h = hour
    levs, T, Td, ws, wd, z = [], [], [], [], [], []
    for j, lev in enumerate(LEVELS):
        t = V["temperature"][j, h]
        if not np.isfinite(t):
            continue
        td = V["dew_point"][j, h]
        levs.append(lev); T.append(t)
        Td.append(td if np.isfinite(td) else np.nan)
        ws.append(V["wind_speed"][j, h] if np.isfinite(V["wind_speed"][j, h]) else np.nan)
        wd.append(V["wind_direction"][j, h] if np.isfinite(V["wind_direction"][j, h]) else np.nan)
        z.append(V["geopotential_height"][j, h] if np.isfinite(V["geopotential_height"][j, h]) else np.nan)

    surf = dat["surface"]
    sfc_p = surf.get("surface_pressure", [None])[h] if surf.get("surface_pressure") else None
    sfc_t = surf.get("temperature_2m", [None])[h] if surf.get("temperature_2m") else None
    return {
        "levels": np.array(levs, float), "T": np.array(T, float),
        "Td": np.array(Td, float), "ws": np.array(ws, float),
        "wd": np.array(wd, float), "z": np.array(z, float),
        "sfc_p": sfc_p, "sfc_t": sfc_t,
        "label": label, "meta": meta, "model": dat["model"],
        "lat": dat["lat"], "lon": dat["lon"], "elevation": dat["elevation"],
    }


# ====================== 纯 numpy 分析（已离线验证） ======================
def _m(q, idx=None):
    try:
        v = np.atleast_1d(np.asarray(getattr(q, "magnitude", q), dtype=float))
        return float(v[idx if idx is not None else 0])
    except Exception:
        return float("nan")


def _arr(q):
    return np.atleast_1d(np.asarray(getattr(q, "magnitude", q), dtype=float))


def level_crossing_height(levels, T, z, thresh, warm_above=True):
    """T 首次穿越 thresh 的 (气压hPa, 高度m)。warm_above=True：由暖到冷穿越。"""
    for i in range(len(T) - 1):
        a, b = T[i], T[i + 1]
        if not (np.isfinite(a) and np.isfinite(b)):
            continue
        hit = (a > thresh >= b) if warm_above else (a < thresh <= b)
        if hit:
            f = (a - thresh) / max(abs(a - b), 1e-6)
            p = levels[i] * (levels[i + 1] / levels[i]) ** f
            zz = z[i] + f * (z[i + 1] - z[i])
            return p, zz
    return None, None


def lapse_rate(z, T, z0, z1):
    """z0..z1 (m, MSL) 层平均温度直减率 °C/km（正=随高降温）。"""
    zz, TT = np.asarray(z, float), np.asarray(T, float)
    ok = np.isfinite(zz) & np.isfinite(TT)
    if ok.sum() < 2:
        return float("nan")
    zz, TT = zz[ok], TT[ok]
    order = np.argsort(zz)
    zz, TT = zz[order], TT[order]
    t0, t1 = np.interp(z0, zz, TT), np.interp(z1, zz, TT)
    return (t0 - t1) / ((z1 - z0) / 1000.0)


def z_at_p(levels, z, p_target):
    """由 (气压, 高度) 反查目标气压处高度 (m)。"""
    if p_target is None or not np.isfinite(p_target):
        return float("nan")
    lv, zz = np.asarray(levels, float), np.asarray(z, float)
    ok = np.isfinite(lv) & np.isfinite(zz)
    if ok.sum() < 2:
        return float("nan")
    lv, zz = lv[ok][::-1], zz[ok][::-1]   # 气压升序
    return float(np.interp(p_target, lv, zz))


def inferred_temp_advection(levels, T_C, u, v, z, lat_deg):
    """单站推断温度平流 °C/hr（正=暖平流, 负=冷平流），基于热成风关系。
       已离线验证：风随高度顺转→暖平流、逆转→冷平流。返回 (p_mid, adv)。"""
    f = 2 * OMEGA * np.sin(np.radians(lat_deg))
    if abs(f) < 1e-5:
        f = (1e-5 if f >= 0 else -1e-5)
    pm, adv = [], []
    for i in range(len(levels) - 1):
        dz = z[i + 1] - z[i]
        if not np.isfinite(dz) or abs(dz) < 1:
            continue
        if not all(np.isfinite([u[i], u[i+1], v[i], v[i+1], T_C[i], T_C[i+1]])):
            continue
        dudz = (u[i + 1] - u[i]) / dz
        dvdz = (v[i + 1] - v[i]) / dz
        um, vm = 0.5 * (u[i] + u[i + 1]), 0.5 * (v[i] + v[i + 1])
        Tm = 0.5 * (T_C[i] + T_C[i + 1]) + 273.15
        pm.append(np.sqrt(levels[i] * levels[i + 1]))
        adv.append(-(f * Tm / G) * (um * dvdz - vm * dudz) * 3600.0)
    return np.array(pm), np.array(adv)


def detect_warm_nose(levels, T, sfc_t=None):
    """地面（近）冰点以下、其上存在暖层(T>0) → 冻雨/冰粒（严重积冰）征兆。
       返回暖层底气压 hPa 或 None。"""
    if len(T) == 0:
        return None
    base_t = sfc_t if (sfc_t is not None and np.isfinite(sfc_t)) else T[0]
    if base_t > 2.0:
        return None
    for i in range(1, len(T)):
        if np.isfinite(T[i]) and T[i] > 0:
            return levels[i]
    return None


def fl_to_hpa(fl):
    m = fl * 100.0 * 0.3048
    return 1013.25 * (1 - 2.25577e-5 * m) ** 5.25588


# ------------------------------ 出图 ------------------------------
def make_skewt(dat, show=True, save_path=None):
    try:
        import matplotlib
        if not show:
            matplotlib.use("Agg")
        import matplotlib.pyplot as plt
        import matplotlib.transforms as mtransforms
        from matplotlib.patches import Rectangle
        from matplotlib.ticker import NullFormatter
        import metpy.calc as mpcalc
        from metpy.plots import SkewT, Hodograph
        from metpy.units import units
    except Exception as e:
        print("[FAIL] 需要 MetPy 环境：pip install metpy matplotlib numpy")
        print(f"       ({type(e).__name__}: {e})")
        return None

    core.setup_cjk()
    TH = core.THEME
    elev = float(dat.get("elevation", 0) or 0)

    # --- 数据清洗 ---
    levels, T, Td = dat["levels"], dat["T"], dat["Td"]
    ws, wd, z = dat["ws"], dat["wd"], dat["z"]
    Td = np.where(~np.isfinite(Td), T - 2.0, Td)        # 缺测保守回填（非 T-30）

    if dat.get("sfc_p"):
        keep = levels <= float(dat["sfc_p"]) + 5.0
        if keep.sum() >= 4:
            levels, T, Td, ws, wd, z = (a[keep] for a in (levels, T, Td, ws, wd, z))
    order = np.argsort(-levels)
    levels, T, Td, ws, wd, z = (a[order] for a in (levels, T, Td, ws, wd, z))
    if len(levels) < 4:
        print("[FAIL] 有效层不足。")
        return None
    if not np.isfinite(z).all():
        z = 44330.0 * (1.0 - (levels / 1013.25) ** 0.1903)

    # --- 单位 ---
    p = levels * units.hPa
    Tq, Tdq, zq = T * units.degC, Td * units.degC, z * units.meter
    u, v = mpcalc.wind_components(ws * units.knots, wd * units.degrees)

    # ============================ 诊断量（逐项 guard） ============================
    idx = {}
    C_HOT, C_COLD, C_KIN, C_NEU = TH["cape"], TH["cin"], "#2f5fa6", TH["text_dim"]

    def put(name, val, unit, color, fmt="{:.0f}"):
        if val is None or (isinstance(val, float) and not np.isfinite(val)):
            idx[name] = ("N/A", C_NEU)
        else:
            idx[name] = (fmt.format(val) + (f" {unit}" if unit else ""), color)

    prof = None
    try:
        prof = mpcalc.parcel_profile(p, Tq[0], Tdq[0]).to("degC")
    except Exception as e:
        print(f"[warn] parcel_profile: {e}")

    # 热力 / 不稳定
    try:
        c, ci = mpcalc.surface_based_cape_cin(p, Tq, Tdq)
        put("SBCAPE", _m(c), "J/kg", C_HOT); put("SBCIN", _m(ci), "J/kg", C_COLD)
    except Exception: put("SBCAPE", None, "", C_HOT); put("SBCIN", None, "", C_COLD)
    try:
        c, _x = mpcalc.most_unstable_cape_cin(p, Tq, Tdq, depth=300 * units.hPa)
        put("MUCAPE", _m(c), "J/kg", C_HOT)
    except Exception: put("MUCAPE", None, "", C_HOT)
    try:
        c, _x = mpcalc.mixed_layer_cape_cin(p, Tq, Tdq, depth=50 * units.hPa)
        put("MLCAPE", _m(c), "J/kg", C_HOT)
    except Exception: put("MLCAPE", None, "", C_HOT)
    try:
        dc = mpcalc.downdraft_cape(p, Tq, Tdq)
        put("DCAPE", _m(dc[0] if isinstance(dc, tuple) else dc), "J/kg", C_HOT)
    except Exception as e: print(f"[warn] DCAPE: {e}"); put("DCAPE", None, "", C_HOT)
    try: put("LI 抬升指数", _m(mpcalc.lifted_index(p, Tq, prof)), "°C", C_HOT, "{:+.1f}")
    except Exception as e: print(f"[warn] LI: {e}"); put("LI 抬升指数", None, "", C_HOT)
    try: put("SI 沙氏指数", _m(mpcalc.showalter_index(p, Tq, Tdq)), "°C", C_HOT, "{:+.1f}")
    except Exception as e: print(f"[warn] SI: {e}"); put("SI 沙氏指数", None, "", C_HOT)
    try: put("K 指数", _m(mpcalc.k_index(p, Tq, Tdq)), "", C_HOT)
    except Exception: put("K 指数", None, "", C_HOT)
    try: put("TT 全总指数", _m(mpcalc.total_totals_index(p, Tq, Tdq)), "", C_HOT)
    except Exception: put("TT 全总指数", None, "", C_HOT)

    # 高度 / 水汽 / 积冰（单位统一为 km MSL = 海拔高度）
    def _km_msl(z_msl):
        if z_msl is None or not np.isfinite(z_msl):
            return None
        return z_msl / 1000.0

    try:
        lcl_p, lcl_t = mpcalc.lcl(p[0], Tq[0], Tdq[0])
        lcl_z_km = _km_msl(z_at_p(levels, z, _m(lcl_p)))
    except Exception:
        lcl_p = lcl_t = None; lcl_z_km = None

    ccl_p = ccl_z_km = None
    try:
        ccl_p, ccl_t, _conv_t = mpcalc.ccl(p, Tq, Tdq)
        ccl_z_km = _km_msl(z_at_p(levels, z, _m(ccl_p)))
    except Exception as e:
        print(f"[warn] CCL: {e}")

    lcl_ccl_merged = False
    if lcl_p is not None and ccl_p is not None:
        if abs(_m(lcl_p) - _m(ccl_p)) < 20:
            lcl_ccl_merged = True

    if lcl_ccl_merged:
        put("LCL(CCL)", lcl_z_km, "km", C_NEU, "{:.2f}")
    else:
        put("LCL 抬升凝结", lcl_z_km, "km", C_NEU, "{:.2f}")
        put("CCL 对流凝结", ccl_z_km, "km", C_NEU, "{:.2f}")

    try:
        lfc_p, _x = mpcalc.lfc(p, Tq, Tdq, parcel_temperature_profile=prof)
        put("LFC 自由对流", _km_msl(z_at_p(levels, z, _m(lfc_p))), "km", C_NEU, "{:.2f}")
    except Exception: put("LFC 自由对流", None, "", C_NEU)
    try:
        el_p, _x = mpcalc.el(p, Tq, Tdq, parcel_temperature_profile=prof)
        put("EL 平衡层/云顶", _km_msl(z_at_p(levels, z, _m(el_p))), "km", C_NEU, "{:.2f}")
    except Exception: put("EL 平衡层/云顶", None, "", C_NEU)

    frz_p, frz_z = level_crossing_height(levels, T, z, 0)
    m10_p, m10_z = level_crossing_height(levels, T, z, -10)
    m20_p, m20_z = level_crossing_height(levels, T, z, -20)
    m30_p, m30_z = level_crossing_height(levels, T, z, -30)
    put("0°C 高度", _km_msl(frz_z), "km", TH["zero_c"], "{:.2f}")
    put("−10°C 高度", _km_msl(m10_z), "km", C_KIN, "{:.2f}")
    put("−20°C 高度", _km_msl(m20_z), "km", C_KIN, "{:.2f}")
    put("−30°C 高度", _km_msl(m30_z), "km", C_KIN, "{:.2f}")

    Tw = None
    try:
        Tw = mpcalc.wet_bulb_temperature(p, Tq, Tdq).to("degC")
        wbz_p, wbz_z = level_crossing_height(levels, _arr(Tw), z, 0)
        put("WBZ 湿球零度", _km_msl(wbz_z), "km", C_KIN, "{:.2f}")
    except Exception as e:
        print(f"[warn] wet_bulb: {e}"); put("WBZ 湿球零度", None, "", C_KIN)

    try: put("PW 可降水", _m(mpcalc.precipitable_water(p, Tdq).to("mm")), "mm", C_KIN)
    except Exception: put("PW 可降水", None, "", C_KIN)
    put("Sfc-3km 递减率", lapse_rate(z, T, z[0], z[0] + 3000), "°C/km", C_HOT, "{:.1f}")
    z700, z500 = z_at_p(levels, z, 700), z_at_p(levels, z, 500)
    put("700-500 递减率",
        lapse_rate(z, T, z700, z500) if (np.isfinite(z700) and np.isfinite(z500)) else None,
        "°C/km", C_HOT, "{:.1f}")

    # 动力 / 切变
    RM = LM = MW = None
    try:
        RM, LM, MW = mpcalc.bunkers_storm_motion(p, u, v, zq)
    except Exception as e:
        print(f"[warn] bunkers: {e}")
    for dk in (1, 3, 6):
        try:
            ub, vb = mpcalc.bulk_shear(p, u, v, height=zq, depth=dk * units.km)
            put(f"0-{dk}km 切变", _m(mpcalc.wind_speed(ub, vb).to("knots")), "kt", C_KIN)
        except Exception:
            put(f"0-{dk}km 切变", None, "", C_KIN)
    for dk in (1, 3):
        if RM is not None:
            try:
                _a, _b, srh = mpcalc.storm_relative_helicity(
                    zq, u, v, depth=dk * units.km, storm_u=RM[0], storm_v=RM[1])
                put(f"0-{dk}km SRH", _m(srh), "m²/s²", C_KIN)
            except Exception:
                put(f"0-{dk}km SRH", None, "", C_KIN)
        else:
            put(f"0-{dk}km SRH", None, "", C_KIN)

    warm_nose_p = detect_warm_nose(levels, T, dat.get("sfc_t"))

    # ============================ 绘图（专业布局） ============================
    fig = plt.figure(figsize=(20, 12), facecolor=TH["fig_bg"])
    rotation = dat.get("_rotation", 0)

    # --- 标题色带（顶部） ---
    label, meta = dat["label"], dat["meta"]
    _day = dat.get("_day", ""); _hour = int(dat.get("_hour", 0))
    bjt = (_hour + 8) % 24
    title = f"{label}" + (f" / {meta}" if meta else "")
    rot_label = "T-logP" if rotation == 0 else f"Skew-T(rot={rotation})"

    fig.patches.extend([plt.Rectangle((0, 0.945), 1, 0.055,
                        facecolor="#2c3e50", edgecolor="none",
                        transform=fig.transFigure, figure=fig, zorder=0)])
    fig.text(0.03, 0.97, f"{title}  {rot_label} 探空诊断",
             ha="left", weight="bold", fontsize=17, color="white")
    fig.text(0.03, 0.952,
             f"{_day} {_hour:02d}:00 UTC ({bjt:02d}:00 BJT)  |  "
             f"Open-Meteo / {dat['model']}  |  "
             f"{dat['lat']:.2f}N {dat['lon']:.2f}E  |  Elev {elev:.0f}m",
             ha="left", fontsize=9.5, color="#bdc3c7")

    # --- 底部图例栏 ---
    fig.patches.extend([plt.Rectangle((0, 0), 1, 0.03,
                        facecolor="#ecf0f1", edgecolor="none",
                        transform=fig.transFigure, figure=fig, zorder=0)])
    fig.text(0.03, 0.01,
             "T(红) Td(绿) Tw(蓝) 气块(黑虚)  |  "
             "CAPE(橙) CIN(蓝)  |  "
             "干绝热(黄实) 湿绝热(深蓝虚) 混合比(绿虚/8g加粗)  |  "
             "高度: km MSL  |  FL=飞行高度层",
             fontsize=8, color="#555555")

    # --- 主区域坐标（左右严格对齐顶底线）---
    Y_BOT, Y_TOP = 0.06, 0.935
    H_ALL = Y_TOP - Y_BOT          # 0.875
    R_X = 0.54                      # 右侧列起点
    R_W = 0.44                      # 右侧列宽度
    R_GAP = 0.015                   # Hodograph 与面板间距
    R_HODO_H = 0.37                 # Hodograph 高度
    R_PANEL_H = H_ALL - R_HODO_H - R_GAP  # 面板高度（自动填满）
    R_PANEL_Y = Y_BOT
    R_HODO_Y = Y_TOP - R_HODO_H

    skew = SkewT(fig, rotation=rotation, rect=(0.055, Y_BOT, 0.42, H_ALL))
    skew.ax.set_facecolor(TH["axes_bg"])
    skew.ax.set_ylim(1000, 100)
    x_lo = max(-60, int(np.floor((np.nanmin(Td) - 8) / 5) * 5))
    x_hi = min(50, int(np.ceil((np.nanmax(T) + 12) / 5) * 5))
    skew.ax.set_xlim(x_lo, x_hi)
    skew.ax.set_xlabel("温度 (°C)", weight="bold", fontsize=10, color=TH["text"])
    skew.ax.set_ylabel("气压 (hPa)", weight="bold", fontsize=10, color=TH["text"])
    skew.ax.tick_params(colors=TH["text_dim"], labelsize=9)
    for sp in skew.ax.spines.values():
        sp.set_color(TH["frame"])

    # 左侧气压轴旁标注 MSL 海拔高度刻度
    blend_left = mtransforms.blended_transform_factory(skew.ax.transAxes, skew.ax.transData)
    for hgt_km in [1, 2, 3, 6, 9]:
        hgt_m = hgt_km * 1000.0
        p_at_hgt = np.interp(hgt_m, z[::-1], levels[::-1]) if np.isfinite(z).all() else None
        if p_at_hgt and 100 <= p_at_hgt <= 1000:
            skew.ax.text(-0.025, p_at_hgt, f"{hgt_km}km", transform=blend_left,
                         fontsize=8, color="#3a7d44", weight="bold",
                         va="center", ha="right", clip_on=False)

    # 干绝热线/等位温线：黄色实线，-60~180C 每 20C 一条，标注位温
    dry_t = np.arange(-60, 181, 20) * units.degC
    dry_cs = skew.plot_dry_adiabats(t0=dry_t, lw=0.7, alpha=0.35, colors="#c8a800",
                                    linestyle="-")
    # 每隔 20C 标注（即每条都标）
    try:
        skew.ax.clabel(dry_cs, inline=True, fontsize=6, fmt="%d",
                       colors="#c8a800", inline_spacing=2)
    except Exception:
        pass
    # 湿绝热线/假相当位温线：深蓝色虚线，-60~180C 每 20C 一条，标注假相当位温
    moist_t = np.arange(-60, 181, 20) * units.degC
    moist_cs = skew.plot_moist_adiabats(t0=moist_t, lw=0.7, alpha=0.35, colors="#1a3d8f",
                                        linestyle="--")
    try:
        skew.ax.clabel(moist_cs, inline=True, fontsize=6, fmt="%d",
                       colors="#1a3d8f", inline_spacing=2)
    except Exception:
        pass
    # 等饱和比湿线：绿色虚线，指定 16 档，8g/kg 加粗
    mix_vals = np.array([0.05, 0.1, 0.2, 0.5, 1, 1.5, 2, 3,
                         4, 6, 8, 12, 16, 20, 24, 30]) * units("g/kg")
    skew.plot_mixing_lines(mixing_ratio=mix_vals, lw=0.6, alpha=0.30,
                           colors="#1a8c3a", linestyle="--")
    # 8 g/kg 加粗重绘
    skew.plot_mixing_lines(mixing_ratio=np.array([8]) * units("g/kg"),
                           lw=1.4, alpha=0.50, colors="#1a8c3a", linestyle="--")

    # 飞行高度层参考线（右缘标注）
    blend = mtransforms.blended_transform_factory(skew.ax.transAxes, skew.ax.transData)
    for name, fl in FL_MARKS.items():
        php = fl_to_hpa(fl)
        if 100 <= php <= 1000:
            skew.ax.axhline(php, color="#b9b3c9", lw=0.6, ls=(0, (6, 4)), alpha=0.7, zorder=1)
            skew.ax.text(0.012, php, name, transform=blend, fontsize=7.5,
                         color="#7a6f96", va="center", ha="left", alpha=0.9)

    # 廓线
    skew.plot(p, Tq, color=TH["temp"], lw=2.6, label="温度 T")
    skew.plot(p, Tdq, color=TH["dewpoint"], lw=2.6, label="露点 Td")
    if Tw is not None:
        skew.plot(p, Tw, color="#1f9bd6", lw=1.3, ls="-", alpha=0.9, label="湿球 Tw")
    if prof is not None:
        skew.plot(p, prof, color=TH["parcel"], lw=1.6, ls="--", label="气块路径 SB")
        try:
            skew.shade_cin(p, Tq, prof, Tdq, alpha=0.15, color=TH["cin"])
            skew.shade_cape(p, Tq, prof, alpha=0.15, color=TH["cape"])
        except Exception as e:
            print(f"[warn] shade: {e}")

    # 温度层参考线（0/-10/-20/-30°C）+ 0°C 竖线
    skew.ax.axvline(0, color=TH["zero_c"], ls="--", lw=1.0, alpha=0.45)
    temp_levels_ref = [
        ("0°C / FZL", frz_p, TH["zero_c"]),
        ("−10°C", m10_p, C_KIN),
        ("−20°C", m20_p, C_KIN),
        ("−30°C", m30_p, C_KIN),
    ]
    for _name, cp, _col in temp_levels_ref:
        if cp and 100 <= cp <= 1000:
            skew.ax.axhline(cp, color=_col, lw=0.7, ls=":", alpha=0.5, zorder=2)

    # 右缘关键技能层标注
    def annotate_level(name, pp, color):
        if pp and 100 <= pp <= 1000:
            skew.ax.text(0.99, pp, name, transform=blend, fontsize=8.5, weight="bold",
                         color=color, va="center", ha="right",
                         bbox=dict(boxstyle="round,pad=0.12", fc="white", ec="none", alpha=0.6))
    for _name, cp, _col in temp_levels_ref:
        annotate_level(_name, cp, _col)
    # LCL / CCL 标注（重叠时合并）
    if lcl_p is not None:
        if lcl_ccl_merged:
            annotate_level("LCL(CCL)", _m(lcl_p), "#444444")
        else:
            annotate_level("LCL", _m(lcl_p), "#444444")
            if ccl_p is not None:
                annotate_level("CCL", _m(ccl_p), "#666666")
    try:
        annotate_level("LFC", _m(mpcalc.lfc(p, Tq, Tdq, parcel_temperature_profile=prof)[0]), "#7a4fc0")
    except Exception:
        pass
    try:
        annotate_level("EL", _m(mpcalc.el(p, Tq, Tdq, parcel_temperature_profile=prof)[0]), "#7a4fc0")
    except Exception:
        pass
    # LCL 点
    if lcl_p is not None and lcl_t is not None:
        try:
            skew.plot(lcl_p, lcl_t, marker="o", color="#222222",
                      markerfacecolor="#222222", markersize=6)
        except Exception:
            pass

    # 风羽
    try:
        interval = np.logspace(2, 3, 30) * units.hPa
        ix = mpcalc.resample_nn_1d(p, interval)
        skew.plot_barbs(p[ix], u[ix], v[ix], length=6.5, color=TH["barb"])
    except Exception:
        skew.plot_barbs(p, u, v, length=6.5, color=TH["barb"])

    skew.ax.legend(loc="upper right", fontsize=9, framealpha=0.85)

    # --- 强制渲染以获取 SkewT 实际位置，对齐右侧所有元素 ---
    fig.canvas.draw()
    sp = skew.ax.get_position()
    R_X = 0.54
    R_W = 0.44
    R_GAP = 0.012
    R_HODO_H = 0.37
    actual_top = sp.y1
    actual_bot = sp.y0
    actual_h = actual_top - actual_bot
    R_PANEL_H = actual_h - R_HODO_H - R_GAP
    R_PANEL_Y = actual_bot
    R_HODO_Y = actual_top - R_HODO_H

    # --- 推断温度平流 窄条（sharey 锁定 y 轴对齐）---
    try:
        ax_adv = fig.add_axes([0.48, actual_bot, 0.04, actual_h],
                              facecolor=TH["axes_bg"], sharey=skew.ax)
        pm, adv = inferred_temp_advection(levels, T, _arr(u), _arr(v), z, dat["lat"])
        amax = max(1.0, float(np.nanmax(np.abs(adv))) * 1.15) if adv.size else 1.0
        ax_adv.set_xlim(-amax, amax)
        ax_adv.axvline(0, color="#bbb", lw=0.6)
        if adv.size:
            hbar = pm * 0.07
            ax_adv.barh(pm, np.where(adv >= 0, adv, 0), height=hbar,
                        color="#e74c3c", alpha=0.85, align="center")
            ax_adv.barh(pm, np.where(adv < 0, adv, 0), height=hbar,
                        color="#2980b9", alpha=0.85, align="center")
        ax_adv.set_yticks([1000, 850, 700, 500, 300, 200])
        ax_adv.set_yticklabels([])
        ax_adv.yaxis.set_minor_formatter(NullFormatter())
        ax_adv.tick_params(labelsize=6, colors=TH["text_dim"])
        ax_adv.set_xticks([0]); ax_adv.set_xticklabels([])
        ax_adv.set_title("Temp Adv\nW  C\n(°C/hr)", fontsize=7, color=TH["text_dim"], pad=4)
        for sp in ax_adv.spines.values():
            sp.set_color(TH["frame"])
    except Exception as e:
        print(f"[warn] temp-advection panel: {e}")

    # --- Hodograph（右上，顶线与左侧对齐）---
    try:
        ax_h = fig.add_axes([R_X, R_HODO_Y, R_W, R_HODO_H],
                            facecolor=TH["axes_bg"])
        spd = np.hypot(_arr(u), _arr(v))
        spd_max = float(np.nanmax(spd)) if np.isfinite(spd).any() else 60.0
        crange = max(40, int(np.ceil(spd_max / 10) * 10) + 10)
        h = Hodograph(ax_h, component_range=crange)
        h.add_grid(increment=20, ls="-", lw=1.0, alpha=0.4)
        h.add_grid(increment=10, ls="--", lw=0.7, alpha=0.2)
        h.ax.set_aspect("equal", adjustable="box")
        h.ax.set_xticklabels([]); h.ax.set_yticklabels([])
        h.ax.set_xticks([]); h.ax.set_yticks([])
        for sp in h.ax.spines.values():
            sp.set_color(TH["frame"])
        agl = (zq.to("m") - elev * units.m).to("km")
        try:
            h.plot_colormapped(u, v, c=agl,
                               intervals=np.array([0, 3, 6, 9, 12]) * units.km,
                               colors=["#e23b3b", "#2f9e44", "#e8a020", "#1f9bd6"],
                               linewidth=4)
        except Exception:
            h.plot(u, v, color=TH["barb"], lw=2)
        if RM is not None:
            h.ax.arrow(0, 0, _m(RM[0]), _m(RM[1]), color="#444444", alpha=0.5,
                       head_width=2, length_includes_head=True)
            for nm, mo in (("RM", RM), ("LM", LM), ("MW", MW)):
                if mo is not None:
                    h.ax.text(_m(mo[0]) + 0.5, _m(mo[1]) - 0.5, nm, weight="bold",
                              fontsize=10, alpha=0.6)
        ax_h.set_title("Hodograph (kt)",
                       fontsize=10, weight="bold", color=TH["text"], pad=6)
        ax_h.text(0.5, -0.06, "红0-3  绿3-6  橙6-9  青9-12 km AGL",
                  transform=ax_h.transAxes, ha="center", fontsize=7.5,
                  color=TH["text_dim"])
    except Exception as e:
        print(f"[warn] hodograph: {e}")

    # --- 指数面板（右下，三栏，专业排版）---
    colA = ["SBCAPE", "SBCIN", "MUCAPE", "MLCAPE", "DCAPE",
            "LI 抬升指数", "SI 沙氏指数", "K 指数", "TT 全总指数"]
    colB_items = []
    if lcl_ccl_merged:
        colB_items.append("LCL(CCL)")
    else:
        colB_items.extend(["LCL 抬升凝结", "CCL 对流凝结"])
    colB_items.extend(["LFC 自由对流", "EL 平衡层/云顶",
                        "0°C 高度", "−10°C 高度", "−20°C 高度", "−30°C 高度",
                        "WBZ 湿球零度", "PW 可降水",
                        "Sfc-3km 递减率", "700-500 递减率"])
    colB = colB_items
    colC = ["0-1km 切变", "0-3km 切变", "0-6km 切变", "0-1km SRH", "0-3km SRH"]

    ax_i = fig.add_axes([R_X, R_PANEL_Y, R_W, R_PANEL_H]); ax_i.axis("off")
    from matplotlib.patches import FancyBboxPatch
    ax_i.add_patch(FancyBboxPatch((0.005, 0.005), 0.99, 0.99, transform=ax_i.transAxes,
                                  facecolor="white", edgecolor="#bdc3c7", lw=0.8,
                                  boxstyle="round,pad=0.01", clip_on=False))

    # 栏头色带
    for x0, w, txt in [(0.0, 0.33, "热力 / 不稳定"),
                        (0.33, 0.37, "高度 / 水汽 / 积冰"),
                        (0.70, 0.30, "动力 / 切变")]:
        ax_i.add_patch(Rectangle((x0, 0.93), w, 0.07, transform=ax_i.transAxes,
                                 facecolor="#2c3e50", edgecolor="none", clip_on=False))
        ax_i.text(x0 + w / 2, 0.965, txt, weight="bold", fontsize=9.5,
                  color="white", ha="center", va="center", transform=ax_i.transAxes)

    # 栏分隔竖线
    for xd in [0.33, 0.70]:
        ax_i.plot([xd, xd], [0.02, 0.93], color="#ddd", lw=0.6,
                  transform=ax_i.transAxes, clip_on=False)

    max_rows = max(len(colA), len(colB), len(colC))
    row_step = min(0.075, 0.88 / max(max_rows, 1))

    def draw_col(names, x_lab, x_val):
        y = 0.88
        for i, nm in enumerate(names):
            val, col = idx.get(nm, ("N/A", C_NEU))
            # 交替行底色
            if i % 2 == 0:
                ax_i.add_patch(Rectangle((x_lab - 0.005, y - row_step * 0.45),
                                         x_val - x_lab + 0.01, row_step * 0.9,
                                         transform=ax_i.transAxes,
                                         facecolor="#f7f9fc", edgecolor="none"))
            ax_i.text(x_lab, y, nm, fontsize=8.5, color=TH["text"],
                      transform=ax_i.transAxes, va="center")
            ax_i.text(x_val, y, val, fontsize=8.5, color=col, weight="bold",
                      ha="right", transform=ax_i.transAxes, va="center")
            y -= row_step

    draw_col(colA, 0.015, 0.315)
    draw_col(colB, 0.345, 0.685)
    draw_col(colC, 0.715, 0.985)

    # 冻雨/暖鼻预警
    if warm_nose_p:
        ax_i.add_patch(Rectangle((0.02, 0.005), 0.96, 0.04,
                                 transform=ax_i.transAxes,
                                 facecolor="#fde8e8", edgecolor="#e74c3c", lw=0.8))
        ax_i.text(0.5, 0.025,
                  f"!! Warm nose @{warm_nose_p:.0f}hPa + Sfc near 0C -> FZRA/PL risk",
                  ha="center", fontsize=8.5, color="#c0392b", weight="bold",
                  transform=ax_i.transAxes)

    if save_path:
        fig.savefig(save_path, dpi=150, facecolor=fig.get_facecolor(), bbox_inches="tight")
        print(f"[OK] Saved: {save_path}")
    if show:
        plt.show()
    else:
        plt.close(fig)
    return fig


# ------------------------------ 文本简报 ------------------------------
COMPASS = ["N", "NE", "E", "SE", "S", "SW", "W", "NW"]


def print_report(dat):
    line = "-" * 72
    head = f"{dat['label']}" + (f" ({dat['meta']})" if dat['meta'] else "")
    print(f"\n{line}\n  {head}")
    print(f"  {dat['lat']:.3f}N, {dat['lon']:.3f}E  |  地形 {dat['elevation']:.0f}m")
    bjt = (dat.get("_hour", 0) + 8) % 24
    print(f"  {dat.get('_day','')} {dat.get('_hour',0):02d}:00 UTC ({bjt:02d}:00 BJT)  |  {dat['model']}")
    print(line)
    print(f"  {'hPa':>6} {'Hgt(m)':>7} {'T':>6} {'Td':>6} {'T-Td':>5}  {'Wind':>12}")
    for i, lev in enumerate(dat["levels"]):
        t, td, zz = dat["T"][i], dat["Td"][i], dat["z"][i]
        wv, dv = dat["ws"][i], dat["wd"][i]
        d = COMPASS[round((dv if np.isfinite(dv) else 0) / 45) % 8]
        tds = f"{td:6.1f}" if np.isfinite(td) else "   N/A"
        gap = f"{t-td:5.1f}" if np.isfinite(td) else "  N/A"
        print(f"  {int(lev):>6} {zz:>7.0f} {t:>6.1f} {tds} {gap}  "
              f"{(dv if np.isfinite(dv) else 0):03.0f}/{(wv if np.isfinite(wv) else 0):04.0f}kt {d}")
    print(line)
    # numpy 可得的关键高度（无需 MetPy）
    elev = float(dat.get("elevation", 0) or 0)
    fzp, fzz = level_crossing_height(dat["levels"], dat["T"], dat["z"], 0)
    m20p, m20z = level_crossing_height(dat["levels"], dat["T"], dat["z"], -20)
    lr03 = lapse_rate(dat["z"], dat["T"], dat["z"][0], dat["z"][0] + 3000)
    z700 = z_at_p(dat["levels"], dat["z"], 700); z500 = z_at_p(dat["levels"], dat["z"], 500)
    lr75 = lapse_rate(dat["z"], dat["T"], z700, z500) if np.isfinite(z700) and np.isfinite(z500) else float("nan")
    wn = detect_warm_nose(dat["levels"], dat["T"], dat.get("sfc_t"))
    def fz(x): return f"{x-elev:.0f} m AGL" if (x is not None and np.isfinite(x)) else "N/A"
    print(f"  0C height {fz(fzz)} | -20C height {fz(m20z)} | "
          f"Sfc-3km LR {lr03:.1f} C/km | 700-500 LR {lr75:.1f} C/km")
    if wn:
        print(f"  [WARN] warm nose @{wn:.0f}hPa + sfc near 0C -> freezing rain/ice pellets risk")
    print(line)


# ------------------------------ Main ------------------------------
def main():
    ap = argparse.ArgumentParser(description="Skew-T log-P 探空图（MetPy 复杂版式 · 航空增强）")
    ap.add_argument("--location", default="ZULZ", help="城市名 / ICAO / 'lat,lon'")
    ap.add_argument("--date", default="", help="日期 YYYY-MM-DD（默认 3 天前）")
    ap.add_argument("--hour", type=int, default=DEFAULT_HOUR, help="UTC 时次 0-23")
    ap.add_argument("--model", default=core.DEFAULT_MODEL,
                    help="Open-Meteo 模式（默认 gfs_seamless；可 ecmwf_ifs）")
    ap.add_argument("--rotation", type=int, default=0,
                    help="等温线旋转角: 0=T-logP(默认), 45=Skew-T")
    ap.add_argument("--save", action="store_true", default=SAVE)
    ap.add_argument("--no-show", action="store_true", default=not SHOW)
    args, _ = ap.parse_known_args()

    day = args.date.strip() or (_date.today() - timedelta(days=3)).isoformat()
    hour = max(0, min(23, args.hour))
    print(f"Fetching sounding: {args.location} @ {day} {hour:02d}Z ...")
    dat = fetch(args.location, day, hour, args.model)
    dat["_day"], dat["_hour"] = day, hour
    dat["_rotation"] = args.rotation
    print_report(dat)
    slug = dat["label"].split()[0] if dat["label"] else "station"
    make_skewt(dat, show=not args.no_show,
               save_path=(f"{slug}_skewt_{day}_{hour:02d}z.png" if args.save else None))


if __name__ == "__main__":
    main()