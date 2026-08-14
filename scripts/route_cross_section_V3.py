#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
航路垂直剖面图 V3 -- 飞行中「已飞实际 + 剩余多方案」决策版
==============================================================
与 V2 inflight 的差别 (V2 只给 1 条建议、无下降段信息):

  1. 完整航路画布: 已飞段按实际 ADS-B 轨迹画绿线 (投影到计划轴),
     当前机位竖线锚定 —— 事实与建议同图, 机组可对照进度。
  2. 剩余航段按起飞前计划的形式给多方案 (主推荐 + 备选 + 依据文本块):
     飞行中的决策变量就是 保持 / 爬 / 降 三种, 单方案呈现丢掉了对比信息。
     建议剖面一律从当前机位/当前高度起, 含巡航段与下降段。
  3. 下降段是显式决策对象: 横轴刻度标出 TOD (含 ETO), notes 单列下降段
     将穿越的威胁带 —— 下降必然穿越 0 ~ -20°C 层, 是积冰暴露高发段。
  4. 关键点给 ETO/ETA: 机组对"几点到哪"比"多少公里"敏感。

取数 / 诊断 / 绘图 / 优化器全部 import v1 / V2 / route_advisor 复用,
取数参数与 V2 inflight 完全同构 (含缓存 tag), 同一航班反复出图不重复耗配额。

用法:
  python route_cross_section_V3.py                          # IDE 默认配置
  python route_cross_section_V3.py <ADS-B.csv> --waypoints <waypoints.csv>
  python route_cross_section_V3.py --selftest               # 离线自测, 不请求 API
