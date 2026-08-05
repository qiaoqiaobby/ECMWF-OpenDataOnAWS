# ROADMAP — ECMWF-OpenDataOnAWS

## 当前阶段

航路威胁剖面 V3（`scripts/route_cross_section_V3.py`）：飞行中「已飞实际 + 剩余多方案」决策版初版可用。

## 已完成

### 2026-08-05 — V3 飞行中决策版（已飞实际 + 剩余多方案 + TOD）

**动机**：V2 inflight 只给 1 条建议、无下降段信息。飞行中的决策变量是保持/爬/降三选一加 TOD 时机，单方案呈现丢掉了对比信息。

**实现**（`scripts/route_cross_section_V3.py`，新文件，取数/诊断/绘图/优化器全部 import v1/V2/route_advisor 复用）：

| 项 | 说明 |
|----|------|
| 完整画布 | 已飞段按 ADS-B 实际画绿线（投影计划轴），机位竖线锚定 |
| 剩余多方案 | `recommend(start=(x_now, alt_now), n_options=3)`，计划式「主推荐+备选+依据」文本块，剖面含巡航+下降 |
| TOD 显式化 | `tod_index()` 提取主推荐 TOD，横轴刻度标 `TOD HH:MMZ`，终点刻度标 ETA |
| 下降段注记 | `descent_note()` 列出 TOD 后穿越的颠簸/积冰带；无威胁也明说 |
| 缓存同构 | 取数参数与 tag 与 V2 inflight 完全一致，同航班反复出图不重复耗配额 |

**验证**：

- [x] 离线自测：TOD 落在最后在层点、无下降段返回 None、下降段积冰点名、全净场报无显著威胁（断言全过）
- [x] 实跑 UEA2983 (ZUUU→ZWWW)：机位 1452 km/9174 m，主推荐 9200 m，TOD 2779 km ETO 02:41Z，ETA 02:55Z，图 `data/output/route_cross_inflight_v3_ZUUU_ZWWW.png`

**已知限制**：25 km 采样 × 50 m/km 下降梯度 = 每步 1250 m，薄于约 1.2 km 的威胁带在下降段可能被跨采样漏检（advisor 暴露积分同源，产品内自洽）。

### 2026-08-04 — inflight SID 未汇合：实际 + 计划剖面 [I5]

**问题**：`MU9658_410185e9.csv` 离场 SID 上时，机位最近邻塌到计划轴 VHHH@0 km；首刀只修了绿线（实际），蓝线（计划/建议）仍从 VHHH@0 重画整段爬升，与「当前位置起剩余计划」语义不符。

**修改点**（`scripts/route_cross_section_V2.py`）：

| 项 | 说明 |
|----|------|
| 常量 `JOIN_RESID_KM=15` / `JOIN_NEAR_X_KM=100` | 起飞端窗口内且残差过大 → 判定 SID 未汇合 |
| `_along_track_km()` / `_sid_not_joined()` | 沿迹距离与未汇合判定 |
| `_pin_profile_start()` | 建议剖面前端钉死 `(x_now, alt_now)`，避免 searchsorted 跳列留缝 |
| **实际（绿）** | 未汇合：沿迹高度；机位标「SID未汇合/残差」 |
| **计划/建议（蓝）** | 未汇合：`start=(沿迹代理里程, alt_now)`，自当前机位起画剩余爬升+巡航+下降，**不再从 VHHH@0 重画**；已汇合同理从投影机位起 |
| 气象底图 | 仍沿完整 waypoints 计划轴取数；未汇合时 epoch 钳到 ≥ now |
| notes | 明示绿=沿迹、蓝=自当前位置剩余建议 |

**未做（下一步）**：预计汇合点（真正计划轴 `x_now`）估计；SID 点入航点表（班次相关，非通用解）。

**验证**：

- [x] 离线：`_sid_not_joined(31.6, 0)`；`recommend(start=marker)` 时 `dist0≈marker`、`alt0=alt_now`
- [x] 出图：日志 `蓝线/建议自 44 km 起`，`当前 44 km / 3589 m`，剩余 1356 km
- [x] 全 cache 命中，exit 0

## 进行中

- 无

## 待办

- [ ] inflight：SID 汇合点估计后的真计划轴 `x_now` 与 ETO（第二刀）
- [ ] V2 出图 CJK 字体（DejaVu 缺中文导致注记方框）
- [ ] 如需：为 `_sid_not_joined` / `_pin_profile_start` 加离线单测

## 阻塞

- 无

## 最近验证

- 2026-08-04：`.om_cache/` 天气缓存可用；`v2infl_*` 与 `v2fc_*` 分 tag。
- 2026-08-04：[I5] 绿线 + 蓝线起点一并修正；出图复验见上清单。
