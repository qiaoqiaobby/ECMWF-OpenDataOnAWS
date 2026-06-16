#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
avmet_skewt —— Skew-T log-P 探空图（MetPy 复杂版式 · 重设计版）
==================================================================
固定地点、固定时刻的大气垂直廓线【快照】+ 热力学诊断。
版式参考 MetPy 官方 "Advanced Sounding With Complex Layout"，构成：
  - 左：Skew-T（温度 T / 露点 Td / 抬升气块路径，CAPE/CIN 阴影，LCL，0°C 线，
        干绝热/湿绝热/等饱和混合比背景线，右侧风羽）
  - 右上：Hodograph 风矢端图（按高度着色 + Bunkers 风暴运动 RM/LM/MW）
  - 右下：诊断指数面板
        热力栏：SBCAPE / SBCIN / MUCAPE / MLCAPE / LI / SI / K / TT / 0°C高度 / PW
        动力栏：0-1 / 0-3 / 0-6 km 整层切变 与 风暴相对螺旋度 SRH
  其中 LI（Lifted Index 抬升指数）、SI（Showalter Index 沙瓦特指数）为本版新增。

对照「时间-气压剖面图（avmet_xsection.py）」：剖面图定位威胁时间窗，本图诊断某一时刻。

数据：Open-Meteo（默认 gfs_seamless；本图不需要 vertical_velocity，可 --model ecmwf_ifs 取更高质量廓线）。
用法：
    python avmet_skewt.py --location ZULZ --date 2026-05-28 --hour 0
    python avmet_skewt.py --location 成都 --date 2026-05-28 --hour 12 --save
依赖：pip install metpy matplotlib numpy   （MetPy 会带入 pint / scipy / pandas）

注：相对于 MetPy 参考示例，本版【刻意省略】Significant-Tornado / Supercell-Composite
    两项美国强对流/龙卷专用指数——它们对中国通航/签派场景意义有限且最易因缺有效层而失败；
    保留并强化了与航空直接相关的：不稳定能量、积冰相关的 0°C 高度、以及切变（颠簸/低空风切变）。