依赖: 同 V2 (requests numpy matplotlib, scipy 可选)
"""

import sys
import json
import argparse
import datetime as _dt
from pathlib import Path

import numpy as np
import matplotlib.pyplot as plt

sys.path.insert(0, str(Path(__file__).resolve().parent))
import route_cross_section as v1        # noqa: E402
import route_cross_section_V2 as v2     # noqa: E402
import route_advisor as adv             # noqa: E402

L = v1.L
PROJECT_DIR = v1.PROJECT_DIR

IDE_INPUT_FILE = PROJECT_DIR / "data" / "input" / "EU2983_4103a9da (1).csv"
IDE_WAYPOINTS_FILE = PROJECT_DIR / "data" / "input" / "waypoints_ZUUU_ZWWW.csv"
OUTPUT_DIR = PROJECT_DIR / "data" / "output"
WEB_DIR = PROJECT_DIR / "web"
WEB_TEMPLATE = WEB_DIR / "route_cross_section.html"
MIN_RING_AREA = 1500.0         # km·m; 约 2 个 5km×250m 粗格, 丢掉单格噪声
HPA_TICKS = (1000, 900, 850, 800, 700, 600, 500, 400, 300, 250, 200, 150)


# ======================================================================
# 1. TOD 与下降段注记 (纯函数, 离线可测)
# ======================================================================
def tod_index(opt, tol=1.0):
    """建议剖面的 TOD: 最后巡航层的最后一个在层点。剖面未到层或
    到层即终点 (无下降段) 时返回 None。"""
    alt = np.asarray(opt["alt"], float)
    levels = opt.get("levels") or []
    if not levels:
        return None
    at = np.where(alt >= float(levels[-1]) - tol)[0]
    if len(at) == 0 or int(at[-1]) >= len(alt) - 1:
        return None
    return int(at[-1])


def descent_note(hz_sub, opt, j_tod, eto_tod):
    """下降段穿越的威胁带 (TOD 之后)。无显著威胁也要说 —— 静默不等于安全。
    hz_sub 的列数必须与 opt['dist'] 等长 (调用方负责按 j0 切片)。"""
    d = np.asarray(opt["dist"], float)
    turb, ice = adv.sample_hazards(hz_sub, np.asarray(opt["alt"], float))
    seg_d = d[j_tod:]
    rs_t = adv._ranges(seg_d, turb[j_tod:] >= 0.5, min_km=5.0)
    rs_i = adv._ranges(seg_d, ice[j_tod:] >= 1.5, min_km=5.0)
    parts = []
    if rs_t:
        parts.append(L("颠簸 " + ", ".join(f"{a:.0f}-{b:.0f} km" for a, b in rs_t[:2]),
                       "turb " + ", ".join(f"{a:.0f}-{b:.0f}" for a, b in rs_t[:2])))
    if rs_i:
        parts.append(L("中度以上积冰 " + ", ".join(f"{a:.0f}-{b:.0f} km"
                                                  for a, b in rs_i[:2]),
                       "icing " + ", ".join(f"{a:.0f}-{b:.0f}" for a, b in rs_i[:2])))
    body = "; ".join(parts) if parts else L("无显著威胁", "no significant hazard")
    return L(f"下降段 (TOD {d[j_tod]:.0f} km, ETO {eto_tod:%H:%M}Z): 穿越 {body}",
             f"descent (TOD {d[j_tod]:.0f} km, ETO {eto_tod:%H:%M}Z): {body}")


# ======================================================================
# 2. main
# ======================================================================
def parse_args(argv=None):
    ap = argparse.ArgumentParser(
        description="航路威胁剖面 V3 (飞行中·已飞实际+剩余多方案)")
    ap.add_argument("input", nargs="?", type=Path, default=IDE_INPUT_FILE,
                    help=f"ADS-B 轨迹 CSV; 默认 {IDE_INPUT_FILE.name}")
    ap.add_argument("--waypoints", type=Path, default=IDE_WAYPOINTS_FILE,
                    help="计划航路导航点文件 (剩余航段几何取自它)")
    ap.add_argument("--now", help="演示用: 把 ADS-B 截断到该 ISO 时刻")
    ap.add_argument("--gs", type=float, default=450.0,
                    help="备用地速 kt (实测不可用时)")
    ap.add_argument("--aircraft", default="b738", choices=sorted(adv.AIRCRAFT))
    ap.add_argument("--options", type=int, default=0,
                    help="建议条数; 0 = 默认 3 (计划式多方案对比)")
    ap.add_argument("--selftest", action="store_true", help="离线自测, 不请求 API")
    ap.add_argument("--no-cache", action="store_true", help="禁用响应缓存")
    ap.add_argument("-o", "--output", type=Path, help="输出 PNG 路径")
    ap.add_argument("--dump-json", type=Path,
                    help="导出交互式网页数据 JSON (schema 2: 等值多边形)")
    ap.add_argument("--embed", type=Path,
                    help="写出自包含 HTML, 路径必须位于项目 web/ 下")
    return ap.parse_args(argv)


def run(args):
    track = v1.parse_adsb_track(args.input)
    if args.now:
        cut = v2._parse_iso(args.now)
        track = [p for p in track if p["t"] <= cut.timestamp()]
        if len(track) < 10:
            raise RuntimeError(f"--now {args.now} 之前的空中报文不足 10 个")
    now_dt = _dt.datetime.fromtimestamp(track[-1]["t"], _dt.timezone.utc)
    lag_min = (v2._now() - now_dt).total_seconds() / 60.0
    if lag_min > 2:
        print(f"[V3] ADS-B 数据延迟 {lag_min:.0f} min (末报文 {now_dt:%H:%M}Z), "
              f"机位与建议按该时刻给出")

    wpts = v1.parse_waypoint_table(args.waypoints)
    dist, lats, lons, wp_dist = v1.build_route_samples(wpts, v2.SAMPLE_STEP_KM)

    # ---- 机位定位与已飞段 (与 V2 inflight 同一套逻辑, 含 SID 未汇合分支) ----
    dmin, ep, al = v2.project_track(track, lats, lons)
    d_last = v1.haversine_km(track[-1]["lat"], track[-1]["lon"],
                             np.asarray(lats, float), np.asarray(lons, float))
    j_nn = int(np.argmin(d_last))
    residual = float(d_last[j_nn])
    if residual > v2.PROJ_MATCH_KM:
        raise RuntimeError(f"当前位置距该航路最近点 {residual:.0f} km, 超过 "
                           f"{v2.PROJ_MATCH_KM:.0f} km —— 请检查航路文件")
    alt_now = float(track[-1]["alt_m"])
    t_cum = v2._along_track_km(track)
    t_alt = np.array([p["alt_m"] for p in track], float)
    not_joined = v2._sid_not_joined(residual, float(dist[j_nn]))
    if not_joined:
        x_now = float(min(t_cum[-1], v2.JOIN_NEAR_X_KM)) if len(t_cum) else 0.0
        actual_profile = ((np.minimum(t_cum, v2.JOIN_NEAR_X_KM), t_alt)
                          if len(t_cum) >= 2 else None)
        now_lab = L(f"SID未汇合 {alt_now:.0f}m", f"SID unjoined {alt_now:.0f}m")
        print(f"[V3] SID 未汇合 (距轴 {residual:.0f} km), 机位取沿迹里程 "
              f"{x_now:.0f} km 作代理")
    else:
        x_now = float(dist[j_nn])
        j_cut = int(np.searchsorted(dist, x_now))
        if j_cut >= 1:
            actual_profile = (dist[:j_cut + 1], al[:j_cut + 1])
        elif len(t_cum) >= 2:
            actual_profile = (t_cum, t_alt)      # 刚离地: 沿迹绿线兜底
        else:
            actual_profile = None
        now_lab = L(f"当前 {alt_now:.0f}m {now_dt:%H:%M}Z", f"now {alt_now:.0f}m")

    # ---- 实测地速与时间轴 ----
    k = min(6, len(track))
    seg = float(v1.haversine_km(track[-k]["lat"], track[-k]["lon"],
                                track[-1]["lat"], track[-1]["lon"]))
    dt_h = max(1e-6, (track[-1]["t"] - track[-k]["t"]) / 3600.0)
    gs_kmh = seg / dt_h if seg > 1.0 else args.gs * 1.852
    eta = now_dt + _dt.timedelta(hours=(float(dist[-1]) - x_now) / gs_kmh)
    print(f"[V3] 机位 {x_now:.0f} km / {alt_now:.0f} m @ {now_dt:%H:%M}Z, "
          f"GS {gs_kmh / 1.852:.0f} kt, 剩余 {dist[-1] - x_now:.0f} km, "
          f"ETA {eta:%H:%M}Z")

    # ---- 取数 (参数与 V2 inflight 完全同构, tag 也同 -> 共享缓存) ----
    if not_joined:
        epochs = np.maximum(
            now_dt.timestamp() + (dist - x_now) / gs_kmh * 3600.0,
            now_dt.timestamp())
    else:
        flown = (dmin <= v2.PROJ_MATCH_KM) & (ep <= now_dt.timestamp() + 60)
        flown[int(np.searchsorted(dist, x_now)) + 1:] = False
        epochs = np.where(flown, ep,
                          now_dt.timestamp() + (dist - x_now) / gs_kmh * 3600.0)
    t0 = _dt.datetime.fromtimestamp(float(np.min(epochs)), _dt.timezone.utc)
    t1 = _dt.datetime.fromtimestamp(float(np.max(epochs)), _dt.timezone.utc)
    tp = {"past_days": int(min(92, max(1, (v2._now().date() - t0.date()).days + 1))),
          "forecast_days": v2._forecast_days(t1),
          "models": "ncep_gfs_seamless"}
    idx, used, levels, mats, cols, terrain, hz = v2._prepare(
        lats, lons, epochs, tp, v2.GFS_URL, "v2infl", "已飞实际+剩余推算")

    # ---- 剩余段多方案建议 (从当前机位/高度起, 含巡航与下降) ----
    n = args.options if args.options > 0 else 3
    opts, notes = adv.recommend(
        dist, terrain, hz, v2._bearing(lats[0], lons[0], lats[-1], lons[-1]),
        float(terrain[0]), float(terrain[-1]), aircraft=args.aircraft,
        n_options=n, start=(x_now, alt_now))
    warn = adv.convective_warning(dist, hz["conv_flag"], hz["thermo_flag"])
    if warn:
        notes.insert(0, warn)

    # TOD 提取与下降段注记必须在 _pin_profile_start 之前:
    # pin 会在剖面前端插一个点, 使其与按 j0 切片的威胁场列数错位
    j0 = min(int(np.searchsorted(dist, x_now)), len(dist) - 2)
    hz_sub = {k: hz[k][:, j0:] for k in ("turb_sev", "gh_mid", "ice_sev", "gh")}
    j_tod = tod_index(opts[0])
    tod_tick = None
    if j_tod is not None:
        d_tod = float(np.asarray(opts[0]["dist"], float)[j_tod])
        eto_tod = now_dt + _dt.timedelta(hours=(d_tod - x_now) / gs_kmh)
        notes.append(descent_note(hz_sub, opts[0], j_tod, eto_tod))
        # 单行标签: 两行标签经 draw_v2 的加倍行距处理后会与相邻导航点的
        # 错行标签叠字, 单行交给 stagger_ticks 自动错开
        tod_tick = (d_tod, f"TOD {eto_tod:%H:%M}Z")
    opts = v2._pin_profile_start(opts, x_now, alt_now)
    if not_joined:
        notes.insert(0, L(
            f"离场 SID 尚未汇入计划航路 (距轴 {residual:.0f} km); "
            f"绿线=沿迹实际, 蓝线=自当前位置起的剩余建议",
            f"SID not joined (off-axis {residual:.0f} km)"))
    print(f"[建议] 主推荐 {opts[0]['label']}: {opts[0].get('reason', '')}")
    for o in opts[1:]:
        print(f"       备选 {o['label']} (综合暴露 +{o['delta']:.0f})")
    for nt in notes:
        print(f"       注: {nt}")

    # ---- 横轴刻度: 全部导航点 + TOD; 终点标注 ETA ----
    ticks = [(float(wd), w["code"]) for w, wd in zip(wpts, wp_dist)]
    td, tc = ticks[-1]
    ticks[-1] = (td, f"{tc}\n{eta:%H:%M}Z")
    if tod_tick:
        ticks.append(tod_tick)
    ticks.sort(key=lambda t: t[0])
    tick_wpts = [{"code": c, "name": c, "lat": 0, "lon": 0} for _, c in ticks]
    tick_dist = np.array([td for td, _ in ticks])

    cs = track[0].get("callsign") or "ADS-B"
    time_note = (f"POS {now_dt:%m-%d %H:%M}Z"
                 + (f" (+{lag_min:.0f}min lag)" if lag_min > 2 else "")
                 + f"  GS {gs_kmh / 1.852:.0f}kt  ETA {eta:%H:%M}Z"
                 + f"  retrieved {v2._now():%m-%d %H:%M}Z")
    out = args.output or (
        OUTPUT_DIR / f"route_cross_inflight_v3_{wpts[0]['code']}_"
                     f"{wpts[-1]['code']}.png")
    out.parent.mkdir(parents=True, exist_ok=True)
    if args.dump_json or args.embed:
        _export_web(args, dist, terrain, hz, levels, opts, notes,
                    actual_profile, (x_now, alt_now, now_lab),
                    tick_wpts, tick_dist, cs, wpts, time_note)
    v2.draw_v2(dist, levels, mats, cols, terrain, tick_wpts, tick_dist,
               time_note, out,
               route_title=f"{wpts[0]['code']}→{wpts[-1]['code']}  {cs}  "
                           f"{L('飞行中', 'IN-FLIGHT')}",
               actual_profile=actual_profile, hz=hz,
               options=opts, notes=notes,
               now_marker=(x_now, alt_now, now_lab))


# ======================================================================
# 2.5 交互页导出 (schema 2: 与 draw_v2 同源的等值多边形)
# ======================================================================
def _ring_area(ring):
    """多边形面积, 单位与顶点一致 (km * m)。"""
    if len(ring) < 3:
        return 0.0
    a = 0.0
    n = len(ring)
    for i in range(n):
        x1, y1 = ring[i]
        x2, y2 = ring[(i + 1) % n]
        a += x1 * y2 - x2 * y1
    return abs(a) * 0.5


def _contour_polygons(X, Z, F, edges, min_area=MIN_RING_AREA):
    """contourf 分档 -> [{sev, rings}]; y 保持米, 不换单位。抽完关图。"""
    F = np.asarray(F, float)
    if not np.any(np.isfinite(F)):
        return []
    fig, ax = plt.subplots()
    try:
        cs = ax.contourf(np.asarray(X, float), np.asarray(Z, float), F,
                         levels=list(edges))
        out = []
        for i, path in enumerate(cs.get_paths()):
            rings = []
            for poly in path.to_polygons():
                ring = [[float(x), float(y)] for x, y in poly]
                if _ring_area(ring) >= min_area:
                    rings.append(ring)
            if rings:
                out.append({"sev": i + 1, "rings": rings})
        return out
    finally:
        plt.close(fig)


def _contour_lines(X, Z, F, level):
    """单条等温线, 顶点 [x_km, z_m]。"""
    F = np.asarray(F, float)
    if not np.any(np.isfinite(F)):
        return []
    fig, ax = plt.subplots()
    try:
        cs = ax.contour(np.asarray(X, float), np.asarray(Z, float), F,
                        levels=[level])
        lines = []
        if not cs.allsegs:
            return lines
        for seg in cs.allsegs[0]:
            if len(seg) >= 2:
                lines.append([[float(x), float(z)] for x, z in seg])
        return lines
    finally:
        plt.close(fig)


def _clean_vec(a):
    a = np.asarray(a, float)
    return [None if v != v else v for v in a.tolist()]


def _hpa_axis(levels, GH):
    gh_mean = np.nanmean(np.asarray(GH, float), axis=1)
    out = []
    for i, g in enumerate(gh_mean):
        if np.isfinite(g) and g <= v2.Y_TOP_M and int(levels[i]) in HPA_TICKS:
            out.append({"z_m": float(g), "hpa": int(levels[i])})
    return out


def resolve_under_project(path):
    p = Path(path)
    if not p.is_absolute():
        p = PROJECT_DIR / p
    return p.resolve()


def embed_path_error(path):
    """路径必须落在 web/ 下。越界返回错误文案, 合法返回 None。"""
    web = WEB_DIR.resolve()
    resolved = resolve_under_project(path)
    try:
        resolved.relative_to(web)
    except ValueError:
        return f"--embed 必须位于 {web} 下, 收到 {resolved}"
    return None


def _staggered_ticks(tick_wpts, tick_dist):
    pos, lab = v1.stagger_ticks(
        [float(d) for d in tick_dist],
        [w["code"] for w in tick_wpts],
        v1.MIN_TICK_GAP_KM)
    return [{"dist": float(d), "code": c} for d, c in zip(pos, lab)]


def build_web_payload(dist, terrain, hz, levels, opts, notes,
                      actual_profile, now_marker, tick_wpts, tick_dist,
                      cs, wpts, time_note):
    Xf, GHf, Fup = v2._upsample(
        {"score": hz["score"], "T": hz["T"]}, hz["GH"], dist, terrain)
    Xm, GHm, Mup = v2._upsample(
        {"TP": hz["TP"], "VWS": hz["VWS"]}, hz["GH_mid"], dist, terrain)
    hazards = {
        "icing": _contour_polygons(Xf, GHf, Fup["score"],
                                   list(v2.ICING_BINS) + [99]),
        "turb": _contour_polygons(Xm, GHm, Mup["TP"],
                                  [v2.TP_MARGINAL, v2.TP_UNSTABLE, 9]),
        "vws": _contour_polygons(Xm, GHm, Mup["VWS"],
                                 list(v2.VWS_BINS) + [99]),
    }
    iso = {
        "0": _contour_lines(Xf, GHf, Fup["T"], 0.0),
        "-20": _contour_lines(Xf, GHf, Fup["T"], -20.0),
    }
    title = L(f"航路天气剖面图  {wpts[0]['code']}→{wpts[-1]['code']}  {cs}  "
              f"飞行中  {v1.bjt_stamp()}",
              f"Route Wx Cross-Section  {wpts[0]['code']}→{wpts[-1]['code']}  "
              f"{cs}  IN-FLIGHT  {v1.bjt_stamp()}")
    return {
        "schema": 2,
        "route": {
            "from": wpts[0]["code"], "to": wpts[-1]["code"],
            "callsign": cs, "title": title, "time_note": time_note,
        },
        "hazards": hazards,
        "iso": iso,
        "axis": {"hpa": _hpa_axis(levels, hz["GH"])},
        "option_lines": v2._option_lines(opts, notes),
        "footer": v2._footer_text(opts),
        "terrain": _clean_vec(terrain),
        "options": [
            dict({k: o.get(k) for k in
                  ("label", "primary", "reason", "delta", "score",
                   "turb_severe", "turb_moderate", "icing_mod_plus", "levels")},
                 dist=_clean_vec(o["dist"]), alt=_clean_vec(o["alt"]))
            for o in opts
        ],
        "actual": ({"x": _clean_vec(actual_profile[0]),
                    "alt": _clean_vec(actual_profile[1])}
                   if actual_profile is not None else None),
        "now": ({"x": float(now_marker[0]), "alt": float(now_marker[1]),
                 "label": now_marker[2]} if now_marker is not None else None),
        "ticks": _staggered_ticks(tick_wpts, tick_dist),
        "flags": {
            "x": _clean_vec(dist),
            "conv": np.asarray(hz["conv_flag"], int).tolist(),
            "thermo": np.asarray(hz["thermo_flag"], int).tolist(),
            "gust": np.asarray(hz["gust_flag"], int).tolist(),
        },
    }


def write_embed(path, payload):
    err = embed_path_error(path)
    if err:
        raise ValueError(err)
    dest = resolve_under_project(path)
    tmpl = WEB_TEMPLATE.read_text(encoding="utf-8")
    needle = '<script id="data" type="application/json">__INLINE_JSON__</script>'
    if needle not in tmpl:
        raise RuntimeError(f"模板缺少 data 占位: {WEB_TEMPLATE}")
    blob = json.dumps(payload, ensure_ascii=False, allow_nan=False)
    dest.write_text(tmpl.replace(needle,
        '<script id="data" type="application/json">' + blob + '</script>', 1),
                    encoding="utf-8")
    print(f"[embed] 已写出 {dest}")


def _export_web(args, dist, terrain, hz, levels, opts, notes,
                actual_profile, now_marker, tick_wpts, tick_dist,
                cs, wpts, time_note):
    payload = build_web_payload(
        dist, terrain, hz, levels, opts, notes, actual_profile, now_marker,
        tick_wpts, tick_dist, cs, wpts, time_note)
    if args.dump_json:
        out = resolve_under_project(args.dump_json)
        out.parent.mkdir(parents=True, exist_ok=True)
        with open(out, "w", encoding="utf-8") as f:
            json.dump(payload, f, ensure_ascii=False, allow_nan=False)
        print(f"[dump] 已导出 {out}")
    if args.embed:
        write_embed(args.embed, payload)


# ======================================================================
# 3. 离线自测
# ======================================================================
def selftest():
    print("=== SELFTEST V3: TOD 提取与下降段注记 ===")
    dist = np.arange(0.0, 1001.0, 25.0)

    # 1. TOD: 爬升->巡航->下降 剖面, TOD 应落在最后一个在层点
    dd = dist - dist[0]
    env = adv.altitude_envelope(dist, 9200.0, 600.0, 12500.0, 45.0, 50.0)
    prof = adv.constant_level_profile(10400.0, env, dd, 9200.0, 50.0)
    opt = {"dist": dist, "alt": prof, "levels": [10400.0]}
    j = tod_index(opt)
    assert j is not None and prof[j] >= 10399.0 and prof[j + 1] < 10399.0, \
        f"TOD 提取错误: j={j}"

    # 2. 无下降段 (剖面终点仍在层上) 时返回 None
    flat = {"dist": dist, "alt": np.full(len(dist), 10400.0),
            "levels": [10400.0]}
    assert tod_index(flat) is None, "无下降段时 TOD 应为 None"

    # 3. 下降段注记: 威胁带落在下降段内时必须点名, 全净场则报无显著威胁
    # (带厚取 2000 m: 25 km 采样 x 50 m/km 下降 = 每步 1250 m, 薄带会被跨过)
    field = adv._synth_field(dist, ice_band=(4000, 6000), turb_band=(1, 2))
    eto = _dt.datetime(2026, 8, 5, 2, 41, tzinfo=_dt.timezone.utc)
    note = descent_note(field, opt, j, eto)
    assert "积冰" in note and "TOD" in note, f"下降段积冰未点名: {note}"
    clean = adv._synth_field(dist, ice_band=(1, 2), turb_band=(3, 4))
    note2 = descent_note(clean, opt, j, eto)
    assert "无显著威胁" in note2, f"全净场应报无显著威胁: {note2}"

    print(f"  TOD @ {dist[j]:.0f} km (剖面 {prof[j]:.0f} m); 注记: {note}")

    print("=== SELFTEST V3: 导出纯函数 ===")
    foot = v2._footer_text([{"primary": True}])
    assert "单一模式" in foot and "CAPE>" in foot, foot
    assert embed_path_error(WEB_DIR / "ok.html") is None
    assert embed_path_error(PROJECT_DIR / "data" / "no.html") is not None

    # 矩形高值带: 100-200 km × 4000-8000 m, 顶点 y 必须是米量级
    gx = np.linspace(0.0, 300.0, 61)
    gz = np.linspace(0.0, 12000.0, 49)
    X, Z = np.meshgrid(gx, gz)
    band = ((X >= 100.0) & (X <= 200.0) & (Z >= 4000.0) & (Z <= 8000.0))
    F = np.where(band, 2.0, 0.0)
    polys = _contour_polygons(X, Z, F, [0.5, 3.0], min_area=MIN_RING_AREA)
    assert polys and polys[0]["sev"] == 1, polys
    ys = [p[1] for r in polys[0]["rings"] for p in r]
    assert min(ys) > 1000.0 and max(ys) < 16000.0, (min(ys), max(ys))

    # 碎环过滤: 单格噪声丢掉; 80 km × 400 m 细带保留
    tiny = [[0.0, 0.0], [0.1, 0.0], [0.0, 0.1]]
    assert _ring_area(tiny) < MIN_RING_AREA
    F2 = np.zeros_like(F)
    F2[0, 0] = 2.0
    assert _contour_polygons(X, Z, F2, [0.5, 3.0], min_area=MIN_RING_AREA) == []
    thin = ((X >= 80.0) & (X <= 160.0) & (Z >= 5000.0) & (Z <= 5400.0))
    F3 = np.where(thin, 2.0, 0.0)
    thin_p = _contour_polygons(X, Z, F3, [0.5, 3.0], min_area=MIN_RING_AREA)
    assert thin_p and thin_p[0]["rings"], "细带被碎环阈值误删"

    # 等温线不进入地下: 0°C 在 3000 m, 地形 4000 m
    T = 15.0 - Z / 200.0
    T = np.where(Z < 4000.0, np.nan, T)
    iso0 = _contour_lines(X, Z, T, 0.0)
    for line in iso0:
        assert all(pt[1] >= 3990.0 for pt in line), line[:3]
    iso20 = _contour_lines(X, Z, T, -20.0)
    assert iso20, "地形以上应有 -20°C"
    print(f"  多边形 y {min(ys):.0f}-{max(ys):.0f} m; iso0 地下={len(iso0)}")
    print("=== SELFTEST V3 全部断言通过 ===")


def main(argv=None):
    args = parse_args(argv)
    if args.selftest:
        selftest()
        return
    if args.no_cache:
        v1.CACHE_TTL_S = -1
    if not args.input.is_file():
        raise FileNotFoundError(f"输入文件不存在: {args.input}")
    run(args)


if __name__ == "__main__":
    main()
