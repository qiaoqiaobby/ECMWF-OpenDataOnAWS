# ROADMAP — ECMWF-OpenDataOnAWS

## 当前阶段

航路威胁剖面 V2（`scripts/route_cross_section_V2.py`）飞行中场景可用性修补：离场 SID 与计划航路投影一致性。

## 已完成

### 2026-08-04 — inflight SID 未汇合投影 [I5]

**问题**：`MU9658_410185e9.csv` 等样本在离场 SID 上时，机位最近邻塌到计划轴 VHHH@0 km，图上出现「机场坐标处高度已 3500 m」、绿线不画的观感；易被误判为未使用 `waypoints_VHHH_ZPPP.csv`（实际已使用）。

**修改点**（`scripts/route_cross_section_V2.py`）：

| 项 | 说明 |
|----|------|
| 常量 `JOIN_RESID_KM=15` / `JOIN_NEAR_X_KM=100` | 起飞端窗口内且残差过大 → 判定 SID 未汇合 |
| `_along_track_km()` | ADS-B 沿迹累积距离 |
| `_sid_not_joined()` | 未汇合判定（中段旁偏不走此分支） |
| `run_inflight` 分支 | 未汇合：不钉计划轴 0 为「当前进度」；`flown` 全假；机位标记用沿迹里程 +「SID未汇合/残差」文案；绿线画沿迹高度（横轴截断在起飞端窗口）；剩余威胁/建议仍自计划起点、当前高度推算；notes 明示绿线非计划进度 |
| 已汇合且 `j_now==0` | 仍画沿迹绿线，避免刚离地时绿线消失 |

**未做（下一步）**：预计汇合点估计、把 `x_now` 放到汇合点后再裁剩余段；SID 点写入航点表（班次相关，不作为通用解）。

**验证**（2026-08-04 已跑通）：

- [x] `python scripts/route_cross_section_V2.py data/input/MU9658_410185e9.csv --mode inflight -o route_v2_inflight.png`（exit 0，全 cache 命中）
- [x] 日志：`SID/未汇合: 距计划轴 32 km … 沿迹 44 km @ 3589 m; 不钉计划轴 0 km`
- [x] 离线断言：`_sid_not_joined(31.6, 0)` 真；残差小/中段旁偏为假；`_along_track_km` 末点 > 20 km
- [x] 横轴计划航路几何未改（仍用 waypoints 采样）

## 进行中

- 无

## 待办

- [ ] inflight：SID 汇合点估计后的 `x_now` 与 ETO 修正（第二刀）
- [ ] V2 出图 CJK 字体（DejaVu 缺中文导致注记方框）
- [ ] 如需：为 `_sid_not_joined` 加离线单测（不请求 API）

## 阻塞

- 无

## 最近验证

- 2026-08-04：确认 `.om_cache/` 有天气缓存；`v2infl_*` 与 `v2fc_*` 分 tag，inflight 仅复用同 tag 同 hash 条目。
- 2026-08-04：[I5] 落地并出图 `route_v2_inflight.png`；日志 SID 分支与离线断言通过。
