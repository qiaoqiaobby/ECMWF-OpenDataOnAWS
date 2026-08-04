#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
route_advisor —— 航路高度层建议优化器
======================================
在 route_cross_section_V2 诊断出的威胁场上求累计威胁暴露最小的高度剖面,
输出可执行的中国米制巡航高度层建议。

与 V2 的分工: V2 负责取数 / 诊断 / 绘图, 本模块只负责"给定威胁场求路径",
两者关注点正交, 可各自独立自测。纯 numpy, 无新依赖。

设计要点 (依据 docs/plan/..._20260804_1912.md v2.0):
  [I1] 代价不计风切变 —— Ri 的分母就是垂直切变, 再计一次是同一物理量的双重
       计数。切变只作为图层与文本提示存在。
  [I2] 代价不计对流 —— 对流是全高度柱状威胁, 换高度层规避不了 (越过云顶
       B738 通常做不到)。放进代价会让优化器假装能处置它, 改为单独文本告警。
  [--] 颠簸取 V2 出图用的同一套 TP 包络等级, 而非原始 Ri。理由是图上的红色
       区域必须与建议一致: 若建议线穿过图上红块, 产品就自相矛盾了。
  [--] 合成分只用于内部排序; 对外汇报分项暴露里程, 因为里程能直接对应处置
       动作, 抽象分值不能。

