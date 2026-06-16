#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
ERA5 历史天气 · 逐小时回放（命令行 / IDE 版）
================================================
查询并可视化 ERA5 再分析数据中，某地、某一天 24 小时的大气状态。
数据来源：Open-Meteo Historical Weather API（底层为 ECMWF 的 ERA5 / ERA5-Land）。

用法一（IDE）：直接修改下方 CONFIG 区域的几个变量，然后点 Run 运行。
用法二（命令行）：
    python era5_weather.py --location 上海 --date 2023-08-15
    python era5_weather.py --location "31.23,121.47" --date 2023-08-15 --model era5_land --save-plot

依赖：
    pip install matplotlib        # 仅画图需要；不装也能输出文字报告
（HTTP 请求只用到 Python 标准库，无需安装 requests。）
"""

import sys
import csv
import json
import argparse
import urllib.parse
import urllib.request
from datetime import date as _date, timedelta

# ============================ CONFIG（IDE 运行时改这里）============================
LOCATION   = "北京"        # 城市名，或 "纬度,经度"，例如 "31.23,121.47"
DATE       = ""            # 留空 = 自动取 7 天前；或写 "2023-08-15"
MODEL      = "era5"        # "era5"（全球，含海洋） 或 "era5_land"（陆地，分辨率更高）
SHOW_PLOT  = True          # 运行后弹出图表窗口
SAVE_PLOT  = False         # 另存为 PNG
SAVE_CSV   = False         # 导出逐小时数据为 CSV
OUTPUT_DIR = "."           # 保存目录
# ==============================================================================

ARCHIVE = "https://archive-api.open-meteo.com/v1/archive"
GEO     = "https://geocoding-api.open-meteo.com/v1/search"
HOURLY  = ["temperature_2m", "relative_humidity_2m", "precipitation",
           "wind_speed_10m", "wind_direction_10m", "cloud_cover",
           "surface_pressure", "weather_code"]
DAILY   = ["weather_code", "temperature_2m_max", "temperature_2m_min",
           "precipitation_sum", "wind_speed_10m_max", "sunrise", "sunset"]
UA = {"User-Agent": "era5-weather-script/1.0"}

# 画图依赖按需加载，缺失也不影响文字报告
try:
    import numpy as np
    import matplotlib
    import matplotlib.pyplot as plt
    HAVE_PLOT = True
except Exception:
    HAVE_PLOT = False


# ------------------------------ 网络请求 ------------------------------
def _get_json(url):
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read().decode("utf-8"))


def resolve_location(text):
    """把用户输入解析成 (lat, lon, label, meta)。支持城市名或 '纬度,经度'。"""
    text = text.strip()
    # 直接坐标
    parts = text.replace("，", ",").split(",")
    if len(parts) == 2:
        try:
            lat, lon = float(parts[0]), float(parts[1])
            if -90 <= lat <= 90 and -180 <= lon <= 180:
                return lat, lon, "自定义坐标", ""
        except ValueError:
            pass
    # 地名地理编码
    url = f"{GEO}?name={urllib.parse.quote(text)}&count=1&language=zh&format=json"
    data = _get_json(url)
    results = data.get("results") or []
    if not results:
        raise SystemExit(f"[FAIL] 找不到地点：{text}（可改用 '纬度,经度' 形式）")
    it = results[0]
    meta = " · ".join(x for x in [it.get("admin1"), it.get("country")] if x)
    return it["latitude"], it["longitude"], it["name"], meta


def fetch_era5(lat, lon, day, model):
    url = (f"{ARCHIVE}?latitude={lat}&longitude={lon}"
           f"&start_date={day}&end_date={day}"
           f"&hourly={','.join(HOURLY)}&daily={','.join(DAILY)}"
           f"&models={model}&timezone=auto")
    data = _get_json(url)
    if "error" in data:
        raise SystemExit("[FAIL] 接口返回错误：" + str(data.get("reason", "")))
    h = data.get("hourly", {})
    temps = h.get("temperature_2m")
    if not temps or all(v is None for v in temps):
        raise SystemExit("[FAIL] 该地点/日期暂无数据。\n"
                         "  - ERA5-Land 不覆盖海洋，海上点请用 --model era5\n"
                         "  - 最近约 5 天数据尚未发布，请选更早的日期")
    return data


# ------------------------------ 辅助 ------------------------------
def parse_hour(iso):
    """'2023-08-15T05:12' -> 5.2（小时，浮点）。"""
    if not iso or "T" not in iso:
        return None
    hh, mm = iso.split("T")[1].split(":")[:2]
    return int(hh) + int(mm) / 60.0


def hm(t):
    h = int(t); m = round((t - h) * 60)
    return f"{h:02d}:{m:02d}"


def compass(deg):
    if deg is None:
        return ""
    dirs = ["北", "东北", "东", "东南", "南", "西南", "西", "西北"]
    return dirs[round(deg / 45) % 8]


WMO = {0: "晴", 1: "晴间多云", 2: "多云", 3: "阴", 45: "雾", 48: "雾凇",
       51: "毛毛雨", 53: "毛毛雨", 55: "毛毛雨", 56: "冻毛毛雨", 57: "冻毛毛雨",
       61: "小雨", 63: "中雨", 65: "大雨", 66: "冻雨", 67: "冻雨",
       71: "小雪", 73: "中雪", 75: "大雪", 77: "雪粒",
       80: "阵雨", 81: "阵雨", 82: "强阵雨", 85: "阵雪", 86: "阵雪",
       95: "雷雨", 96: "雷雨伴冰雹", 99: "强雷雨伴冰雹"}


def f(v, n=1):
    return "—" if v is None else f"{v:.{n}f}"


# ------------------------------ 文字报告 ------------------------------
def print_report(data, label, meta, day):
    h, d = data["hourly"], data["daily"]
    cond = WMO.get((d.get("weather_code") or [None])[0], "—")
    head = f"{label}" + (f"（{meta}）" if meta else "")
    line = "─" * 56

    print("\n" + line)
    print(f"  {head}")
    print(f"  {data['latitude']:.3f}, {data['longitude']:.3f}  ·  {day}  ·  {cond}")
    print(line)
    print(f"  最高 {f(d['temperature_2m_max'][0])}°C   "
          f"最低 {f(d['temperature_2m_min'][0])}°C   "
          f"降水 {f(d['precipitation_sum'][0])} mm   "
          f"最大风 {f(d['wind_speed_10m_max'][0], 0)} km/h")
    sr, ss = (d.get("sunrise") or [None])[0], (d.get("sunset") or [None])[0]
    if sr and ss:
        print(f"  日出 {sr.split('T')[1]}   日落 {ss.split('T')[1]}")
    print(line)
    print(f"  {'时刻':<6}{'气温':>7}{'降水':>8}{'湿度':>7}{'风速':>9}{'云量':>7}")
    print("  " + "-" * 52)
    n = len(h["temperature_2m"])
    for i in range(n):
        wd = compass(h["wind_direction_10m"][i])
        print(f"  {i:02d}:00 "
              f"{f(h['temperature_2m'][i]):>7}"
              f"{f(h['precipitation'][i]):>8}"
              f"{f(h['relative_humidity_2m'][i], 0):>7}"
              f"{f(h['wind_speed_10m'][i], 0) + wd:>9}"
              f"{f(h['cloud_cover'][i], 0):>7}")
    print(line + "\n")


def export_csv(data, path):
    h = data["hourly"]
    cols = ["time"] + HOURLY
    n = len(h["temperature_2m"])
    with open(path, "w", newline="", encoding="utf-8-sig") as fp:
        w = csv.writer(fp)
        w.writerow(cols)
        for i in range(n):
            w.writerow([h["time"][i]] + [h[c][i] for c in HOURLY])
    print(f"[OK] 已导出 CSV：{path}")


# ------------------------------ 画图 ------------------------------
def build_sky_gradient(fr, fs, n=512):
    """根据日出/日落（小时的 0~1 占比）生成横向天色渐变 (n,3)。"""
    deep_night = (0.035, 0.078, 0.188); night = (0.05, 0.102, 0.227)
    dawn_glow  = (0.710, 0.435, 0.525); dawn  = (0.910, 0.604, 0.420)
    morning    = (0.435, 0.659, 0.863); midday = (0.663, 0.831, 0.960)
    dusk       = (0.878, 0.502, 0.353); dusk_glow = (0.604, 0.373, 0.525)
    if fr is None or fs is None:
        stops = [(0.0, night), (0.5, midday), (1.0, night)]
    else:
        stops = [(0.00, deep_night), (fr - 0.07, night), (fr - 0.02, dawn_glow),
                 (fr + 0.02, dawn), (fr + 0.09, morning), (0.50, midday),
                 (fs - 0.09, morning), (fs - 0.02, dusk), (fs + 0.02, dusk_glow),
                 (fs + 0.07, night), (1.00, deep_night)]
    pts, last = [], -1.0
    for pos, col in sorted(((min(1, max(0, p)), c) for p, c in stops)):
        if pos > last + 1e-4:
            pts.append((pos, col)); last = pos
    xs = np.array([p for p, _ in pts])
    cols = np.array([c for _, c in pts])
    sample = np.linspace(0, 1, n)
    grad = np.empty((n, 3))
    for c in range(3):
        grad[:, c] = np.interp(sample, xs, cols[:, c])
    return grad


def _dark(ax):
    ax.set_facecolor("#0d1322")
    for s in ax.spines.values():
        s.set_color("#2a3147")
    ax.tick_params(colors="#8b94ac", labelsize=8)
    ax.grid(True, color="white", alpha=0.06, linewidth=0.8)


def setup_cjk_font():
    """让图中的中文正常显示：优先选用系统里已安装的中文字体。"""
    import warnings
    from matplotlib import font_manager, rcParams
    candidates = ["Microsoft YaHei", "SimHei", "PingFang SC", "Hiragino Sans GB",
                  "Heiti SC", "STHeiti", "Noto Sans CJK SC", "Source Han Sans SC",
                  "WenQuanYi Zen Hei", "WenQuanYi Micro Hei", "Arial Unicode MS"]
    installed = {fn.name for fn in font_manager.fontManager.ttflist}
    avail = [c for c in candidates if c in installed]
    rcParams["font.sans-serif"] = avail + ["DejaVu Sans"]
    rcParams["axes.unicode_minus"] = False   # 负号正常显示
    if not avail:
        warnings.filterwarnings("ignore", message=r"Glyph \d+ .*missing from font")
        print("[INFO] 未检测到中文字体，图中中文可能显示为方框。\n"
              "  Windows/macOS 通常自带；Linux 可安装 Noto Sans CJK 或 文泉驿字体。")


def make_plots(data, label, meta, day, show=True, save_path=None):
    if not HAVE_PLOT:
        print("[INFO] 未安装 matplotlib，跳过画图（pip install matplotlib 后可启用）。")
        return
    setup_cjk_font()
    h, d = data["hourly"], data["daily"]
    temps = [v if v is not None else float("nan") for v in h["temperature_2m"]]
    x = np.arange(len(temps))
    sr_h = parse_hour((d.get("sunrise") or [None])[0])
    ss_h = parse_hour((d.get("sunset") or [None])[0])

    AMBER = "#f5b948"
    fig = plt.figure(figsize=(12, 7), facecolor="#090d1a")
    gs = fig.add_gridspec(2, 4, height_ratios=[3, 1.25], hspace=0.42, wspace=0.28,
                          left=0.06, right=0.97, top=0.88, bottom=0.08)

    # ---- 主图：气温 + 天色 ----
    ax = fig.add_subplot(gs[0, :])
    _dark(ax)
    vmin, vmax = np.nanmin(temps), np.nanmax(temps)
    if vmax - vmin < 2:
        vmax += 1; vmin -= 1
    pad = (vmax - vmin) * 0.18
    ylo, yhi = vmin - pad, vmax + pad

    fr = sr_h / 24 if sr_h is not None else None
    fs = ss_h / 24 if ss_h is not None else None
    grad = build_sky_gradient(fr, fs, 512).reshape(1, 512, 3)
    ax.imshow(grad, extent=[0, 24, ylo, yhi], aspect="auto", origin="lower",
              zorder=0, interpolation="bilinear")
    ax.set_xlim(0, 24); ax.set_ylim(ylo, yhi)

    ax.plot(x, temps, color=AMBER, lw=2.6, zorder=3, solid_capstyle="round",
            solid_joinstyle="round")

    vt = [(i, t) for i, t in enumerate(temps) if t == t]  # 去掉 nan
    if vt:
        imax = max(vt, key=lambda p: p[1]); imin = min(vt, key=lambda p: p[1])
        for (i, t), col, dy in [(imax, AMBER, 8), (imin, "#9fb4d8", -14)]:
            ax.scatter([i], [t], s=42, color=col, edgecolor="#0a0f1e",
                       linewidth=1.5, zorder=4)
            ax.annotate(f"{t:.1f}°", (i, t), textcoords="offset points",
                        xytext=(0, dy), ha="center", color=col, fontsize=10,
                        fontweight="bold")

    for hh, lab in [(sr_h, "日出"), (ss_h, "日落")]:
        if hh is not None:
            ax.axvline(hh, color="#ffe7bf", lw=1.1, ls=(0, (3, 4)), alpha=0.8, zorder=2)
            ax.text(hh, yhi, f"{lab} {hm(hh)}", color="#ffe7bf", fontsize=8.5,
                    ha="center", va="bottom")

    ax.set_xticks(range(0, 25, 3))
    ax.set_xticklabels([f"{t:02d}" for t in range(0, 25, 3)])
    ax.set_ylabel("气温 (°C)", color="#cdd4e6", fontsize=10)

    # ---- 副图 ----
    panels = [
        ("降水 (mm)", h["precipitation"], "#6fb1e6", "bar"),
        ("相对湿度 (%)", h["relative_humidity_2m"], "#5cc7e8", "line"),
        ("风速 (km/h)", h["wind_speed_10m"], "#8ad6a8", "line"),
        ("云量 (%)", h["cloud_cover"], "#aab4cf", "bar"),
    ]
    for col_i, (title, arr, color, kind) in enumerate(panels):
        sub = fig.add_subplot(gs[1, col_i])
        _dark(sub)
        vals = [v if v is not None else 0 for v in arr]
        xs = np.arange(len(vals))
        if kind == "bar":
            sub.bar(xs, vals, color=color, width=0.8, alpha=0.85)
        else:
            sub.plot(xs, vals, color=color, lw=1.8)
            sub.fill_between(xs, vals, color=color, alpha=0.10)
        sub.set_xlim(-0.5, len(vals) - 0.5)
        sub.set_xticks([0, 6, 12, 18, 23])
        sub.set_title(title, color="#8b94ac", fontsize=9, pad=6)

    cond = WMO.get((d.get("weather_code") or [None])[0], "")
    title = f"{label}" + (f" · {meta}" if meta else "")
    fig.suptitle(title, color="#e9ecf6", fontsize=16, fontweight="bold",
                 x=0.06, ha="left", y=0.965)
    fig.text(0.06, 0.915,
             f"{day}  ·  {cond}  ·  ERA5 再分析 / Open-Meteo",
             color="#8b94ac", fontsize=10.5, ha="left")

    if save_path:
        fig.savefig(save_path, dpi=130, facecolor=fig.get_facecolor())
        print(f"[OK] 已保存图表：{save_path}")
    if show:
        plt.show()
    else:
        plt.close(fig)


# ------------------------------ 主流程 ------------------------------
def main():
    ap = argparse.ArgumentParser(description="ERA5 历史天气查询与可视化")
    ap.add_argument("--location", default=LOCATION, help="城市名 或 '纬度,经度'")
    ap.add_argument("--date", default=DATE, help="YYYY-MM-DD（留空=7天前）")
    ap.add_argument("--model", default=MODEL, choices=["era5", "era5_land"])
    ap.add_argument("--save-plot", action="store_true", default=SAVE_PLOT)
    ap.add_argument("--save-csv", action="store_true", default=SAVE_CSV)
    ap.add_argument("--no-show", action="store_true", default=not SHOW_PLOT)
    args, _ = ap.parse_known_args()   # 兼容部分 IDE 注入的额外参数

    day = args.date.strip() or (_date.today() - timedelta(days=7)).isoformat()
    if day > (_date.today() - timedelta(days=5)).isoformat():
        print(f"[WARN] {day} 距今不足 5 天，ERA5 可能尚未发布该日数据。")

    print(f"正在查询 ERA5（{args.model}）：{args.location} @ {day} …")
    lat, lon, label, meta = resolve_location(args.location)
    data = fetch_era5(lat, lon, day, args.model)

    print_report(data, label, meta, day)

    if args.save_csv:
        export_csv(data, f"{OUTPUT_DIR}/era5_{day}.csv")

    make_plots(data, label, meta, day,
               show=not args.no_show,
               save_path=(f"{OUTPUT_DIR}/era5_{day}.png" if args.save_plot else None))


if __name__ == "__main__":
    main()