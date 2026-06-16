#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
avmet_xsection —— 时间-气压剖面序列图（重设计版）
====================================================
固定地点，展示未来/历史 N 小时大气垂直结构的【演变】：
  - 绿色填色：相对湿度 (%)
  - 红色等值线：温度（实线 >0°C，虚线 <0°C，加粗 0°C = freezing level）
  - 黑色等值线：垂直速度（实线 上升 >0 m/s，虚线 下沉 <0 m/s）   ← 本版新增
  - 风羽：各层风向风速 (kt)
对照「Skew-T 探空图（avmet_skewt.py）」：剖面图定位威胁时间窗，探空图诊断某一时刻。

数据：Open-Meteo，默认 gfs_seamless（气压层提供 vertical_velocity）。
用法：
    python avmet_xsection.py --location ZULZ --hours 72
    python avmet_xsection.py --location 成都 --date 2026-05-28 --hours 72 --save
    python avmet_xsection.py --location ZULZ --model ecmwf_ifs   # 注意：ECMWF 当前无垂直速度
依赖：pip install matplotlib numpy
"""

import argparse
from datetime import date as _date, timedelta

import numpy as np

import avmet_core as core

# ============================ CONFIG ============================
# 比原版更密的层次，等值线/填色更平滑（GFS025 支持这些层）。
LEVELS = [1000, 975, 950, 925, 900, 850, 800, 750, 700, 650,
          600, 550, 500, 450, 400, 350, 300, 250, 200]

# 【垂直速度符号约定】—— 这是会颠倒上升/下沉的关键开关！
#   Open-Meteo 的 vertical_velocity 单位为 m/s。本工具内部约定「正 = 上升」。
#   物理校验法：正确时，上升（实线）区应与高相对湿度（绿色）区大体重合；
#   若发现两者系统性错开（上升落在干区），把它改成 False 即可整体翻转。
VV_POSITIVE_UP = True

# 垂直速度等值线（m/s）：兼顾天气尺度（~0.05）与对流尺度（>1）。
VV_POS = [0.05, 0.1, 0.2, 0.4, 0.8, 1.6, 3.2]
VV_NEG = [-x for x in VV_POS]

DEFAULT_HOURS = 72
SHOW = True
SAVE = False
ICING_OVERLAY = False   # 可选：积冰风险包络（高湿 ∩ 近/低于 0°C）


# ------------------------------ 取数 ------------------------------
def fetch(location, start_date, n_hours, model):
    lat, lon, label, meta = core.resolve_location(location)

    n_days = (n_hours + 23) // 24
    end_date = (_date.fromisoformat(start_date)
                + timedelta(days=n_days - 1)).isoformat()

    dat = core.fetch_pressure_hourly(
        lat, lon, start_date, end_date, LEVELS,
        variables=["temperature", "relative_humidity",
                   "wind_speed", "wind_direction", "vertical_velocity"],
        model=model)

    # 截断到 n_hours
    times = dat["times"][:n_hours]
    sl = slice(0, len(times))
    V = dat["vars"]
    out = {
        "times": times,
        "levels": dat["levels"],
        "RH":   V["relative_humidity"][:, sl],
        "TEMP": V["temperature"][:, sl],
        "WS":   V["wind_speed"][:, sl],
        "WD":   V["wind_direction"][:, sl],
        "VV":   V["vertical_velocity"][:, sl],
        "vv_present": dat["var_present"].get("vertical_velocity", False),
        "label": label, "meta": meta,
        "model": dat["model"], "elevation": dat["elevation"],
    }
    return out


# ------------------------------ 出图 ------------------------------
def make_cross_section(dat, show=True, save_path=None,
                       icing_overlay=ICING_OVERLAY):
    import matplotlib
    if not show:
        matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    import matplotlib.dates as mdates
    from matplotlib.colors import BoundaryNorm, ListedColormap
    from matplotlib.ticker import ScalarFormatter

    core.setup_cjk()
    TH = core.THEME

    times = dat["times"]
    levels = dat["levels"]
    RH, TEMP = dat["RH"], dat["TEMP"]
    WS, WD = dat["WS"], dat["WD"]
    VV = dat["VV"]
    n_t, n_lev = len(times), len(levels)
    t_num = mdates.date2num(times)

    fig, ax = plt.subplots(figsize=(18, 7.4), facecolor=TH["fig_bg"])
    ax.set_facecolor(TH["axes_bg"])

    # y 轴：log 气压
    ax.set_yscale("log")
    ax.set_ylim(max(levels), min(levels))
    ax.yaxis.set_major_formatter(ScalarFormatter())
    ax.yaxis.set_minor_formatter(plt.NullFormatter())
    ax.set_yticks(list(levels))
    ax.set_yticklabels([str(int(p)) for p in levels])

    # x 轴：时间
    ax.set_xlim(t_num[0], t_num[-1])
    ax.xaxis.set_major_locator(mdates.HourLocator(interval=3))
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%H"))
    ax.xaxis.set_minor_locator(mdates.HourLocator(interval=1))

    for t in times:
        if t.hour == 0 and t.minute == 0:
            tn = mdates.date2num(t)
            ax.axvline(tn, color=TH["frame"], linewidth=0.8, alpha=0.45)
            ax.text(tn, max(levels) * 1.012, t.strftime("%Y.%m.%d"),
                    ha="left", va="top", fontsize=9, color=TH["text_dim"],
                    clip_on=False)

    T_grid, P_grid = np.meshgrid(t_num, levels)

    # 高分辨率插值网格（在 log(P) 空间插值，精细平滑）
    from scipy.ndimage import zoom
    _zoom_t = max(1, 360 // max(n_t, 1))   # 时间方向 ~360 点
    _zoom_p = max(1, 200 // max(n_lev, 1))  # 气压方向 ~200 层
    _zf = (_zoom_p, _zoom_t)

    t_fine = np.linspace(t_num[0], t_num[-1], n_t * _zoom_t)
    p_fine = np.logspace(np.log10(levels[0]), np.log10(levels[-1]),
                         n_lev * _zoom_p)
    T_fine, P_fine = np.meshgrid(t_fine, p_fine)

    RH_fine   = zoom(RH,   _zf, order=3)
    TEMP_fine = zoom(TEMP,  _zf, order=3)

    # 1) 相对湿度填色（精细 contourf）
    rh_cmap = ListedColormap(TH["rh_colors"])
    rh_norm = BoundaryNorm(TH["rh_bounds"], rh_cmap.N)
    cf = ax.contourf(T_fine, P_fine, RH_fine, levels=TH["rh_bounds"],
                     cmap=rh_cmap, norm=rh_norm, extend="both", zorder=1)
    cb = fig.colorbar(cf, ax=ax, orientation="vertical", pad=0.012,
                      shrink=0.85, aspect=30)
    cb.set_label("相对湿度 (%)", fontsize=10, color=TH["text"])
    cb.set_ticks(TH["rh_bounds"])
    cb.ax.tick_params(colors=TH["text_dim"])

    # 2) 温度等值线（同样用精细网格）
    t_neg = list(range(-80, 0, 4))
    t_pos = list(range(4, 52, 4))
    cs_neg = ax.contour(T_fine, P_fine, TEMP_fine, levels=t_neg,
                        colors=TH["temp"], linewidths=0.6,
                        linestyles="dashed", zorder=3, alpha=0.9)
    cs_pos = ax.contour(T_fine, P_fine, TEMP_fine, levels=t_pos,
                        colors=TH["temp"], linewidths=0.6,
                        linestyles="solid", zorder=3, alpha=0.9)
    cs_zero = ax.contour(T_fine, P_fine, TEMP_fine, levels=[0],
                         colors=TH["zero_c"], linewidths=1.8,
                         linestyles="solid", zorder=4)
    ax.clabel(cs_neg, inline=True, fontsize=7, fmt="%d", colors=TH["temp"])
    ax.clabel(cs_pos, inline=True, fontsize=7, fmt="%d", colors=TH["temp"])
    ax.clabel(cs_zero, inline=True, fontsize=8, fmt="0°C", colors=TH["zero_c"])

    # 2.5) 可选：积冰风险包络（高湿 ∩ 近/低于 0°C 的过冷区）
    if icing_overlay:
        icing = np.where((RH >= 80) & (TEMP <= 0) & (TEMP >= -20), 1.0, 0.0)
        icing_fine = zoom(icing, _zf, order=1)
        ax.contourf(T_fine, P_fine, icing_fine, levels=[0.5, 1.5],
                    colors="none", hatches=["////"], zorder=2)
        ax.contour(T_fine, P_fine, icing_fine, levels=[0.5],
                   colors="#7a4fc0", linewidths=0.8, zorder=2)

    # 3) 垂直速度等值线（本版新增）
    vv_present = dat.get("vv_present", False) and np.isfinite(VV).any()
    if vv_present:
        VVp = VV if VV_POSITIVE_UP else -VV
        VVp_fine = zoom(VVp, _zf, order=3)
        pos = sorted(v for v in VV_POS if v <= np.nanmax(VVp_fine))
        neg = sorted(v for v in VV_NEG if v >= np.nanmin(VVp_fine))
        if pos:
            cu = ax.contour(T_fine, P_fine, VVp_fine, levels=pos,
                            colors=TH["updraft"], linewidths=0.7,
                            linestyles="solid", zorder=5, alpha=0.85)
            ax.clabel(cu, inline=True, fontsize=6.5, fmt="%.2g",
                      colors=TH["updraft"])
        if neg:
            cd = ax.contour(T_fine, P_fine, VVp_fine, levels=neg,
                            colors=TH["downdraft"], linewidths=0.7,
                            linestyles="dashed", zorder=5, alpha=0.85)
            ax.clabel(cd, inline=True, fontsize=6.5, fmt="%.2g",
                      colors=TH["downdraft"])

    # 4) 风羽（每 3h，逐层）
    t_step = 3
    t_idx = np.arange(0, n_t, t_step)
    TT, PP = np.meshgrid(t_num[t_idx], levels)
    U, V = core.uv_from_speed_dir(WS[:, t_idx], WD[:, t_idx])
    ax.barbs(TT, PP, U, V, length=5.6, linewidth=0.5, color=TH["barb"],
             barb_increments=dict(half=5, full=10, flag=50),
             zorder=6, clip_on=True)

    # 样式
    ax.set_ylabel("气压 (hPa)", fontsize=11, color=TH["text"])
    ax.set_xlabel("时间 (UTC)", fontsize=11, color=TH["text"])
    ax.tick_params(colors=TH["text_dim"], labelsize=9)
    for sp in ax.spines.values():
        sp.set_color(TH["frame"])
    ax.grid(True, which="major", color=TH["grid"], linewidth=0.4, alpha=0.7)

    # 标题
    label, meta = dat["label"], dat["meta"]
    title = f"{label}" + (f" / {meta}" if meta else "")
    t0 = times[0].strftime("%Y-%m-%d %H:00 UTC")
    t1 = times[-1].strftime("%Y-%m-%d %H:00 UTC")
    fig.suptitle(f"{title}  相对湿度、温度、垂直速度、风  未来{n_t}小时序列图",
                 fontsize=14, fontweight="bold", y=0.985, color=TH["text"])
    fig.text(0.5, 0.94,
             f"{t0} ~ {t1}  |  Open-Meteo / {dat['model']}  |  地形高度≈{dat['elevation']:.0f}m",
             ha="center", fontsize=10, color=TH["text_dim"])

    # 图例
    vv_note = ("黑线: 垂直速度 (实线↑>0, 虚线↓<0, m/s)"
               if vv_present
               else "[注意] 垂直速度: 当前模式无此要素（建议 --model gfs_seamless）")
    legend_text = ("绿填色: 相对湿度 (%)    "
                   "红线: 温度 (实线>0°C, 虚线<0°C, 粗线=0°C)    "
                   f"{vv_note}    风羽: kt")
    fig.text(0.5, 0.012, legend_text, ha="center", fontsize=8,
             color=TH["text_dim"])

    import matplotlib.pyplot as _plt
    _plt.tight_layout(rect=[0, 0.03, 1, 0.92])

    if save_path:
        fig.savefig(save_path, dpi=150, facecolor=fig.get_facecolor(),
                    bbox_inches="tight")
        print(f"[OK] Saved: {save_path}")
    if show:
        _plt.show()
    else:
        _plt.close(fig)
    return fig


# ------------------------------ Main ------------------------------
def main():
    ap = argparse.ArgumentParser(description="时间-气压剖面序列图（重设计版）")
    ap.add_argument("--location", default="ZULZ", help="城市名 / ICAO / 'lat,lon'")
    ap.add_argument("--date", default="", help="起始日 YYYY-MM-DD（默认今天）")
    ap.add_argument("--hours", type=int, default=DEFAULT_HOURS)
    ap.add_argument("--model", default=core.DEFAULT_MODEL,
                    help="Open-Meteo 模式（默认 gfs_seamless，带垂直速度）")
    ap.add_argument("--icing", action="store_true", default=ICING_OVERLAY,
                    help="叠加积冰风险包络")
    ap.add_argument("--save", action="store_true", default=SAVE)
    ap.add_argument("--no-show", action="store_true", default=not SHOW)
    args, _ = ap.parse_known_args()

    start = args.date.strip() or _date.today().isoformat()
    n_hours = max(24, min(240, args.hours))

    print(f"Fetching cross-section: {args.location} @ {start} +{n_hours}h ...")
    dat = fetch(args.location, start, n_hours, args.model)
    print(f"  Got {len(dat['times'])} hours x {len(LEVELS)} levels"
          f"  | vertical_velocity present: {dat['vv_present']}")

    slug = dat["label"].split()[0] if dat["label"] else "station"
    make_cross_section(
        dat, show=not args.no_show, icing_overlay=args.icing,
        save_path=(f"{slug}_xsection_{start}_{n_hours}h.png" if args.save else None))


if __name__ == "__main__":
    main()