# -*- coding: utf-8 -*-
"""
航路垂直剖面图 (Route Vertical Cross-Section)  --  v2
======================================================
数据: Open-Meteo GFS API (GFS 0.25°)
      https://open-meteo.com/en/docs/gfs-api

v2 相对 v1 的修复 (对应对抗性审查结论):
  [P0-1] API 400 (不支持的气压层变量) -> 解析错误原因, 剔除违规层后自动重试
  [P0-2] 单位断言: 校验 hourly_units (风速 m/s / 温度 °C / 位势高度 m), 不符即中止,
         杜绝 km/h 被当 m/s 的静默 3.6 倍污染
  [P0-3] 计划航迹两端锚定实际地形标高, 不再穿透地形
  [P1-4] 时间滞后剖面: 按假定地速逐采样点计算 ETO, 各点取最近预报时次
  [P1-5] 图面标注切变诊断的垂直分辨率限制
  [P1-6] 露点分相计算 (水面/冰面 Magnus), 湿区阈值分层 (低层3°C/高层1.5°C)
  [P1-7] 位势高度低于地形的模式地下外推值置 NaN, 不参与等值线与标签
  [P1-8] 横轴标签最小间距抽稀, 避免 STAR 密集点重叠
  [P2]   API 响应本地缓存 / 双格式(.csv+.md)解析 / 数据获取时间标注 /
         点数不符时提示重复坐标原因 / --selftest 离线自测入口

v3 新增: ADS-B 实际航迹模式
  输入含 Timestamp/Position 表头的 ADS-B CSV 时自动进入该模式:
  - 采样线取自实际飞行轨迹 (非导航点连线)
  - 剖面上的高度线为 ADS-B 实际气压高度 (取代示意计划航迹)
  - 各采样点按实际过点时刻取气象时次 (取代假定地速 ETO)
  - 历史航班自动改用 Open-Meteo Historical Forecast API (归档的 GFS 输出)
  - --waypoints 提供的导航点仅当落在轨迹 WP_MATCH_KM 内时才用于横轴标注

v4: 数据源 ECMWF -> GFS (气压层 13 -> 23) + 三次样条上采样平滑等值线 + 纵轴 km
v4.1: 横轴导航点不再抽稀 (密集标签错行显示) + 蓝色模拟航线常驻,
      ADS-B 模式下与绿色实际高度线形成 模拟 vs 实际 对比

用法:
  在 IDE 中直接运行本文件                               # 使用下方 IDE 默认配置
  python route_cross_section.py data/MU9612_3bab0ccf.csv      # ADS-B 轨迹
  python route_cross_section.py data/waypoints_VHHH_ZPJH.csv  # 导航点 CSV
  python route_cross_section.py doc/pmdoc/VHHH-ZPJH-01-航路导航点.md
  python route_cross_section.py --selftest                    # 离线合成数据自测
依赖: pip install requests numpy matplotlib
      scipy 可选 (等值线三次样条平滑, 缺失时退回粗网格直画)
"""

import os
import json
import csv as _csv
import hashlib
import argparse
import datetime as _dt
from pathlib import Path
import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.font_manager as fm

try:
    from scipy.ndimage import zoom as _sp_zoom
except ImportError:
    _sp_zoom = None   # 缺失时等值线退回粗网格直画

# ======================================================================
# 0. 配置
# ======================================================================
SCRIPT_DIR = Path(__file__).resolve().parent
PROJECT_DIR = SCRIPT_DIR.parent

# IDE 无参数运行配置：需要切换航路或输出位置时，只修改这里即可。
IDE_INPUT_FILE = PROJECT_DIR / "data" / "input" / "MU9658_40fd64b6.csv"   # ADS-B 或导航点文件
IDE_WAYPOINTS_FILE = PROJECT_DIR / "data" / "input" / "waypoints_VHHH_ZPPP.csv"  # ADS-B 模式标注用
IDE_OUTPUT_FILE = PROJECT_DIR / "route_cross_section.png"
IDE_SELFTEST_OUTPUT_FILE = PROJECT_DIR / "route_cross_section_selftest.png"

API_URL  = "https://api.open-meteo.com/v1/gfs"
HIST_API_URL = "https://historical-forecast-api.open-meteo.com/v1/forecast"
ELEV_URL = "https://api.open-meteo.com/v1/elevation"

SAMPLE_STEP_KM  = 25.0     # 航路采样步长
DEP_HOUR_UTC    = 3.0      # 计划离场时刻 (UTC 小时, 可带小数)
GROUND_SPEED_KT = 450.0    # 假定平均地速 -> 用于逐点 ETO 计算 [P1-4]
CRUISE_ALT_M    = 11600
CLIMB_DIST_KM   = 180
DESC_DIST_KM    = 200

LEVELS = [1000, 975, 950, 925, 900, 850, 800, 750, 700, 650,
          600, 550, 500, 450, 400, 350, 300, 250, 200, 150, 100, 70, 50]

CACHE_DIR    = PROJECT_DIR / ".om_cache"
CACHE_TTL_S  = 3600        # 缓存有效期 1 小时 [P2]
MIN_TICK_GAP_KM = 40       # 横轴标签最小间距 [P1-8]
WP_MATCH_KM  = 40          # 导航点距轨迹超过该值不用于标注 (v3)
HIST_MIN_AGE_D = 3         # 航班早于该天数 -> 历史存档 API (归档约有 2 天延迟)

EARTH_R = 6371.0
KT_PER_MS = 1.94384
M_PER_FT  = 0.3048

