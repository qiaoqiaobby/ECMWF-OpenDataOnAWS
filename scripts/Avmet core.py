#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
avmet_core —— 航空气象垂直结构产品 · 共享核心
=================================================
两个出图工具（Skew-T 探空图 / 时间-气压剖面图）共用的底座：
  - THEME          统一的浅色视觉主题（颜色 / 线宽 / 字号）
  - setup_cjk()    中文字体设置
  - resolve_location()  选址：城市名 / ICAO 四字码 / "lat,lon"
  - fetch_pressure_hourly()  Open-Meteo 气压层逐小时取数（自动选 Forecast / Historical）

数据来源：Open-Meteo（https://open-meteo.com）。
  - 默认模式 gfs_seamless：全球覆盖，且气压层提供 vertical_velocity（垂直速度，m/s）。
  - 可用 model= 切换：ecmwf_ifs（质量更高，但当前气压层【无】vertical_velocity）、
    cma_grapes_global、icon_seamless 等。

依赖：标准库 + numpy（取数仅用标准库 urllib）。
"""

import json
import urllib.parse
import urllib.request
from datetime import date as _date, datetime, timedelta, timezone

import numpy as np


# ============================ 数据源端点 ============================
HIST_API = "https://historical-forecast-api.open-meteo.com/v1/forecast"
FCST_API = "https://api.open-meteo.com/v1/forecast"
GEO_API = "https://geocoding-api.open-meteo.com/v1/search"
UA = {"User-Agent": "avmet/1.0 (aviation-vertical-structure)"}

# 默认模式：必须是「气压层带 vertical_velocity」的模式，否则剖面图缺一条腿。
DEFAULT_MODEL = "gfs_seamless"


# ============================ 统一视觉主题（浅色） ============================
# 两个产品共用同一套色板 / 字号，保证「跨视图一致性」。
THEME = {
    "fig_bg":      "#ffffff",   # 画布背景
    "axes_bg":     "#fbfbf9",   # 绘图区背景（极浅暖灰，减少纯白刺眼）
    "grid":        "#d9d9d2",   # 网格线
    "frame":       "#9aa0aa",   # 边框 / 刻度
    "text":        "#26292f",   # 主文字
    "text_dim":    "#6b7078",   # 次要文字
    "temp":        "#d22f2f",   # 温度（暖红）
    "temp_warm":   "#d22f2f",   # T>0 实线
    "temp_cold":   "#d22f2f",   # T<0 虚线（同色，靠线型区分）
    "zero_c":      "#b00000",   # 0°C 加粗线（freezing level，积冰关键）
    "dewpoint":    "#1f7a3d",   # 露点（绿）
    "parcel":      "#222222",   # 气块路径
    "updraft":     "#1a1a1a",   # 垂直速度 上升（实线）
    "downdraft":   "#1a1a1a",   # 垂直速度 下沉（虚线）
    "barb":        "#33373d",   # 风羽
    "cape":        "#e8743b",   # CAPE 阴影 / 暖参数
    "cin":         "#3b78c2",   # CIN 阴影 / 动力参数
    # 相对湿度填色（0→100%）。浅→深绿，留白表示干区。
    "rh_bounds":   [0, 30, 40, 50, 60, 70, 80, 90, 100],
    "rh_colors":   ["#ffffff", "#eef6e6", "#d6ebc4", "#aedd8d",
                    "#7fcb5a", "#4faf31", "#2f8d1d", "#1c6912"],
}

# 中文字体候选（按优先级）
_CJK_CANDIDATES = [
    "Microsoft YaHei", "SimHei", "PingFang SC", "Hiragino Sans GB",
    "Noto Sans CJK SC", "Source Han Sans SC", "WenQuanYi Zen Hei",
    "Noto Sans CJK JP", "Droid Sans Fallback",
]


def setup_cjk():
    """配置中文字体；找不到也不报错（退回 DejaVu Sans，中文可能显示为方块）。"""
    from matplotlib import font_manager, rcParams
    installed = {f.name for f in font_manager.fontManager.ttflist}
    avail = [c for c in _CJK_CANDIDATES if c in installed]
    rcParams["font.sans-serif"] = avail + ["DejaVu Sans"]
    rcParams["axes.unicode_minus"] = False
    return bool(avail)


# ============================ HTTP ============================
def get_json(url, timeout=60):
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8"))


# ============================ 选址 ============================
# 常用 ICAO 四字码 → (lat, lon, 中文名, 行政区)。可自行扩充。
ICAO = {
    "ZULZ": (28.85, 105.39, "泸州云龙", "四川 / 中国"),
    "ZPJH": (21.97, 100.76, "景洪嘎洒", "云南 / 中国"),
    "ZUUU": (30.58, 103.95, "成都双流", "四川 / 中国"),
    "ZUTF": (30.32, 104.84, "成都天府", "四川 / 中国"),
    "ZUCK": (29.72, 106.64, "重庆江北", "重庆 / 中国"),
    "ZBAA": (40.08, 116.58, "北京首都", "北京 / 中国"),
    "ZBAD": (40.17, 116.41, "北京大兴", "北京 / 中国"),
    "ZSPD": (31.14, 121.81, "上海浦东", "上海 / 中国"),
    "ZSSS": (31.20, 121.34, "上海虹桥", "上海 / 中国"),
    "ZGGG": (23.39, 113.30, "广州白云", "广东 / 中国"),
    "ZGSZ": (22.64, 113.81, "深圳宝安", "广东 / 中国"),
    "ZLXY": (34.44, 108.75, "西安咸阳", "陕西 / 中国"),
    "ZWWW": (43.91, 87.47, "乌鲁木齐", "新疆 / 中国"),
    "ZULS": (29.67, 91.09, "拉萨贡嘎", "西藏 / 中国"),
    "ZUNZ": (29.31, 94.33, "林芝米林", "西藏 / 中国"),
    "ZUGY": (26.54, 106.80, "贵阳龙洞堡", "贵州 / 中国"),
    "ZUKD": (25.85, 102.93, "昆明长水", "云南 / 中国"),
    "ZPPP": (25.10, 102.92, "昆明（旧）", "云南 / 中国"),
}


class LocationError(RuntimeError):
    pass


def resolve_location(text):
    """
    解析地点，返回 (lat, lon, label, meta)。
    支持三种写法：
      1) "lat,lon"     —— 直接经纬度
      2) ICAO 四字码   —— 查内置表（不联网）
      3) 城市名        —— 走 Open-Meteo Geocoding（需联网）
    """
    text = (text or "").strip()
    if not text:
        raise LocationError("空地点")

    # 1) 经纬度
    parts = text.replace("，", ",").split(",")
    if len(parts) == 2:
        try:
            lat, lon = float(parts[0]), float(parts[1])
            if -90 <= lat <= 90 and -180 <= lon <= 180:
                return lat, lon, f"{lat:.2f}N {lon:.2f}E", ""
        except ValueError:
            pass

    # 2) ICAO
    upper = text.upper()
    if upper in ICAO:
        lat, lon, name, meta = ICAO[upper]
        return lat, lon, f"{upper} {name}", meta

    # 3) 城市名（联网）
    url = f"{GEO_API}?name={urllib.parse.quote(text)}&count=1&language=zh&format=json"
    data = get_json(url)
    results = data.get("results") or []
    if not results:
        raise LocationError(f"未找到地点：{text}")
    it = results[0]
    meta = " / ".join(x for x in [it.get("admin1"), it.get("country")] if x)
    return it["latitude"], it["longitude"], it["name"], meta


# ============================ 取数 ============================
def choose_base_api(start_date):
    """近两天内（含未来）用 Forecast API，更早用 Historical Forecast API。"""
    today = _date.today()
    qs = _date.fromisoformat(start_date)
    return FCST_API if qs >= today - timedelta(days=2) else HIST_API


def fetch_pressure_hourly(lat, lon, start_date, end_date, levels,
                          variables, surface_vars=None, model=DEFAULT_MODEL,
                          wind_unit="kn", timeout=60, verbose=True):
    """
    取气压层逐小时数据。
      levels        : [1000, 925, ...]（hPa）
      variables     : 气压层要素名，如 ["temperature","relative_humidity",
                      "wind_speed","wind_direction","vertical_velocity","dew_point",
                      "geopotential_height"]
      surface_vars  : 地面要素名，如 ["temperature_2m","surface_pressure"]
      model         : Open-Meteo 模式串（None 或 "" → best_match）
    返回：dict，含
      times(list[datetime,UTC]), levels(np.array), 各要素 (n_lev × n_t) 矩阵,
      surface(dict), lat, lon, elevation, model, base_api
    """
    surface_vars = surface_vars or []
    params = [f"{v}_{lev}hPa" for lev in levels for v in variables]
    params += list(surface_vars)

    base = choose_base_api(start_date)
    url = (f"{base}?latitude={lat}&longitude={lon}"
           f"&start_date={start_date}&end_date={end_date}"
           f"&hourly={','.join(params)}"
           f"&wind_speed_unit={wind_unit}&timezone=UTC")
    if model:
        url += f"&models={urllib.parse.quote(model)}"

    if verbose:
        host = base.split("//")[1].split("/")[0]
        print(f"  API: {host}  | model={model or 'best_match'}")
        print(f"  Range: {start_date} ~ {end_date}")

    data = get_json(url, timeout=timeout)
    if isinstance(data, dict) and "error" in data:
        raise RuntimeError(f"Open-Meteo error: {data.get('reason', '')}")

    h = data.get("hourly", {})
    times_raw = h.get("time", [])
    n_t = len(times_raw)
    times = [datetime.fromisoformat(t).replace(tzinfo=timezone.utc)
             for t in times_raw]

    n_lev = len(levels)
    out_vars = {}
    var_present = {}
    for v in variables:
        M = np.full((n_lev, n_t), np.nan)
        any_data = False
        for j, lev in enumerate(levels):
            arr = h.get(f"{v}_{lev}hPa", [])
            for i in range(min(n_t, len(arr))):
                if arr[i] is not None:
                    M[j, i] = arr[i]
                    any_data = True
        out_vars[v] = M
        var_present[v] = any_data

    surf = {}
    for sv in surface_vars:
        arr = h.get(sv, [])
        surf[sv] = [a for a in arr]  # 原样保留

    return {
        "times": times,
        "levels": np.array(levels, dtype=float),
        "vars": out_vars,
        "var_present": var_present,
        "surface": surf,
        "lat": data.get("latitude", lat),
        "lon": data.get("longitude", lon),
        "elevation": data.get("elevation", 0),
        "model": model or "best_match",
        "base_api": base,
    }


# ============================ 风分量 ============================
def uv_from_speed_dir(ws, wd):
    """气象风向（来向，度）→ 风矢 u(东向), v(北向)。"""
    u = -ws * np.sin(np.radians(wd))
    v = -ws * np.cos(np.radians(wd))
    return u, v


if __name__ == "__main__":
    # 自检：选址（离线部分）
    for q in ["ZULZ", "30.58,103.95"]:
        print(q, "->", resolve_location(q))