用法: 由 route_cross_section_V2 import 调用; 直接运行本文件执行离线自测。
"""

import numpy as np

# ======================================================================
# 0. 常量
# ======================================================================
# 中国米制巡航高度层 (RVSM 段经 VATPRC / SKYbrary 两处一手来源核对一致;
# RVSM 以下按 300 m 交错规则推导, 未逐层见于来源, 标注为推导值)
RVSM_EAST = [8900, 9500, 10100, 10700, 11300, 11900, 12500]     # 真航线角 000-179
RVSM_WEST = [9200, 9800, 10400, 11000, 11600, 12200]            # 真航线角 180-359
BELOW_EAST = list(range(900, 8101, 600))                        # 推导值
BELOW_WEST = list(range(600, 8401, 600))                        # 推导值

AIRCRAFT = {
    # 量级近似值, 非性能表数据: 升限对齐 RVSM 上界, 梯度按 ~2000 ft/min @450 kt 折算。
    # cruise_min 是运行包线约束而非油耗模型: 本代价函数只计气象危害, 不含油耗,
    # 若不限定巡航带, 天气平静时优化器会选最低的干净层 (自测中一度选出 1200 m) ——
    # 这对干线喷气机的中长航段不是可用建议。限定后, 选择只在真实巡航层之间进行。
    # nominal_cruise 仅用于并列时破平局 (见 recommend 排序): 气象暴露相同的层
    # 之间, 选贴近常规巡航高度者, 而不是最低者。锚点取实测 —— MU9658 同城市对
    # 同机型实际巡航于 9800/10400 m。它永远盖不过真实的威胁差异。
    "b738": {"name": "B738", "ceiling": 12500.0, "cruise_min": 7800.0,
             "nominal_cruise": 10400.0, "climb_grad": 45.0, "desc_grad": 50.0},
}

TERRAIN_CLEARANCE_M = 600.0     # 地形+余度; 这不是 MEA (真实 MEA 来自航图)

# 危害权重 (判断值, 未经本场 PIREP/QAR 回标, 图面须注明)
# 重颠簸与中度颠簸取 8:1 而非 3:1 —— 二者不是同一件事的程度差别: 重颠簸 (Ri<0.25)
# 有伤人与结构风险、须立即处置, 中度颠簸主要是舒适性。实测中 3:1 会让"76 km 重颠簸
# 但总分略低"的层压过"零重颠簸"的层, 与实际处置优先级相悖。
W_TURB = [0.0, 1.0, 8.0]            # 等级 0 / 1 (Ri<1) / 2 (Ri<0.25)
W_ICE = [0.0, 0.5, 1.5, 3.0]        # 等级 0 / 轻 / 中 / 强 (B738 有防冰, 故低于重颠簸)

# 变层惩罚: "等效 150 km 轻颠簸暴露", 与代价积分同量纲。
# 每次改变高度层都要 ATC 协调并耗油, 收益不显著就不该建议。
LEVEL_CHANGE_PENALTY = 150.0 * W_TURB[1]
MAX_LEVEL_CHANGES = 2           # 硬上限: 单纯靠惩罚仍会出现 4 次变层的锯齿剖面,
                                # 而阶梯爬升/下降在实际放行中至多一两次
DP_GAIN_THRESHOLD = 0.80        # 变层方案需优于最优恒定层 20% 才输出
MAX_LEVEL_STEP = 1              # 每列最多跨 1 层 (25 km x 45 m/km ~ 1125 m, 够 1 层不够 2 层)


# ======================================================================
# 1. 高度层与几何
# ======================================================================
def legal_levels(bearing_deg, lo=None, hi=None):
    """按真航线角返回可用的中国米制高度层。
    000-179 度用东向集, 180-359 度用西向集。lo/hi 给出时按闭区间过滤。"""
    east = 0.0 <= (bearing_deg % 360.0) < 180.0
    levels = sorted((BELOW_EAST + RVSM_EAST) if east else (BELOW_WEST + RVSM_WEST))
    if lo is not None:
        levels = [v for v in levels if v >= lo]
    if hi is not None:
        levels = [v for v in levels if v <= hi]
    return [float(v) for v in levels]


def altitude_envelope(dist, alt_start, elev_end, ceiling, climb_grad, desc_grad):
    """各采样点可达的最高高度 (爬升/下降几何包络)。

    下降侧取 max(为落地必须低于的高度, 从起点全速下降的高度): 起点已高于
    正常下降剖面时 (飞行中场景可能出现), 后者接管, 保证包络起点恒等于
    alt_start —— 飞机不会瞬移下降。"""
    d = np.asarray(dist, float) - dist[0]
    D = d[-1]
    climb_lim = alt_start + climb_grad * d
    desc_lim = np.maximum(elev_end + desc_grad * (D - d), alt_start - desc_grad * d)
    return np.minimum(ceiling, np.minimum(climb_lim, desc_lim))


def constant_level_profile(level, env, d, alt_start, desc_grad):
    """恒定层剖面: 从 alt_start 出发 (起点高于目标层时按最大下降率降至该层),
    在该层巡航, 再沿包络下降至目的地。

    起点低于目标层时 approach 恒等于 level, 退化为"沿包络爬升->巡航->下降";
    起点高于目标层 (飞行中场景) 时 approach 从 alt_start 按下降率递减, 保证
    建议剖面首点等于当前高度而不是瞬间跳到目标层。"""
    approach = np.maximum(float(level), alt_start - desc_grad * d)
    return np.minimum(env, approach)


# ======================================================================
# 2. 威胁场取值与暴露量
# ======================================================================
def _sample(grid, gh, alt):
    """逐列在给定高度上插值取威胁等级; 该列有效点不足 2 个时给 0"""
    nx = grid.shape[1]
    out = np.zeros(nx)
    for j in range(nx):
        g, h = grid[:, j], gh[:, j]
        ok = np.isfinite(g) & np.isfinite(h)
        if int(ok.sum()) >= 2:
            out[j] = float(np.interp(alt[j], h[ok], g[ok]))
    return out


def sample_hazards(field, alt):
    """返回 (颠簸等级, 积冰等级) 两条逐列序列 (浮点, 层间线性插值)"""
    return (_sample(field["turb_sev"], field["gh_mid"], alt),
            _sample(field["ice_sev"], field["gh"], alt))


def hazard_weight(turb, ice):
    """等级 -> 权重。在整数等级上与 W_TURB/W_ICE 一致, 层间线性过渡。"""
    return (np.interp(turb, [0, 1, 2], W_TURB)
            + np.interp(ice, [0, 1, 2, 3], W_ICE))


def exposure_of(alt, dist, field):
    """任意高度剖面的暴露量。分项里程对外汇报, score 仅内部排序用。"""
    alt = np.asarray(alt, float)
    turb, ice = sample_hazards(field, alt)
    seg = np.diff(np.asarray(dist, float))
    tm = 0.5 * (turb[:-1] + turb[1:])
    im = 0.5 * (ice[:-1] + ice[1:])
    return {
        "score": float(np.sum(hazard_weight(tm, im) * seg)),
        "turb_severe": float(np.sum(seg[tm >= 1.5])),
        "turb_moderate": float(np.sum(seg[(tm >= 0.5) & (tm < 1.5)])),
        "icing_mod_plus": float(np.sum(seg[im >= 1.5])),
    }


# ======================================================================
# 3. 变层动态规划
# ======================================================================
def dp_variable_level(dist, env, levels, field, alt_start, desc_grad):
    """状态 (列 j, 层 k), 每列最多跨 MAX_LEVEL_STEP 层。
    变层段两端高度取实际值做梯形积分 —— 等价于段内线性斜坡, 不瞬跳。
    惩罚只在"实际飞行高度真的改变"时计入, 免得爬升段各层高度同为包络值时
    产生凭空惩罚。"""
    nx, nk = len(dist), len(levels)
    if nk == 0:
        return None
    dd = np.asarray(dist, float) - dist[0]
    seg = np.diff(np.asarray(dist, float))
    alt = np.array([constant_level_profile(L, env, dd, alt_start, desc_grad)
                    for L in levels])                                  # (nk, nx)
    w = np.empty((nk, nx))
    for k in range(nk):
        turb, ice = sample_hazards(field, alt[k])
        w[k] = hazard_weight(turb, ice)

    # 状态多带一维"已变层次数": 只靠惩罚压不住锯齿 (实测出现过 4 次变层),
    # 变层次数是硬性运行约束, 必须显式建模
    nc = MAX_LEVEL_CHANGES + 1
    INF = float("inf")
    cost = np.full((nk, nc, nx), INF)
    pk = np.full((nk, nc, nx), -1, dtype=int)
    pc = np.full((nk, nc, nx), -1, dtype=int)
    cost[:, 0, 0] = 0.0
    for j in range(nx - 1):
        for k in range(nk):
            for c in range(nc):
                if not np.isfinite(cost[k, c, j]):
                    continue
                base = cost[k, c, j]
                for k2 in range(max(0, k - MAX_LEVEL_STEP),
                                min(nk, k + MAX_LEVEL_STEP + 1)):
                    changed = (k2 != k
                               and abs(alt[k, j + 1] - alt[k2, j + 1]) > 1.0)
                    c2 = c + (1 if changed else 0)
                    if c2 >= nc:
                        continue
                    val = base + 0.5 * (w[k, j] + w[k2, j + 1]) * seg[j]
                    if changed:
                        val += LEVEL_CHANGE_PENALTY
                    if val < cost[k2, c2, j + 1]:
                        cost[k2, c2, j + 1] = val
                        pk[k2, c2, j + 1] = k
                        pc[k2, c2, j + 1] = c
    flat = int(np.argmin(cost[:, :, -1]))
    k_end, c_end = flat // nc, flat % nc
    path = [(k_end, c_end)]
    for j in range(nx - 1, 0, -1):
        k, c = path[-1]
        path.append((int(pk[k, c, j]), int(pc[k, c, j])))
    path.reverse()
    ks = [k for k, _ in path]
    return np.array([alt[k, j] for j, k in enumerate(ks)]), ks


# ======================================================================
# 4. 建议生成
# ======================================================================
def _ranges(dist, mask, min_km=1.0):
    """把布尔掩码转成连续里程区间列表"""
    out, start = [], None
    for j, m in enumerate(mask):
        if m and start is None:
            start = dist[j]
        elif not m and start is not None:
            if dist[j] - start >= min_km:
                out.append((start, dist[j]))
            start = None
    if start is not None and dist[-1] - start >= min_km:
        out.append((start, dist[-1]))
    return out


def _reason(primary, other, dist, field):
    """主推荐相对次选的优势来自哪个威胁的哪个里程区间 —— 由数据生成, 不套模板"""
    tp, ip = sample_hazards(field, primary["alt"])
    to, io = sample_hazards(field, other["alt"])
    d_turb = hazard_weight(to, np.zeros_like(io)) - hazard_weight(tp, np.zeros_like(ip))
    d_ice = hazard_weight(np.zeros_like(to), io) - hazard_weight(np.zeros_like(tp), ip)
    tot_t, tot_i = float(np.sum(d_turb)), float(np.sum(d_ice))
    if max(tot_t, tot_i) <= 1e-6:
        return f"与 {other['label']} 的威胁暴露接近"
    name, d = ("颠簸", d_turb) if tot_t >= tot_i else ("积冰", d_ice)
    rs = _ranges(dist, d > 0.2, min_km=20.0)
    if not rs:
        return f"相对 {other['label']} 少暴露于{name}"
    a, b = max(rs, key=lambda r: r[1] - r[0])
    return f"相对 {other['label']}, 在 {a:.0f}-{b:.0f} km 段少暴露于{name}"


def convective_warning(dist, conv_flag, thermo_flag):
    """[I2] 对流告警: 高度调整不能规避, 只能横向绕飞或时间调整"""
    m = np.asarray(conv_flag, bool) | np.asarray(thermo_flag, bool)
    rs = _ranges(np.asarray(dist, float), m, min_km=1.0)
    if not rs:
        return None
    seg = ", ".join(f"{a:.0f}-{b:.0f}" for a, b in rs[:3])
    more = " 等" if len(rs) > 3 else ""
    return f"对流条件: {seg} km{more} (高度调整不可规避, 需横向绕飞或时间调整)"


def recommend(dist, terrain, field, bearing, elev_start, elev_end,
              aircraft="b738", n_options=3, start=None):
    """返回 (options, notes)。

    start=(x_now, alt_now) 时只对剩余航段建议 (飞行中场景), 建议剖面起点
    锚定当前高度。options[0] 为主推荐。"""
    dist = np.asarray(dist, float)
    terrain = np.asarray(terrain, float)
    ac = AIRCRAFT[aircraft]
    notes = []

    j0, alt_start = 0, float(elev_start)
    if start is not None:
        x_now, alt_now = start
        j0 = int(np.searchsorted(dist, x_now))
        j0 = min(j0, len(dist) - 2)
        alt_start = float(alt_now)

    d = dist[j0:]
    sub = {"turb_sev": field["turb_sev"][:, j0:], "gh_mid": field["gh_mid"][:, j0:],
           "ice_sev": field["ice_sev"][:, j0:], "gh": field["gh"][:, j0:]}
    dd = d - d[0]
    env = altitude_envelope(d, alt_start, float(elev_end), ac["ceiling"],
                            ac["climb_grad"], ac["desc_grad"])
    floor = float(np.nanmax(terrain[j0:])) + TERRAIN_CLEARANCE_M

    # 候选层下限取三者之最大: 地形+余度 / 机型巡航带下限 / 目的地标高
    # (低于目的地标高的"巡航层"会让剖面末点落在机场之下, 是几何错误)
    lo = max(floor, ac["cruise_min"], float(env[-1]))
    cand = [L for L in legal_levels(bearing, lo=lo, hi=ac["ceiling"])
            if L <= float(np.max(env))]
    if not cand:
        notes.append(f"无合法巡航层可用 (下限 {lo:.0f} m 之上无可达高度层), "
                     f"下图为纯几何包络剖面")
        return [{"label": "包络剖面 (降级)", "dist": d, "alt": env, "levels": [],
                 "primary": True, "delta": 0.0, **exposure_of(env, d, sub),
                 "reason": "无合法层可选"}], notes

    opts = []
    for L in cand:
        prof = constant_level_profile(L, env, dd, alt_start, ac["desc_grad"])
        opts.append({"label": f"{L:.0f} m", "dist": d, "alt": prof, "levels": [L],
                     **exposure_of(prof, d, sub)})
    # 主键为气象暴露; 次键仅在暴露相同时生效, 避免"同等干净就选最低层"的
    # 系统性偏差 (纯危害代价不含油耗, 会一路压到巡航带下沿)
    opts.sort(key=lambda o: (o["score"],
                             abs(o["levels"][0] - ac["nominal_cruise"])))
    runner_up = opts[1] if len(opts) > 1 else None   # 截断前留住, 否则 n_options=1
    opts = opts[:max(1, n_options)]                  # 时理由会误报"候选层唯一"

    dp = dp_variable_level(d, env, cand, sub, alt_start, ac["desc_grad"])
    if dp is not None:
        prof, path = dp
        # 变层次数只能由"真正巡航的高度"统计: 爬升/下降段各层高度同被包络钳制,
        # DP 的层索引在那里游走并不改变实际航迹, 按索引数会虚报变层次数
        used = []
        for a in np.round(prof[prof < env - 1.0]):
            if not used or used[-1] != float(a):
                used.append(float(a))
        exp = exposure_of(prof, d, sub)
        if len(used) > 1 and exp["score"] < DP_GAIN_THRESHOLD * opts[0]["score"]:
            arrow = "→".join(f"{L:.0f}" for L in used)
            opts.insert(0, {"label": f"{arrow} m ({len(used)-1} 次变层)",
                            "dist": d, "alt": prof, "levels": used, **exp})
            opts = opts[:max(1, n_options)]

    for i, o in enumerate(opts):
        o["primary"] = (i == 0)
        o["delta"] = o["score"] - opts[0]["score"]
    # 并列时如实说明: 代价函数只计气象, 同分层之间的取舍属油耗/ATC 范畴
    ties = [o["label"] for o in opts if o["delta"] < 1e-6]
    if len(ties) > 1:
        notes.append(f"{' / '.join(ties)} 气象暴露相同, 可按油耗与 ATC 需要选择 "
                     f"(本工具不含油耗模型)")
    ref = opts[1] if len(opts) > 1 else runner_up
    opts[0]["reason"] = (_reason(opts[0], ref, d, sub) if ref is not None
                         else "该航段仅此一个合法可达巡航层")
    for o in opts[1:]:
        o["reason"] = f"较主推荐多 {o['delta']:.0f} 危害·km"
    return opts, notes


# ======================================================================
# 5. 离线自测
# ======================================================================
def _synth_field(dist, ice_band=(5000, 6000), turb_band=(11000, 12500)):
    """合成威胁场。默认把积冰放在低空 (任何巡航层都得穿越, 对各层同等计费),
    强颠簸放在 11000-12500 (打中 11000/11600/12200)。这样"待在低层"不再是
    逃逸路径, 才真正考察巡航带内的选层。"""
    nx = len(dist)
    gh = np.linspace(1000, 13000, 49)[:, None] * np.ones((1, nx))
    turb = np.where((gh >= turb_band[0]) & (gh <= turb_band[1]), 2.0, 0.0)
    ice = np.where((gh >= ice_band[0]) & (gh <= ice_band[1]), 2.0, 0.0)
    return {"turb_sev": turb[:-1], "gh_mid": 0.5 * (gh[:-1] + gh[1:]),
            "ice_sev": ice, "gh": gh}


def selftest():
    print("=== SELFTEST route_advisor ===")
    dist = np.linspace(0, 1500, 61)
    terrain = np.full(61, 200.0)
    field = _synth_field(dist)
    elev0, elev1 = 10.0, 2100.0

    # 6. 合法层集为纯函数, 直接单测 (合成航路无真实经纬度, 算不出航向)
    assert legal_levels(90) [-1] == 12500 and 9200 not in legal_levels(90), \
        "东向层集错误"
    assert 10400 in legal_levels(288) and 10100 not in legal_levels(288), \
        "西向层集错误"
    west = [L for L in legal_levels(288) if L >= 8900]
    assert west == [9200, 9800, 10400, 11000, 11600, 12200], f"西向 RVSM 集错误: {west}"

    opts, notes = recommend(dist, terrain, field, 288, elev0, elev1, n_options=3)

    # 1a. 主推荐不得落入强颠簸带; 各层积冰穿越代价相同故按次键落到常规巡航层
    assert opts[0]["turb_severe"] < 50.0, \
        f"主推荐 {opts[0]['label']} 暴露于重颠簸 {opts[0]['turb_severe']:.0f} km"
    assert opts[0]["levels"] == [10400.0], \
        f"并列层未按常规巡航高度破平局, 实得 {opts[0]['label']}"

    # 1b. 把积冰移到 10200-10600 (打中 10400), 主推荐应改选次近的干净层 9800
    f2 = _synth_field(dist, ice_band=(10200, 10600))
    o1b, _ = recommend(dist, terrain, f2, 288, elev0, elev1, n_options=3)
    assert o1b[0]["levels"] == [9800.0], \
        f"巡航层被积冰打中后未改选, 实得 {o1b[0]['label']}"
    # 2. 处处不超包络, 两端贴合机场标高
    env = altitude_envelope(dist, elev0, elev1, AIRCRAFT["b738"]["ceiling"],
                            AIRCRAFT["b738"]["climb_grad"],
                            AIRCRAFT["b738"]["desc_grad"])
    assert np.all(opts[0]["alt"] <= env + 1e-6), "建议高度超出爬升/下降包络"
    assert abs(opts[0]["alt"][0] - elev0) < 1.0, "起点未贴合出发机场标高"
    assert abs(opts[0]["alt"][-1] - elev1) < 1.0, "终点未贴合目的机场标高"
    # 5. 主推荐加权暴露 <= 全部备选
    assert all(opts[0]["score"] <= o["score"] + 1e-9 for o in opts), "主推荐非最优"

    # 3. 地形抬到 9000 m -> 9200 层被排出候选集
    hi_terrain = terrain.copy()
    hi_terrain[25:35] = 9000.0
    o2, _ = recommend(dist, hi_terrain, field, 288, elev0, elev1, n_options=3)
    assert all(9200 not in o["levels"] for o in o2), "地形+余度未排除 9200 层"

    # 4. 威胁场全零时不得输出锯齿变层剖面
    flat = {"turb_sev": np.zeros_like(field["turb_sev"]), "gh_mid": field["gh_mid"],
            "ice_sev": np.zeros_like(field["ice_sev"]), "gh": field["gh"]}
    o3, _ = recommend(dist, terrain, flat, 288, elev0, elev1, n_options=3)
    assert len(o3[0]["levels"]) == 1, f"无收益仍变层: {o3[0]['label']}"

    # 8. 全零威胁场下任意剖面暴露量为零
    e0 = exposure_of(o3[0]["alt"], dist, flat)
    assert e0["score"] == 0.0 and e0["turb_severe"] == 0.0, "全零场暴露量非零"

    # 7. 飞行中场景: 建议起点=当前高度, 且不含当前位置之前的段
    x_now, alt_now = 600.0, 10400.0
    o4, _ = recommend(dist, terrain, field, 288, elev0, elev1,
                      n_options=1, start=(x_now, alt_now))
    assert o4[0]["dist"][0] >= x_now, "建议含当前位置之前的航段"
    assert abs(o4[0]["alt"][0] - alt_now) < 1.0, \
        f"建议起点 {o4[0]['alt'][0]:.0f} m 未锚定当前高度 {alt_now:.0f} m"

    print(f"  主推荐 {opts[0]['label']}: 重颠簸 {opts[0]['turb_severe']:.0f} km, "
          f"中度以上积冰 {opts[0]['icing_mod_plus']:.0f} km, "
          f"score {opts[0]['score']:.0f}")
    print(f"  次选 {opts[1]['label']}: score {opts[1]['score']:.0f} "
          f"(+{opts[1]['delta']:.0f})")
    print(f"  理由: {opts[0]['reason']}")
    print("=== SELFTEST route_advisor 全部断言通过 ===")


if __name__ == "__main__":
    selftest()