# 中文字体自适应
for f in ["Noto Sans CJK SC", "Source Han Sans SC", "SimHei", "Microsoft YaHei"]:
    if any(f.lower() in x.name.lower() for x in fm.fontManager.ttflist):
        plt.rcParams["font.sans-serif"] = [f]
        HAS_CJK = True
        break
else:
    HAS_CJK = False
plt.rcParams["axes.unicode_minus"] = False

def L(zh, en):
    return zh if HAS_CJK else en

def bjt_stamp():
    """标题用生成时刻, 北京时间: 2026年8月5日 09:29:10(UTC+8)"""
    t = _dt.datetime.now(_dt.timezone.utc) + _dt.timedelta(hours=8)
    return f"{t.year}年{t.month}月{t.day}日 {t:%H:%M:%S}(UTC+8)"

# ======================================================================
# 1. 解析导航点文件 (自适应: 标准 CSV / Markdown 管道表) [P2]
# ======================================================================
def _rows_to_wpts(rows, src):
    """列约定: [序号, 代号, 类型/名称, 航段, 纬度, 经度, ...]"""
    wpts = []
    for cells in rows:
        if len(cells) < 6:
            continue
        head = cells[0].strip()
        if head in ("序号",) or (head and set(head) <= set("-: ")):
            continue
        try:
            lat = float(cells[4])
            lon = float(cells[5])
        except (ValueError, IndexError):
            continue
        if not (-90 <= lat <= 90 and -180 <= lon <= 180):
            raise ValueError(
                f"{src}: 导航点 {cells[1]} 坐标越界 ({lat}, {lon}), "
                f"请检查纬度/经度列是否颠倒")
        wpts.append({"code": cells[1].strip(), "name": cells[2].strip(),
                     "lat": lat, "lon": lon})
    return wpts

def parse_waypoint_table(path):
    """
    自动识别:
      A. Markdown 管道表 (文件中任意位置出现 | ... | 表格行)
      B. 标准逗号分隔 CSV (.csv)
    utf-8-sig 兼容 Excel 导出的 BOM 头。
    """
    with open(path, encoding="utf-8-sig") as f:
        lines = f.read().splitlines()

    table_lines = [l for l in lines if l.strip().startswith("|")]
    if table_lines:
        rows = [[c.strip() for c in l.strip().strip("|").split("|")]
                for l in table_lines]
    else:
        rows = list(_csv.reader(lines))

    wpts = _rows_to_wpts(rows, path)
    if len(wpts) < 2:
        raise ValueError(f"从 {path} 只解析到 {len(wpts)} 个导航点, 请检查文件格式")

    dedup = [wpts[0]]
    for w in wpts[1:]:
        if abs(w["lat"] - dedup[-1]["lat"]) < 1e-6 and \
           abs(w["lon"] - dedup[-1]["lon"]) < 1e-6:
            print(f"[warn] 相邻重复坐标点已合并: {w['code']}")
            continue
        dedup.append(w)
    return dedup

# ======================================================================
# 1b. ADS-B 实际航迹解析 (v3)
# ======================================================================
def is_adsb_csv(path):
    with open(path, encoding="utf-8-sig") as f:
        head = [c.strip().lower() for c in f.readline().split(",")]
    return "timestamp" in head and "position" in head

def parse_adsb_track(path):
    """列约定: Timestamp,UTC,Callsign,"lat,lon",Altitude(ft),Speed,Direction
    地面行的 Altitude=0 是在地标志而非真实高度 (机场标高可能远高于 0),
    故严格只保留空中点; 首末段若有覆盖缺口, 剖面止于最后一个空中报文。"""
    pts = []
    with open(path, encoding="utf-8-sig") as f:
        for row in _csv.DictReader(f):
            try:
                lat_s, lon_s = row["Position"].split(",")
                pts.append({"t": int(row["Timestamp"]),
                            "utc": row["UTC"].strip(),
                            "callsign": row.get("Callsign", "").strip(),
                            "lat": float(lat_s), "lon": float(lon_s),
                            "alt_m": float(row["Altitude"]) * M_PER_FT})
            except (KeyError, ValueError):
                continue
    airborne = [i for i, p in enumerate(pts) if p["alt_m"] > 0]
    if len(airborne) < 10:
        raise ValueError(f"{path}: 空中数据点仅 {len(airborne)} 个, 不足以绘制剖面")
    pts = pts[airborne[0]: airborne[-1] + 1]
    print(f"[v3] ADS-B 轨迹 {pts[0]['callsign']}: 掐除地面段后 {len(pts)} 点, "
          f"{pts[0]['utc']} ({pts[0]['alt_m']:.0f}m) -> "
          f"{pts[-1]['utc']} ({pts[-1]['alt_m']:.0f}m)")
    return pts

def build_track_samples(track, step_km):
    """沿实际轨迹按 step_km 重采样 (气象请求点), 同时返回全分辨率
    距离/高度序列用于画实际剖面。经度线性插值, 不处理跨 180° 航迹。"""
    lat = np.array([p["lat"] for p in track])
    lon = np.array([p["lon"] for p in track])
    alt = np.array([p["alt_m"] for p in track])
    ts  = np.array([p["t"] for p in track], dtype=float)

    seg = haversine_km(lat[:-1], lon[:-1], lat[1:], lon[1:])
    cum = np.concatenate([[0.0], np.cumsum(seg)])
    keep = np.concatenate([[True], np.diff(cum) > 1e-6])  # np.interp 要求 x 递增
    lat, lon, alt, ts, cum = lat[keep], lon[keep], alt[keep], ts[keep], cum[keep]

    total = cum[-1]
    n = int(total / step_km) + 2
    s_dist = np.linspace(0, total, n)
    s_lat = [round(float(v), 4) for v in np.interp(s_dist, cum, lat)]
    s_lon = [round(float(v), 4) for v in np.interp(s_dist, cum, lon)]
    s_t   = np.interp(s_dist, cum, ts)
    full = {"cum": cum, "lat": lat, "lon": lon, "alt": alt}
    return s_dist, s_lat, s_lon, s_t, full

