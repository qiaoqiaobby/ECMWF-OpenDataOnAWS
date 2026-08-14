# route_cross_section_V3 脚本与数据说明

本文说明「航路垂直剖面图 V3（飞行中决策版）」由哪些脚本生成、使用了哪些数据，以及如何运行。目标读者是需要复现、维护或改造该出图流程的开发者。

对照产物：`data/output/route_cross_inflight_v3_ZUUU_ZWWW.png`（ZUUU 成都双流 → ZWWW 乌鲁木齐地窝堡，航班 UEA2983，MD5 `9288D17246954694BF7E6624B149F9CE`）。

## 一、产品定位

这张图是一张「飞行中」场景的航路垂直剖面图，把三类事实画在同一张图上：

- **事实（绿色）**：已飞航段按 ADS-B 实际轨迹绘制，投影到计划航路轴；当前机位用竖线锚定。
- **建议（蓝色）**：剩余航段从当前机位/高度起，给出主推荐与备选高度层方案，含巡航段与下降段。
- **威胁诊断（填色）**：积冰、颠簸、高空风切变三类威胁带，以及 0°C / -20°C 参考等温线。

纵轴为高度（0–16 km，右侧附 hPa 刻度），横轴为沿计划航路的里程（km），并标出导航点、TOD（下降顶点，含 ETO）与终点 ETA。

## 二、生成脚本

生成流程由 1 个入口脚本与 3 个被 import 的模块组成，全部位于 `scripts/` 目录。

| 文件 | 职责 |
| --- | --- |
| `route_cross_section_V3.py` | 入口，飞行中决策版。定位当前机位、计算实测地速与 ETA、提取 TOD 与下降段威胁注记、生成多方案建议并出图 |
| `route_cross_section_V2.py` | 取数、威胁诊断（积冰/颠簸/风切变/对流）、时间对齐、绘图框架 `draw_v2`、三场景（plan / inflight / review）公共逻辑 |
| `route_cross_section.py` | 基础层（V2 注释中称 v1）。输入解析、航路几何采样、请求缓存、时间索引、地形掩蔽、中文字体自适应 |
| `route_advisor.py` | 高度层建议优化器。在威胁场上求累计暴露最小的中国米制高度层方案 |

调用关系：`V3` import `V2` 与 `route_advisor`；`V2` 再 import `route_cross_section`（v1）与 `route_advisor`。取数参数与 V2 的 inflight 场景完全同构（缓存 tag 同为 `v2infl`），同一航班反复出图不重复消耗 API 配额。

## 三、本地输入数据

### 1. ADS-B 轨迹 CSV

默认输入 `data/input/EU2983_4103a9da (1).csv`。来源为外部提供的静态 ADS-B 轨迹文件（脚本未记录上游来源，待确认）。

表头与示例：

```
Timestamp,UTC,Callsign,Position,Altitude,Speed,Direction
1785886534,2026-08-04T23:35:34Z,UEA2983,"30.563587,103.954765",0,0,112
```

| 列 | 含义 |
| --- | --- |
| `Timestamp` | Unix 秒时间戳 |
| `UTC` | ISO 8601 时刻（UTC） |
| `Callsign` | 航班呼号 |
| `Position` | `纬度,经度`（十进制度） |
| `Altitude` | 气压高度（m） |
| `Speed` | 地速（kt） |
| `Direction` | 航向（度） |

`data/input/` 下另有多份轨迹样例，如 `MU9612_3bab0ccf.csv`、`MU9658_40fd64b6.csv`。

### 2. 航路导航点 CSV

默认输入 `data/input/waypoints_ZUUU_ZWWW.csv`，共 59 个导航点。列约定：

```
序号,代号,类型/名称,进入该点的航段,纬度(十进制度),经度(十进制度),度分秒(纬度经度)
```

`代号` 为机场（如 `ZUUU`、`ZWWW`）、航路点（如 `OMKEG`、`LAXAT`）或导航台（如 `CZH` VOR/DME、`HLC` VOR/DME）。脚本用其中的经纬度重建计划航路大圆，并将 ADS-B 轨迹投影到该轴上。

## 四、气象数据（在线获取）

气象数据来自 Open-Meteo API，按 4 批请求，共 35 个气压层 × 6 个剖面变量 + 5 个地面变量。

### 接口

| 用途 | URL |
| --- | --- |
| GFS 预报 | `https://api.open-meteo.com/v1/gfs`（模型 `ncep_gfs_seamless`） |
| 历史预报 | `https://historical-forecast-api.open-meteo.com/v1/forecast`（距今 ≥3 天的历史航班） |
| 地形海拔 | `https://api.open-meteo.com/v1/elevation` |
| ICON 对流 | `https://api.open-meteo.com/v1/dwd-icon`（可选，`--icon` 叠加云顶/云底） |

### 气压层（35 层）

- 低层 `LOW_LEVELS`：1000–700 hPa，共 13 层。
- 积冰层 `ICING_LEVELS`：675–350 hPa，共 14 层。
- 高层 `UPPER_LEVELS`：325–150 hPa，共 8 层。

### 变量