"""

import sys
import argparse
from datetime import date as _date, timedelta

import numpy as np

import avmet_core as core

# ============================ CONFIG ============================
# 探空层次顶到 100 hPa（对流层顶 / 稳定度需要高层）；比原版更密。
LEVELS = [1000, 975, 950, 925, 900, 850, 800, 700, 600, 500,
          400, 300, 250, 200, 150, 100]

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

    V = dat["vars"]
    h = hour
    levs, T, Td, ws, wd, z = [], [], [], [], [], []
    for j, lev in enumerate(LEVELS):
        t = V["temperature"][j, h]
        if not np.isfinite(t):
            continue
        td = V["dew_point"][j, h]
        levs.append(lev)
        T.append(t)
        # 露点缺测时不再伪造 T-30（原版地雷），用 NaN 占位后续插值/剔除
        Td.append(td if np.isfinite(td) else np.nan)
        ws.append(V["wind_speed"][j, h] if np.isfinite(V["wind_speed"][j, h]) else np.nan)
        wd.append(V["wind_direction"][j, h] if np.isfinite(V["wind_direction"][j, h]) else np.nan)
        z.append(V["geopotential_height"][j, h] if np.isfinite(V["geopotential_height"][j, h]) else np.nan)

    surf = dat["surface"]
    sfc_p = surf.get("surface_pressure", [None])[h] if surf.get("surface_pressure") else None
    sfc_t = surf.get("temperature_2m", [None])[h] if surf.get("temperature_2m") else None

    return {
        "levels": np.array(levs, dtype=float),
        "T": np.array(T, float), "Td": np.array(Td, float),
        "ws": np.array(ws, float), "wd": np.array(wd, float),
        "z": np.array(z, float),
        "sfc_p": sfc_p, "sfc_t": sfc_t,
        "label": label, "meta": meta, "model": dat["model"],
        "lat": dat["lat"], "lon": dat["lon"], "elevation": dat["elevation"],
    }


# ------------------------------ 小工具 ------------------------------
def _m(q, idx=None):
    """安全提取 pint 量的浮点幅值；数组取首元素或指定 idx。"""
    try:
        v = getattr(q, "magnitude", q)
        v = np.atleast_1d(np.asarray(v, dtype=float))
        return float(v[idx if idx is not None else 0])
    except Exception:
        return float("nan")


def freezing_level(levels, T, z):
    """由廓线求 0°C 所在气压与高度（首个由暖到冷穿越）。"""
    for i in range(len(T) - 1):
        if np.isfinite(T[i]) and np.isfinite(T[i + 1]) and T[i] > 0 >= T[i + 1]:
            f = T[i] / max(abs(T[i] - T[i + 1]), 1e-3)
            p = levels[i] * (levels[i + 1] / levels[i]) ** f
            zz = (z[i] + f * (z[i + 1] - z[i])) if (np.isfinite(z[i]) and np.isfinite(z[i+1])) else float("nan")
            return p, zz
    return None, None


# ------------------------------ 出图 ------------------------------
def make_skewt(dat, show=True, save_path=None):
    # --- 依赖检查 ---
    try:
        import matplotlib
        if not show:
            matplotlib.use("Agg")
        import matplotlib.pyplot as plt
        from matplotlib.patches import Rectangle
        import metpy.calc as mpcalc
        from metpy.plots import SkewT, Hodograph
        from metpy.units import units
    except Exception as e:
        print("[FAIL] 需要 MetPy 环境：pip install metpy matplotlib numpy")
        print(f"       ({type(e).__name__}: {e})")
        return None

    core.setup_cjk()
    TH = core.THEME

    # --- 数据清洗：剔除地下层、去重、排序（地面在前=气压降序），保证 MetPy 可用 ---
    levels = dat["levels"]; T = dat["T"]; Td = dat["Td"]
    ws = dat["ws"]; wd = dat["wd"]; z = dat["z"]

    # Td 缺测处用 T-2（接近饱和的保守占位）填补，避免整层被剔；并记录缺测
    td_missing = ~np.isfinite(Td)
    Td = np.where(td_missing, T - 2.0, Td)

    # 剔除地下层（气压大于地面气压）
    if dat.get("sfc_p"):
        keep = levels <= float(dat["sfc_p"]) + 5.0
        if keep.sum() >= 4:
            levels, T, Td, ws, wd, z = (a[keep] for a in (levels, T, Td, ws, wd, z))

    # 按气压降序（地面在前）
    order = np.argsort(-levels)
    levels, T, Td, ws, wd, z = (a[order] for a in (levels, T, Td, ws, wd, z))

    if len(levels) < 4:
        print("[FAIL] 有效层不足，无法绘制探空。")
        return None

    # z 缺测用标准大气近似回填（仅用于 hodograph 着色/切变，非关键）
    if not np.isfinite(z).all():
        z = 44330.0 * (1.0 - (levels / 1013.25) ** 0.1903)

    # --- 加单位 ---
    p = levels * units.hPa
    Tq = T * units.degC
    Tdq = Td * units.degC
    zq = z * units.meter
    u, v = mpcalc.wind_components(ws * units.knots, wd * units.degrees)

    # ============================ 计算诊断量（逐项 guard） ============================
    idx = {}   # name -> (显示值字符串, 颜色)
    C_HOT, C_COLD, C_KIN, C_NEU = TH["cape"], TH["cin"], "#2f5fa6", TH["text_dim"]

    prof = None
    try:
        prof = mpcalc.parcel_profile(p, Tq[0], Tdq[0]).to("degC")
    except Exception as e:
        print(f"[warn] parcel_profile 失败: {e}")

    def put(name, val, unit, color, fmt="{:.0f}"):
        if val is None or (isinstance(val, float) and np.isnan(val)):
            idx[name] = ("N/A", C_NEU)
        else:
            idx[name] = ((fmt.format(val) + (f" {unit}" if unit else "")), color)

    # 热力栏
    try:
        c, ci = mpcalc.surface_based_cape_cin(p, Tq, Tdq)
        put("SBCAPE", _m(c), "J/kg", C_HOT); put("SBCIN", _m(ci), "J/kg", C_COLD)
    except Exception: put("SBCAPE", None, "", C_HOT); put("SBCIN", None, "", C_COLD)
    try:
        c, ci = mpcalc.most_unstable_cape_cin(p, Tq, Tdq, depth=300 * units.hPa)
        put("MUCAPE", _m(c), "J/kg", C_HOT)
    except Exception: put("MUCAPE", None, "", C_HOT)
    try:
        c, ci = mpcalc.mixed_layer_cape_cin(p, Tq, Tdq, depth=50 * units.hPa)
        put("MLCAPE", _m(c), "J/kg", C_HOT)
    except Exception: put("MLCAPE", None, "", C_HOT)
    try:
        li = mpcalc.lifted_index(p, Tq, prof)
        put("LI 抬升指数", _m(li), "°C", C_HOT, "{:+.1f}")
    except Exception as e: print(f"[warn] LI: {e}"); put("LI 抬升指数", None, "", C_HOT)
    try:
        si = mpcalc.showalter_index(p, Tq, Tdq)
        put("SI 沙氏指数", _m(si), "°C", C_HOT, "{:+.1f}")
    except Exception as e: print(f"[warn] SI: {e}"); put("SI 沙氏指数", None, "", C_HOT)
    try:
        put("K 指数", _m(mpcalc.k_index(p, Tq, Tdq)), "", C_HOT, "{:.0f}")
    except Exception: put("K 指数", None, "", C_HOT)
    try:
        put("TT 全总指数", _m(mpcalc.total_totals_index(p, Tq, Tdq)), "", C_HOT, "{:.0f}")
    except Exception: put("TT 全总指数", None, "", C_HOT)

    frz_p, frz_z = freezing_level(levels, T, z)
    put("0°C 高度", frz_z, "m", C_NEU)
    try:
        put("可降水量 PW", _m(mpcalc.precipitable_water(p, Tdq).to("mm")), "mm", C_KIN, "{:.0f}")
    except Exception: put("可降水量 PW", None, "", C_KIN)

    # 动力栏（风暴运动 + 切变 + SRH）
    RM = None
    try:
        RM, LM, MW = mpcalc.bunkers_storm_motion(p, u, v, zq)
    except Exception as e:
        print(f"[warn] bunkers_storm_motion: {e}")
    for depth_km in (1, 3, 6):
        try:
            ub, vb = mpcalc.bulk_shear(p, u, v, height=zq, depth=depth_km * units.km)
            put(f"0-{depth_km}km 切变", _m(mpcalc.wind_speed(ub, vb).to("knots")), "kt", C_KIN)
        except Exception:
            put(f"0-{depth_km}km 切变", None, "", C_KIN)
    if RM is not None:
        for depth_km in (1, 3):
            try:
                _, _, srh = mpcalc.storm_relative_helicity(
                    zq, u, v, depth=depth_km * units.km,
                    storm_u=RM[0], storm_v=RM[1])
                put(f"0-{depth_km}km SRH", _m(srh), "m²/s²", C_KIN)
            except Exception:
                put(f"0-{depth_km}km SRH", None, "", C_KIN)
    else:
        put("0-1km SRH", None, "", C_KIN); put("0-3km SRH", None, "", C_KIN)

    # ============================ 绘图 ============================
    fig = plt.figure(figsize=(16, 11), facecolor=TH["fig_bg"])
    skew = SkewT(fig, rotation=45, rect=(0.055, 0.07, 0.45, 0.86))
    skew.ax.set_facecolor(TH["axes_bg"])

    skew.ax.set_ylim(1000, 100)
    x_lo = max(-60, int(np.floor((np.nanmin(Td) - 8) / 5) * 5))
    x_hi = min(50, int(np.ceil((np.nanmax(T) + 12) / 5) * 5))
    skew.ax.set_xlim(x_lo, x_hi)
    skew.ax.set_xlabel("温度 (°C)", weight="bold", color=TH["text"])
    skew.ax.set_ylabel("气压 (hPa)", weight="bold", color=TH["text"])
    skew.ax.tick_params(colors=TH["text_dim"])
    for sp in skew.ax.spines.values():
        sp.set_color(TH["frame"])

    # 背景线
    skew.plot_dry_adiabats(lw=0.7, alpha=0.30, colors="#c08552")
    skew.plot_moist_adiabats(lw=0.7, alpha=0.30, colors="#3a8f57")
    skew.plot_mixing_lines(lw=0.7, alpha=0.28, colors="#3f74b5")
    skew.ax.axvline(0, color=TH["zero_c"], ls="--", lw=1.0, alpha=0.5)

    # 廓线
    skew.plot(p, Tq, color=TH["temp"], lw=2.6, label="温度 T")
    skew.plot(p, Tdq, color=TH["dewpoint"], lw=2.6, label="露点 Td")
    if prof is not None:
        skew.plot(p, prof, color=TH["parcel"], lw=1.6, ls="--", label="气块路径 SB")
        try:
            skew.shade_cin(p, Tq, prof, Tdq, alpha=0.15, color=TH["cin"])
            skew.shade_cape(p, Tq, prof, alpha=0.15, color=TH["cape"])
        except Exception as e:
            print(f"[warn] shade CAPE/CIN: {e}")
    # LCL
    try:
        lcl_p, lcl_t = mpcalc.lcl(p[0], Tq[0], Tdq[0])
        skew.plot(lcl_p, lcl_t, marker="o", color="#222222",
                  markerfacecolor="#222222", markersize=6)
        skew.ax.text(_m(lcl_t) + 1, _m(lcl_p), "LCL", color="#222222",
                     fontsize=8, va="center")
    except Exception as e:
        print(f"[warn] LCL: {e}")
    # freezing level 标注
    if frz_p:
        skew.ax.axhline(frz_p, color=TH["zero_c"], lw=0.8, ls=":", alpha=0.6)

    # 风羽（重采样到 ~30 层等比气压）
    try:
        interval = np.logspace(2, 3, 30) * units.hPa
        ix = mpcalc.resample_nn_1d(p, interval)
        skew.plot_barbs(p[ix], u[ix], v[ix], length=6.5, color=TH["barb"])
    except Exception:
        skew.plot_barbs(p, u, v, length=6.5, color=TH["barb"])

    skew.ax.legend(loc="upper right", fontsize=9, framealpha=0.85)

    # --- Hodograph（右上） ---
    try:
        ax_h = fig.add_axes([0.55, 0.55, 0.33, 0.36], facecolor=TH["axes_bg"])
        spd = np.hypot(_arr(u), _arr(v))
        spd_max = float(np.nanmax(spd)) if np.isfinite(spd).any() else 60.0
        crange = max(40, int(np.ceil(spd_max / 10) * 10) + 10)
        h = Hodograph(ax_h, component_range=crange)
        h.add_grid(increment=20, ls="-", lw=1.0, alpha=0.4)
        h.add_grid(increment=10, ls="--", lw=0.7, alpha=0.2)
        h.ax.set_box_aspect(1)
        h.ax.set_xticklabels([]); h.ax.set_yticklabels([])
        h.ax.set_xticks([]); h.ax.set_yticks([])
        for sp in h.ax.spines.values():
            sp.set_color(TH["frame"])
        try:
            h.plot_colormapped(u, v, c=zq.to("km"), linewidth=4)
        except Exception:
            h.plot(u, v, color=TH["barb"], lw=2)
        if RM is not None:
            h.ax.arrow(0, 0, _m(RM[0]), _m(RM[1]), color="#444444",
                       alpha=0.5, head_width=2, length_includes_head=True)
            for nm, mo in (("RM", RM), ("LM", LM), ("MW", MW)):
                h.ax.text(_m(mo[0]) + 0.5, _m(mo[1]) - 0.5, nm,
                          weight="bold", fontsize=10, alpha=0.6)
        ax_h.set_title("Hodograph (kt) · 按高度着色", fontsize=10,
                       color=TH["text"], pad=6)
    except Exception as e:
        print(f"[warn] hodograph: {e}")

    # --- 指数面板（右下） ---
    thermo = ["SBCAPE", "SBCIN", "MUCAPE", "MLCAPE", "LI 抬升指数",
              "SI 沙氏指数", "K 指数", "TT 全总指数", "0°C 高度", "可降水量 PW"]
    kinem = ["0-1km 切变", "0-3km 切变", "0-6km 切变",
             "0-1km SRH", "0-3km SRH"]

    ax_i = fig.add_axes([0.55, 0.07, 0.40, 0.42]); ax_i.axis("off")
    ax_i.add_patch(Rectangle((0, 0), 1, 1, transform=ax_i.transAxes,
                             facecolor="#ffffff", edgecolor=TH["frame"], lw=1.0))
    ax_i.text(0.02, 0.95, "热力 / 不稳定", weight="bold", fontsize=11,
              color=TH["text"], transform=ax_i.transAxes)
    ax_i.text(0.55, 0.95, "动力 / 切变", weight="bold", fontsize=11,
              color=TH["text"], transform=ax_i.transAxes)

    def draw_col(names, x0, xv):
        y = 0.86
        for nm in names:
            val, col = idx.get(nm, ("N/A", C_NEU))
            ax_i.text(x0, y, nm, fontsize=10.5, color=TH["text"],
                      transform=ax_i.transAxes, va="center")
            ax_i.text(xv, y, val, fontsize=10.5, color=col, weight="bold",
                      ha="right", transform=ax_i.transAxes, va="center")
            y -= 0.083

    draw_col(thermo, 0.02, 0.50)
    draw_col(kinem, 0.55, 0.98)

    # --- 标题 ---
    label, meta = dat["label"], dat["meta"]
    _day = dat.get("_day", ""); _hour = int(dat.get("_hour", 0))
    bjt = (_hour + 8) % 24
    title = f"{label}" + (f" / {meta}" if meta else "")
    fig.text(0.5, 0.965, f"{title}  Skew-T log-P 探空诊断",
             ha="center", weight="bold", fontsize=17, color=TH["text"])
    fig.text(0.5, 0.935,
             f"{_day} {_hour:02d}:00 UTC ({bjt:02d}:00 BJT)  |  "
             f"Open-Meteo / {dat['model']}  |  {dat['lat']:.2f}N {dat['lon']:.2f}E"
             f"  地形≈{dat['elevation']:.0f}m",
             ha="center", fontsize=10.5, color=TH["text_dim"])
    fig.text(0.055, 0.018,
             "背景: — 干绝热   - - 湿绝热   ┄ 等饱和混合比   ┊0°C   "
             "阴影: CAPE(橙)/CIN(蓝)",
             fontsize=8, color=TH["text_dim"])

    if save_path:
        fig.savefig(save_path, dpi=150, facecolor=fig.get_facecolor(),
                    bbox_inches="tight")
        print(f"[OK] Saved: {save_path}")
    if show:
        plt.show()
    else:
        plt.close(fig)
    return fig


def _arr(q):
    return np.atleast_1d(np.asarray(getattr(q, "magnitude", q), dtype=float))


# ------------------------------ 文本简报 ------------------------------
COMPASS = ["N", "NE", "E", "SE", "S", "SW", "W", "NW"]


def print_report(dat):
    line = "-" * 70
    head = f"{dat['label']}" + (f" ({dat['meta']})" if dat['meta'] else "")
    print(f"\n{line}\n  {head}")
    print(f"  {dat['lat']:.3f}N, {dat['lon']:.3f}E  |  地形 {dat['elevation']:.0f}m")
    bjt = (dat["_hour"] + 8) % 24
    print(f"  {dat['_day']} {dat['_hour']:02d}:00 UTC ({bjt:02d}:00 BJT)  |  {dat['model']}")
    print(line)
    print(f"  {'hPa':>6} {'Hgt(m)':>7} {'T':>6} {'Td':>6} {'T-Td':>5}  {'Wind':>12}")
    for i, lev in enumerate(dat["levels"]):
        t, td, z = dat["T"][i], dat["Td"][i], dat["z"][i]
        wv, dv = dat["ws"][i], dat["wd"][i]
        d = COMPASS[round((dv if np.isfinite(dv) else 0) / 45) % 8]
        tds = f"{td:6.1f}" if np.isfinite(td) else "   N/A"
        gap = f"{t-td:5.1f}" if np.isfinite(td) else "  N/A"
        print(f"  {int(lev):>6} {z:>7.0f} {t:>6.1f} {tds} {gap}  "
              f"{(dv if np.isfinite(dv) else 0):03.0f}/{(wv if np.isfinite(wv) else 0):04.0f}kt {d}")
    print(line)


# ------------------------------ Main ------------------------------
def main():
    ap = argparse.ArgumentParser(description="Skew-T log-P 探空图（MetPy 复杂版式）")
    ap.add_argument("--location", default="ZULZ", help="城市名 / ICAO / 'lat,lon'")
    ap.add_argument("--date", default="", help="日期 YYYY-MM-DD（默认 3 天前）")
    ap.add_argument("--hour", type=int, default=DEFAULT_HOUR, help="UTC 时次 0-23")
    ap.add_argument("--model", default=core.DEFAULT_MODEL,
                    help="Open-Meteo 模式（默认 gfs_seamless；可 ecmwf_ifs）")
    ap.add_argument("--save", action="store_true", default=SAVE)
    ap.add_argument("--no-show", action="store_true", default=not SHOW)
    args, _ = ap.parse_known_args()

    day = args.date.strip() or (_date.today() - timedelta(days=3)).isoformat()
    hour = max(0, min(23, args.hour))

    print(f"Fetching sounding: {args.location} @ {day} {hour:02d}Z ...")
    dat = fetch(args.location, day, hour, args.model)
    dat["_day"], dat["_hour"] = day, hour
    print_report(dat)

    slug = dat["label"].split()[0] if dat["label"] else "station"
    make_skewt(dat, show=not args.no_show,
               save_path=(f"{slug}_skewt_{day}_{hour:02d}z.png" if args.save else None))


if __name__ == "__main__":
    main()