def actual_time_indices(hourly_time, sample_epochs):
    """[v3] 逐采样点用 ADS-B 实际过点时刻取最近气象时次 (取代假定地速 ETO)"""
    t0 = _dt.datetime.fromisoformat(hourly_time[0]).replace(
        tzinfo=_dt.timezone.utc)
    abs_hours = np.array([
        (_dt.datetime.fromisoformat(t).replace(tzinfo=_dt.timezone.utc)
         - t0).total_seconds() / 3600.0 for t in hourly_time])
    rel = (np.asarray(sample_epochs) - t0.timestamp()) / 3600.0
    idx = np.array([int(np.argmin(np.abs(abs_hours - r))) for r in rel])
    worst = float(np.max(np.abs(abs_hours[idx] - rel)))
    if worst > 1.5:
        print(f"[warn] 有采样点与最近气象时次相差 {worst:.1f} h, 请检查日期范围")
    used = sorted({hourly_time[i] for i in idx})
    return idx, used

def match_waypoints_to_track(wpts, cum, lat, lon, max_km):
    """导航点投影到轨迹: 只保留最近距离 <= max_km 的点, 返回 (里程, 代号) 列表"""
    ticks, skipped = [], []
    for w in wpts:
        d = haversine_km(w["lat"], w["lon"], lat, lon)
        j = int(np.argmin(d))
        if d[j] <= max_km:
            ticks.append((float(cum[j]), w["code"]))
        else:
            skipped.append(f"{w['code']}({d[j]:.0f}km)")
    if skipped:
        print(f"[v3] 距轨迹超 {max_km} km 不标注: {', '.join(skipped)}")
    return sorted(ticks)

# ======================================================================
# 2. 航路几何
# ======================================================================
def haversine_km(lat1, lon1, lat2, lon2):
    p1, p2 = np.radians(lat1), np.radians(lat2)
    dp = np.radians(lat2 - lat1)
    dl = np.radians(lon2 - lon1)
    a = np.sin(dp/2)**2 + np.cos(p1)*np.cos(p2)*np.sin(dl/2)**2
    return 2 * EARTH_R * np.arcsin(np.sqrt(a))

def slerp(lat1, lon1, lat2, lon2, f):
    def to_vec(lat, lon):
        la, lo = np.radians(lat), np.radians(lon)
        return np.array([np.cos(la)*np.cos(lo), np.cos(la)*np.sin(lo), np.sin(la)])
    v1, v2 = to_vec(lat1, lon1), to_vec(lat2, lon2)
    omega = np.arccos(np.clip(np.dot(v1, v2), -1, 1))
    if omega < 1e-10:
        v = v1
    else:
        v = (np.sin((1-f)*omega)*v1 + np.sin(f*omega)*v2) / np.sin(omega)
    return (np.degrees(np.arcsin(v[2])),
            np.degrees(np.arctan2(v[1], v[0])))

def build_route_samples(wpts, step_km):
    wp_dist = [0.0]
    for i in range(1, len(wpts)):
        wp_dist.append(wp_dist[-1] + haversine_km(
            wpts[i-1]["lat"], wpts[i-1]["lon"], wpts[i]["lat"], wpts[i]["lon"]))
    total = wp_dist[-1]
    n = max(int(total / step_km) + 1, len(wpts))
    s_dist = np.linspace(0, total, n)

    s_lat, s_lon = [], []
    seg = 0
    for d in s_dist:
        while seg < len(wpts) - 2 and d > wp_dist[seg+1]:
            seg += 1
        seg_len = wp_dist[seg+1] - wp_dist[seg]
        f = 0.0 if seg_len == 0 else (d - wp_dist[seg]) / seg_len
        la, lo = slerp(wpts[seg]["lat"], wpts[seg]["lon"],
                       wpts[seg+1]["lat"], wpts[seg+1]["lon"], np.clip(f, 0, 1))
        s_lat.append(round(la, 4))
        s_lon.append(round(lo, 4))
    return s_dist, s_lat, s_lon, np.array(wp_dist)

# ======================================================================
# 3. 数据获取: 缓存 / 400 容错重试 / 单位断言
# ======================================================================
def _cached_get(url, params, tag):
    """[P2] 本地缓存: 相同请求 1 小时内直接复用, 开发调参不重复消耗配额"""
    os.makedirs(CACHE_DIR, exist_ok=True)
    key = hashlib.md5(json.dumps([url, sorted(params.items())],
                                 ensure_ascii=False).encode()).hexdigest()
    fp = os.path.join(CACHE_DIR, f"{tag}_{key}.json")
    if os.path.exists(fp) and (os.path.getmtime(fp) > _tnow() - CACHE_TTL_S):
        print(f"[cache] 命中缓存 {fp}")
        with open(fp, encoding="utf-8") as f:
            return json.load(f), 200
    import requests
    # identity: 大响应冷请求 (服务端生成 >10s) 经代理转发 gzip 分块流易被掐断
    r = requests.get(url, params=params, timeout=120,
                     headers={"Accept-Encoding": "identity"})
    if r.status_code == 200:
        with open(fp, "w", encoding="utf-8") as f:
            json.dump(r.json(), f, ensure_ascii=False)
    return (r.json() if r.headers.get("content-type", "").startswith(
            "application/json") else {}), r.status_code