剖面变量 `PROFILE_VARS`：`temperature`、`relative_humidity`、`wind_speed`、`wind_direction`、`geopotential_height`、`cloud_cover`。

地面变量 `SURFACE_VARS`：`cape`、`convective_inhibition`、`lifted_index`、`wind_gusts_10m`、`freezing_level_height`。

另有 `vertical_velocity_500hPa`（对流判据）。请求统一指定 `wind_speed_unit=ms` 与 `timezone=UTC`。

### 时间对齐

- 已飞航段：各采样点取 ADS-B 投影点的实际过点时刻。
- 剩余航段：`now + 剩余里程 / 实测地速` 推算，取最近预报时次。
- 实测地速不可用时，回退到 `--gs` 默认值 450 kt。

## 五、本地缓存

Open-Meteo 响应缓存于 `.om_cache/`，JSON 格式，有效期 `CACHE_TTL_S = 3600` 秒。文件名按请求 tag 前缀区分：

- `v2infl_*`：飞行中场景取数（V3 与本图共用）。
- `v2plan_*` / `v2fc_*` / `v2hist_*`：其他场景与时次。
- `elev_*`：地形海拔。
- `gfs_*` / `gfs_hist_*` / `icon_*`：历史脚本遗留。

飞行中场景的落地计划另存于 `plans/route_plan_<route>_<depdate>.json`（V3 本图不落盘该文件）。

## 六、输出

出图路径由起点/终点代号自动命名：

```
data/output/route_cross_inflight_v3_{起点}_{终点}.png
```

例如 `route_cross_inflight_v3_ZUUU_ZWWW.png`。可用 `-o` 覆盖输出路径。

交互页（同一套诊断，不在浏览器取数）：

```
web/route_cross_section.html                         模板
web/vendor/echarts.min.js                            ECharts 5.5.0 本地库
web/fixtures/selftest.json                           离线夹具
web/route_cross_inflight_v3_{起点}_{终点}.json       --dump-json 生成物，不进库
web/route_cross_inflight_v3_{起点}_{终点}.html       --embed 生成物，不进库
```

`--embed` 路径必须位于项目 `web/` 下，否则非零退出。内嵌页依赖相对路径 `vendor/echarts.min.js`，不要拷出 `web/`。模板无内嵌数据时可在 `web/` 下起 HTTP，用 `?data=fixtures/selftest.json` 打开。`file://` 只能打开 `--embed` 自包含页。

JSON 为 schema 2：威胁带是与 `draw_v2` 同源的等值多边形（高度单位米，距离单位 km），文案字段为 `option_lines` 与 `footer`。页面不画风羽。

## 七、运行方式

依赖：`requests`、`numpy`、`matplotlib`；`scipy` 可选（等值线三次样条平滑，缺失时退回粗网格直画）。

```powershell
cd scripts

# IDE 默认配置（EU2983 + waypoints_ZUUU_ZWWW.csv）
python route_cross_section_V3.py

# 指定轨迹与航路
python route_cross_section_V3.py data/input/MU9658_40fd64b6.csv --waypoints data/input/waypoints_VHHH_ZPPP.csv

# 离线自测（不请求 API）
python route_cross_section_V3.py --selftest

# 同一次运行出 PNG + 交互页
python route_cross_section_V3.py --embed web/route_cross_inflight_v3_ZUUU_ZWWW.html --dump-json web/route_cross_inflight_v3_ZUUU_ZWWW.json
```

常用参数：`--now ISO` 把 ADS-B 截断到指定时刻（演示用）；`--gs` 备用地速（kt）；`--aircraft b738`；`--options N` 建议条数；`--no-cache` 禁用缓存；`-o` 输出 PNG 路径；`--dump-json PATH` 导出 schema 2 JSON；`--embed PATH` 写自包含 HTML（必须在 `web/` 下）。

## 八、图面元素对照

| 图面元素 | 颜色/线型 | 来源字段 |
| --- | --- | --- |
| 已飞实际轨迹 | 绿色实线 | ADS-B 投影后的实际高度 |
| 当前机位 | 竖虚线 + 圆点标注 | 末条 ADS-B 报文 |
| 剩余建议（主推荐） | 蓝色粗实线 | `route_advisor.recommend` |
| 剩余建议（备选） | 蓝色细虚线 | 同上 |
| 颠簸带 | 红色两档 | 颠簸潜势 TP（Ri<1 / Ri<0.25） |
| 积冰带 | 青色三档 | 三因子乘积分档 |
| 风切变带 | 洋红三档 | 垂直风切变（m/s）/km |
| 0°C / -20°C 等温线 | 灰色实线/虚线 | `temperature` |
| 风羽 | 灰色 | `wind_speed`、`wind_direction`（仅 PNG；Web 未绘） |
| 地形 | 深灰填充 | Open-Meteo elevation |
| 底部标记条 | 三角形（空心/实心） | 对流、热力、强阵风逐点标志 |

威胁诊断阈值与代价权重见 `route_cross_section_V2.py` 与 `route_advisor.py` 顶部常量注释，依据 `docs/Zpjh_icing_turbulence_windshear.md` 与 `docs/plan/route_cross_section_V2_三场景高度建议_编码计划_20260804_1912.md`。