def _tnow():
    import time
    return time.time()

def fetch_profiles(lats, lons, levels, time_params=None,
                   api_url=API_URL, tag="gfs"):
    """[P0-1] 400 错误 -> 解析 reason 中的违规气压层, 剔除后重试 (最多 3 次)
    [v3] time_params/api_url 可切换到历史存档 API (start_date/end_date)"""
    levels = list(levels)
    for attempt in range(3):
        var_names = []
        for lv in levels:
            var_names += [f"temperature_{lv}hPa",
                          f"relative_humidity_{lv}hPa",
                          f"wind_speed_{lv}hPa",
                          f"wind_direction_{lv}hPa",
                          f"geopotential_height_{lv}hPa"]
        params = {
            "latitude":  ",".join(map(str, lats)),
            "longitude": ",".join(map(str, lons)),
            "hourly":    ",".join(var_names),
            "timezone": "UTC",
            "wind_speed_unit": "ms",
        }
        params.update(time_params or {"forecast_days": 2})   # 默认覆盖跨日 ETO
        print(f"[Open-Meteo GFS] 请求 {len(lats)} 点 x {len(levels)} 层 "
              f"(attempt {attempt+1}) ...")
        data, status = _cached_get(api_url, params, tag)
        if status == 200:
            if isinstance(data, dict):
                data = [data]
            return data, levels
        if status == 400:
            reason = (data or {}).get("reason", "")
            bad = [lv for lv in levels if f"{lv}hPa" in reason]
            if bad:
                print(f"[P0-1] API 不支持气压层 {bad} hPa, 剔除后重试. "
                      f"reason: {reason[:120]}")
                levels = [lv for lv in levels if lv not in bad]
                if len(levels) < 4:
                    raise RuntimeError("可用气压层不足 4 层, 无法绘制剖面")
                continue
            raise RuntimeError(f"API 400 且无法定位违规变量: {reason}")
        raise RuntimeError(f"API HTTP {status}: {str(data)[:200]}")
    raise RuntimeError("重试 3 次后仍失败")

def assert_units(data, levels):
    """[P0-2] fail-fast 单位断言 -- 本函数是全脚本最重要的一段防御"""
    units = data[0].get("hourly_units", {})
    lv = levels[0]
    expect = {
        f"temperature_{lv}hPa":        {"°C", "celsius"},
        f"wind_speed_{lv}hPa":         {"m/s", "ms"},
        f"geopotential_height_{lv}hPa": {"m", "meter", "gpm"},
        f"relative_humidity_{lv}hPa":  {"%"},
    }
    for k, ok in expect.items():
        got = units.get(k)
        if got is None:
            print(f"[warn] 响应未含 {k} 的单位声明, 无法校验")
            continue
        if got not in ok:
            raise RuntimeError(
                f"单位断言失败: {k} 返回单位 '{got}', 期望 {ok}. "
                f"若继续将导致全图数值静默错误 (如 km/h 被当 m/s 虚高 3.6 倍), 已中止")
    print("[P0-2] 单位断言通过:",
          {k: units.get(k) for k in expect if units.get(k)})

def fetch_terrain(lats, lons):
    try:
        data, status = _cached_get(
            ELEV_URL,
            {"latitude": ",".join(map(str, lats)),
             "longitude": ",".join(map(str, lons))}, "elev")
        if status != 200:
            raise RuntimeError(f"HTTP {status}")
        return np.array(data["elevation"], dtype=float)
    except Exception as e:
        print(f"[warn] 地形数据获取失败, 以 0 填充: {e}")
        return np.zeros(len(lats))

# ======================================================================
# 4. 时间滞后剖面 [P1-4] 与矩阵组装
# ======================================================================
def eto_time_indices(hourly_time, dist_km, dep_hour_utc, gs_kt):
    """逐采样点: ETO = 离场时刻 + 沿线距离/地速, 取最近可用预报时次"""
    t0 = _dt.datetime.fromisoformat(hourly_time[0])
    abs_hours = np.array([
        (_dt.datetime.fromisoformat(t) - t0).total_seconds() / 3600.0
        for t in hourly_time])
    # 离场绝对小时 (相对返回序列首时次)
    dep_abs = dep_hour_utc - t0.hour - t0.minute / 60.0
    if dep_abs < 0:
        dep_abs += 24.0
    eto_abs = dep_abs + dist_km / (gs_kt * 1.852)
    idx = np.array([int(np.argmin(np.abs(abs_hours - e))) for e in eto_abs])
    used = sorted({hourly_time[i] for i in idx})
    return idx, used

def build_matrices(data, levels, idx_per_point):
    nx = len(data)
    mats = {k: np.full((len(levels), nx), np.nan)
            for k in ("T", "RH", "WS", "WD", "GH")}

    def grab(pt, name, ti):
        arr = pt["hourly"].get(name)
        if arr is None or arr[ti] is None:
            return np.nan
        return float(arr[ti])

    for j, pt in enumerate(data):
        ti = int(idx_per_point[j])
        for i, lv in enumerate(levels):
            mats["T"][i, j]  = grab(pt, f"temperature_{lv}hPa", ti)
            mats["RH"][i, j] = grab(pt, f"relative_humidity_{lv}hPa", ti)
            mats["WS"][i, j] = grab(pt, f"wind_speed_{lv}hPa", ti)
            mats["WD"][i, j] = grab(pt, f"wind_direction_{lv}hPa", ti)
            mats["GH"][i, j] = grab(pt, f"geopotential_height_{lv}hPa", ti)

    keep = [i for i in range(len(levels))
            if not np.all(np.isnan(mats["GH"][i]))]
    dropped = [levels[i] for i in range(len(levels)) if i not in keep]
    if dropped:
        print(f"[info] 整层无数据已剔除: {dropped} hPa")
    levels = [levels[i] for i in keep]
    for k in mats:
        mats[k] = mats[k][keep]
    return levels, mats

def mask_subterrain(mats, terrain):
    """[P1-7] 位势高度低于地形的地下外推值置 NaN (GH 保留作纵坐标)"""
    below = mats["GH"] < terrain[None, :]
    n = int(np.sum(below))
    for k in ("T", "RH", "WS", "WD"):
        mats[k] = np.where(below, np.nan, mats[k])
    if n:
        print(f"[P1-7] 掩蔽地下外推格点 {n} 个")
    return mats

# ======================================================================
# 5. 派生量
# ======================================================================
def dewpoint_phase_aware(T, RH):
    """[P1-6] Magnus 公式分相: T>=0°C 水面 (17.62/243.12), T<0°C 冰面 (22.46/272.62)"""
    RH = np.clip(RH, 1, 100)
    a = np.where(T >= 0, 17.62, 22.46)
    b = np.where(T >= 0, 243.12, 272.62)
    gamma = np.log(RH / 100.0) + a * T / (b + T)
    return b * gamma / (a - gamma)

def wind_uv(WS, WD):
    rad = np.radians(WD)
    return -WS * np.sin(rad), -WS * np.cos(rad)

def vertical_shear(U, V, GH):
    dU = np.diff(U, axis=0)
    dV = np.diff(V, axis=0)
    dZ = np.diff(GH, axis=0) / 1000.0
    with np.errstate(invalid="ignore", divide="ignore"):
        shear = np.sqrt(dU**2 + dV**2) / np.abs(dZ)
    return shear, (GH[:-1] + GH[1:]) / 2.0, dZ

# ======================================================================
# 6. 绘图
# ======================================================================
def plan_profile(dist, terrain, cruise, climb_km, desc_km):
    """[P0-3] 起降两端锚定实际地形标高"""
    total = dist[-1]
    elev0, elev1 = float(terrain[0]), float(terrain[-1])
    alt = np.full_like(dist, float(cruise))
    m = dist <= climb_km
    alt[m] = elev0 + (cruise - elev0) * dist[m] / climb_km
    m = dist >= total - desc_km
    alt[m] = elev1 + (cruise - elev1) * (total - dist[m]) / desc_km
    return alt

def _fill_nan_columns(A):
    """逐列以行索引线性插值填充 NaN (端点外延伸), 供三次样条上采样前使用;
    整列 NaN 保持不动。地下 NaN 在上采样后按细网格地形重新掩蔽 [P1-7]。"""
    A = A.copy()
    idx = np.arange(A.shape[0])
    for j in range(A.shape[1]):
        ok = np.isfinite(A[:, j])
        if ok.all() or not ok.any():
            continue
        A[:, j] = np.interp(idx, idx[ok], A[ok, j])
    return A

def stagger_ticks(wp_dist, codes, min_gap_km):
    """[P1-8 v4.1] 不再抽稀: 全部导航点保留, 与上一标签间距 < min_gap_km 的
    标签按 1/2 行循环加 "\\n" 前缀错行下移, 避免密集段 45° 斜排重叠"""
    labels, row = [], 0
    staggered = []
    for i, code in enumerate(codes):
        if i == 0 or wp_dist[i] - wp_dist[i-1] >= min_gap_km:
            row = 0
        else:
            row = (row + 1) % 3
            if row:
                staggered.append(code)
        labels.append("\n" * row + code)
    if staggered:
        print(f"[P1-8] 密集标签错行显示: {staggered}")
    return list(wp_dist), labels

def draw(dist, levels, mats, terrain, wpts, wp_dist,
         time_note, out_png, route_title=None, actual_profile=None):
    T, RH, WS, WD, GH = (mats[k] for k in ("T", "RH", "WS", "WD", "GH"))
    Td = dewpoint_phase_aware(T, RH)
    DPD = T - Td
    U, V = wind_uv(WS, WD)
    SHR, GH_mid, dZ = vertical_shear(U, V, GH)

    X  = np.tile(dist, (len(levels), 1))
    y_top = 16000

    # 湿区场: 阈值分层 [P1-6]  低层(GH<5km) 3°C, 高层 1.5°C (连续场, 取 0 等值线)
    thr = np.where(GH < 5000, 3.0, 1.5)
    moist = DPD - thr

    # 三次样条上采样 (~200 x ~360): 等值线/填色用细网格, 风羽/地形/航迹保持原始网格。
    # 纵坐标 GH 是逐列变化的曲线网格, 必须与物理量同步插值。
    if _sp_zoom is not None:
        nz, nx = GH.shape
        zf = (max(1, round(200 / nz)), max(1, round(360 / nx)))
        zf_m = (max(1, round(200 / (nz - 1))), zf[1])
        x_fine = np.linspace(dist[0], dist[-1], nx * zf[1])
        GH_f    = _sp_zoom(_fill_nan_columns(GH), zf, order=3)
        T_f     = _sp_zoom(_fill_nan_columns(T), zf, order=3)
        WS_f    = _sp_zoom(_fill_nan_columns(WS), zf, order=3)
        moist_f = _sp_zoom(_fill_nan_columns(moist), zf, order=3)
        GHm_f   = _sp_zoom(_fill_nan_columns(GH_mid), zf_m, order=3)
        SHR_f   = _sp_zoom(_fill_nan_columns(SHR), zf_m, order=3)
        terr_f = np.interp(x_fine, dist, terrain)
        below = GH_f < terr_f[None, :]        # [P1-7] 细网格重掩蔽
        for A in (T_f, WS_f, moist_f):
            A[below] = np.nan
        SHR_f[GHm_f < terr_f[None, :]] = np.nan
        X_f  = np.tile(x_fine, (GH_f.shape[0], 1))
        Xm_f = np.tile(x_fine, (GHm_f.shape[0], 1))
    else:
        print("[warn] 未安装 scipy, 等值线以粗网格直画 "
              "(pip install scipy 可获得平滑效果)")
        X_f, GH_f, T_f, WS_f, moist_f = X, GH, T, WS, moist
        Xm_f = np.tile(dist, (len(levels) - 1, 1))
        GHm_f, SHR_f = GH_mid, SHR

    fig, ax = plt.subplots(figsize=(17, 7.5))

    ax.contourf(X_f, GH_f, moist_f, levels=[-99, 0], colors=["#b9bec4"],
                alpha=0.55, zorder=1)

    cs_t = ax.contour(X_f, GH_f, T_f, levels=np.arange(-80, 41, 5),
                      colors="#e8a07a", linewidths=0.9, zorder=2)
    ax.clabel(cs_t, cs_t.levels[::2], fmt="%d\u00b0C", fontsize=7)

    cs_w = ax.contour(X_f, GH_f, WS_f * KT_PER_MS, levels=np.arange(40, 201, 20),
                      colors="#59c8e8", linewidths=0.9, zorder=3)
    ax.clabel(cs_w, fmt="%dkt", fontsize=7)

    ax.contour(Xm_f, GHm_f, SHR_f, levels=[8],
               colors="#8ada4a", linewidths=1.6, zorder=4)

    kx = max(1, len(dist) // 22)
    sl = slice(0, None, kx)
    ax.barbs(X[:, sl], GH[:, sl], U[:, sl] * KT_PER_MS, V[:, sl] * KT_PER_MS,
             length=5.2, linewidth=0.55, color="#4a4f55",
             barb_increments=dict(half=5, full=10, flag=50), zorder=5)

    ax.fill_between(dist, 0, terrain, color="0.5", zorder=6)

    # 蓝色模拟航线始终绘制; ADS-B 模式下与绿色实际高度形成对比
    ax.plot(dist, plan_profile(dist, terrain, CRUISE_ALT_M,
                               CLIMB_DIST_KM, DESC_DIST_KM),
            color="#2b6fbb", lw=2.4, zorder=7,
            label=L("模拟航线 (示意)", "Simulated (schematic)"))
    if actual_profile is not None:
        ax.plot(actual_profile[0], actual_profile[1],
                color="#3cb371", lw=2.6, zorder=7,
                label=L("实际高度 (ADS-B)", "Actual (ADS-B)"))

    tick_pos, tick_lab = stagger_ticks(list(wp_dist), [w["code"] for w in wpts],
                                       MIN_TICK_GAP_KM)
    ax.set_xticks(tick_pos)
    ax.set_xticklabels(tick_lab, rotation=45, ha="right", fontsize=8.5)
    ax.set_xlim(dist[0], dist[-1])
    ax.set_ylim(0, y_top)
    ax.set_yticks(np.arange(0, y_top + 1, 2000))
    ax.set_yticklabels([str(v // 2000 * 2) for v in range(0, y_top + 1, 2000)])
    ax.set_ylabel(L("高度 (km)", "Height (km)"))
    ax.grid(axis="y", ls="--", lw=0.5, alpha=0.5)

    ax2 = ax.twinx()
    ax2.set_ylim(0, y_top)
    gh_mean = np.nanmean(GH, axis=1)
    m = gh_mean <= y_top
    ax2.set_yticks(gh_mean[m])
    ax2.set_yticklabels([str(lv) for lv, k in zip(levels, m) if k], fontsize=8)
    ax2.set_ylabel("(hPa)")

    # 诊断限制脚注 [P1-5]
    dz_hi = np.nanmax(np.abs(dZ[:, 0])) if dZ.size else float("nan")
    profile_note = L("绿线为 ADS-B 标准气压高度(与位势高度坐标有小量偏差)",
                     "green = ADS-B pressure altitude") \
        if actual_profile is not None else \
        L("计划航迹为示意剖面", "planned profile schematic")
    ax.text(0.005, 0.015,
            L(f"切变诊断受层距限制(最大层距~{dz_hi:.1f} km, 高层灵敏度较低); "
              f"{profile_note}; 湿区=T\u2212Td\u2264阈值(低层3/高层1.5\u00b0C)",
              f"Shear limited by layer spacing (max ~{dz_hi:.1f} km); "
              f"{profile_note}; moist=T\u2212Td\u2264thr(3/1.5\u00b0C)"),
            transform=ax.transAxes, fontsize=7, color="0.35", zorder=9)

    rt = route_title or f"{wpts[0]['code']}→{wpts[-1]['code']}"
    ax.set_title(
        L(f"航路天气剖面图  {rt}  {bjt_stamp()}\n"
          f"{time_note}    等温线(橙) / 等风速线(青,kt) / "
          "切变>8 m·s⁻¹/km(绿) / 湿区(灰) / 风羽(kt)",
          f"Route Wx Cross-Section  {rt}  {bjt_stamp()}\n"
          f"{time_note}   Isotherms / Isotachs(kt) / Shear>8(green) / "
          "Moist(gray) / Barbs(kt)"),
        fontsize=11)
    ax.legend(loc="upper right", fontsize=9)

    plt.tight_layout()
    plt.savefig(out_png, dpi=150)
    print(f"Saved: {out_png}")

# ======================================================================
# 7. 离线自测 [P2]: 合成数据全链路验证, 不消耗 API 配额
# ======================================================================
def selftest(out_png=IDE_SELFTEST_OUTPUT_FILE):
    print("=== SELFTEST: 合成数据离线验证绘图链路 ===")
    codes = ["VHHH", "SIKOU", "BSE", "GODUL", "JH808", "JH807",
             "JH806", "JH804", "ZPJH"]
    # JH80x 故意密集排布, 验证 P1-8 抽稀
    wd = np.array([0, 260, 700, 1150, 1560, 1585, 1600, 1615, 1700], float)
    wpts = [{"code": c, "name": c, "lat": 0, "lon": 0} for c in codes]

    dist = np.linspace(0, 1700, 69)
    levels = [1000, 925, 850, 700, 600, 500, 400, 300, 250, 200, 150, 100]
    p = np.array(levels, float)
    gh0 = 44330.0 * (1 - (p / 1013.25) ** 0.1903)          # ISA
    nz, nx = len(levels), len(dist)
    GH = np.tile(gh0[:, None], (1, nx))

    T = 28.0 - 6.5 * GH / 1000.0 \
        + 2.0 * np.sin(dist / 300.0)[None, :]
    T = np.where(GH > 12000, T + 0.002 * (GH - 12000), T)   # 平流层等温化

    RH = 25 + 65 * np.exp(-((GH - 3500) / 2500.0) ** 2) \
        * np.exp(-((dist - 900) / 450.0) ** 2)[None, :] \
        + 50 * np.exp(-((GH - 9500) / 1800.0) ** 2) \
        * np.exp(-((dist - 400) / 250.0) ** 2)[None, :]
    RH = np.clip(RH, 5, 100)

    jet = 62 * np.exp(-((GH - 11800) / 2200.0) ** 2) \
        * np.exp(-((dist - 850) / 600.0) ** 2)[None, :]
    WS = 6 + jet
    WD = np.full((nz, nx), 255.0) + 15 * np.sin(dist / 400.0)[None, :]

    terrain = (1200 * np.exp(-((dist - 1100) / 350.0) ** 2)
               + 900 * np.exp(-((dist - 1450) / 180.0) ** 2)
               + 60)
    terrain[0] = 8         # VHHH 近海平面
    terrain[-1] = 553      # ZPJH 场压标高

    mats = {"T": T, "RH": RH, "WS": WS, "WD": WD, "GH": GH}
    mats = mask_subterrain(mats, terrain)

    draw(dist, levels, mats, terrain, wpts, wd,
         "SELFTEST synthetic", out_png)

    # 断言: 计划航迹端点贴合地形 [P0-3]
    prof = plan_profile(dist, terrain, CRUISE_ALT_M, CLIMB_DIST_KM, DESC_DIST_KM)
    assert abs(prof[0] - terrain[0]) < 1 and abs(prof[-1] - terrain[-1]) < 1, \
        "P0-3 端点未锚定地形"
    # 断言: 地下值已掩蔽 [P1-7]
    assert np.all(np.isnan(mats["T"][mats["GH"] < terrain[None, :]])), \
        "P1-7 地下值未掩蔽"
    # 断言: 分相露点 <= 温度
    td = dewpoint_phase_aware(mats["T"], mats["RH"])
    assert np.nanmax(td - mats["T"]) < 0.01, "露点超过气温, 物理错误"
    print("=== SELFTEST 全部断言通过 ===")

# ======================================================================
# main
# ======================================================================
def parse_args(argv=None):
    ap = argparse.ArgumentParser(description="航路垂直剖面图 v2")
    ap.add_argument("input", nargs="?", type=Path,
                    default=IDE_INPUT_FILE,
                    help=("输入文件: ADS-B 轨迹 CSV (Timestamp/Position 表头) "
                          "或导航点文件 (.csv 标准逗号分隔 / .md Markdown 表)；"
                          f"默认: {IDE_INPUT_FILE}"))
    ap.add_argument("--waypoints", type=Path, default=IDE_WAYPOINTS_FILE,
                    help=("ADS-B 模式下用于横轴标注的导航点文件 "
                          f"(仅标注距轨迹 {WP_MATCH_KM} km 内的点)"))
    ap.add_argument("--selftest", action="store_true",
                    help="离线合成数据自测 (不请求 API)")
    ap.add_argument("--no-cache", action="store_true", help="禁用响应缓存")
    ap.add_argument("-o", "--output", type=Path,
                    help=("输出 PNG 路径；正式运行默认输出到项目根目录，"
                          "自测默认输出 route_cross_section_selftest.png"))
    return ap.parse_args(argv)


def run_adsb(args):
    """[v3] ADS-B 实际航迹模式: 真实轨迹采样 + 真实高度剖面 + 真实过点时刻"""
    track = parse_adsb_track(args.input)
    callsign = track[0]["callsign"] or "ADS-B"
    dist, lats, lons, s_epochs, full = build_track_samples(track, SAMPLE_STEP_KM)
    print(f"航迹总长 {dist[-1]:.0f} km, 气象采样 {len(dist)} 点")

    d0 = _dt.datetime.fromtimestamp(track[0]["t"], _dt.timezone.utc).date()
    d1 = _dt.datetime.fromtimestamp(track[-1]["t"], _dt.timezone.utc).date()
    age = (_dt.datetime.now(_dt.timezone.utc).date() - d1).days
    if age >= HIST_MIN_AGE_D:
        print(f"[v3] 航班日期 {d0} 距今 {age} 天, 使用历史预报存档 API")
        data, levels = fetch_profiles(
            lats, lons, LEVELS,
            {"start_date": d0.isoformat(), "end_date": d1.isoformat(),
             "models": "gfs_seamless"},
            HIST_API_URL, "gfs_hist")
    else:
        data, levels = fetch_profiles(
            lats, lons, LEVELS,
            {"past_days": min(age + 2, 92), "forecast_days": 2})
    if len(data) != len(dist):
        raise RuntimeError(
            f"API 返回点数 {len(data)} != 请求 {len(dist)}. "
            f"最常见原因: 采样点坐标经四舍五入后出现重复, 被 API 端去重; "
            f"可尝试增大 SAMPLE_STEP_KM 或提高坐标精度")

    assert_units(data, levels)                                   # [P0-2]

    idx, used_times = actual_time_indices(data[0]["hourly"]["time"], s_epochs)
    print(f"[v3] 按实际过点时刻取数, 覆盖时次: {used_times}")

    levels, mats = build_matrices(data, levels, idx)
    print(f"有效气压层: {levels} hPa")

    terrain = fetch_terrain(lats, lons)
    mats = mask_subterrain(mats, terrain)                        # [P1-7]

    # 横轴标注: 首末报文时刻 + 落在轨迹 WP_MATCH_KM 内的导航点。
    # 距地 300 m 内才称起飞/着陆, 否则如实标为首报/末报 (低空常有覆盖缺口)
    t_off, t_on = track[0]["utc"][11:16], track[-1]["utc"][11:16]
    lab0 = (L(f"起飞{t_off}Z", f"T/O {t_off}Z")
            if track[0]["alt_m"] - terrain[0] < 300
            else L(f"首报{t_off}Z", f"1st {t_off}Z"))
    lab1 = (L(f"着陆{t_on}Z", f"LDG {t_on}Z")
            if track[-1]["alt_m"] - terrain[-1] < 300
            else L(f"末报{t_on}Z", f"last {t_on}Z"))
    ticks = [(0.0, lab0)]
    route_str = ""
    if args.waypoints and args.waypoints.is_file():
        wfile = parse_waypoint_table(args.waypoints)
        route_str = f"{wfile[0]['code']}→{wfile[-1]['code']}  "
        ticks += match_waypoints_to_track(
            wfile, full["cum"], full["lat"], full["lon"], WP_MATCH_KM)
    else:
        print(f"[v3] 未提供可用导航点文件, 横轴仅标注首末报: {args.waypoints}")
    ticks.append((float(dist[-1]), lab1))
    tick_wpts = [{"code": c, "name": c, "lat": 0, "lon": 0} for _, c in ticks]
    tick_dist = np.array([d for d, _ in ticks])

    retrieved = _dt.datetime.now(_dt.timezone.utc).strftime("%m-%d %H:%MZ")
    time_note = f"{d0} ATO {t_off}-{t_on}Z (ADS-B) retrieved {retrieved}"

    draw(dist, levels, mats, terrain, tick_wpts, tick_dist,
         time_note, args.output or IDE_OUTPUT_FILE,
         route_title=f"{route_str}{callsign}  {L('飞行后', 'post-flight')}",
         actual_profile=(full["cum"], full["alt"]))


def main(argv=None):
    args = parse_args(argv)

    if args.selftest:
        selftest(args.output or IDE_SELFTEST_OUTPUT_FILE)
        return
    if args.no_cache:
        global CACHE_TTL_S
        CACHE_TTL_S = -1

    if not args.input.is_file():
        raise FileNotFoundError(
            f"输入文件不存在: {args.input}\n"
            "请修改脚本顶部的 IDE_INPUT_FILE，或通过命令行传入文件路径。")

    if is_adsb_csv(args.input):
        run_adsb(args)
        return

    wpts = parse_waypoint_table(args.input)
    print(f"导航点 {len(wpts)} 个: {wpts[0]['code']} -> {wpts[-1]['code']}")

    dist, lats, lons, wp_dist = build_route_samples(wpts, SAMPLE_STEP_KM)
    print(f"航路总长 {dist[-1]:.0f} km, 采样 {len(dist)} 点")

    data, levels = fetch_profiles(lats, lons, LEVELS)
    if len(data) != len(dist):
        raise RuntimeError(
            f"API 返回点数 {len(data)} != 请求 {len(dist)}. "
            f"最常见原因: 采样点坐标经四舍五入后出现重复, 被 API 端去重; "
            f"可尝试增大 SAMPLE_STEP_KM 或提高坐标精度")

    assert_units(data, levels)                                   # [P0-2]

    idx, used_times = eto_time_indices(
        data[0]["hourly"]["time"], dist, DEP_HOUR_UTC, GROUND_SPEED_KT)  # [P1-4]
    print(f"[P1-4] ETO 时间滞后取数, 覆盖时次: {used_times}")

    levels, mats = build_matrices(data, levels, idx)
    print(f"有效气压层: {levels} hPa")

    terrain = fetch_terrain(lats, lons)
    mats = mask_subterrain(mats, terrain)                        # [P1-7]

    retrieved = _dt.datetime.now(_dt.timezone.utc).strftime("%m-%d %H:%MZ")
    time_note = (f"ETO {used_times[0][11:]}\u2013{used_times[-1][11:]}Z "
                 f"(dep {DEP_HOUR_UTC:.0f}Z, GS {GROUND_SPEED_KT:.0f}kt) "
                 f"retrieved {retrieved}")

    draw(dist, levels, mats, terrain, wpts, wp_dist,
         time_note, args.output or IDE_OUTPUT_FILE,
         route_title=f"{wpts[0]['code']}→{wpts[-1]['code']}  "
                     f"{L('起飞前', 'pre-flight')}")

if __name__ == "__main__":
    main()
