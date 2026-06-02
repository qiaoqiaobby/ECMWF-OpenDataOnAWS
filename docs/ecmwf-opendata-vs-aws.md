# ECMWF 开放数据 — 官网规格 vs AWS 实测对比

> 数据来源：[ECMWF Open Data](https://www.ecmwf.int/en/forecasts/datasets/open-data) 官网规格 + 本工具包 AWS 实测结果
>
> 对比基准：IFS Cycle 50r1（2026-05-13 起）

---

## 1. 总览

| 维度 | 官网声明 | 我们工具覆盖 | 覆盖率 |
|------|----------|-------------|--------|
| 数据流（IFS） | oper, enfo, wave | oper, enfo, wave | **100%** |
| 数据流（AIFS） | aifs-single, aifs-ens | aifs-single, aifs-ens | **100%** |
| IFS 地面层参数（sfc） | ~55 个 | 60 个（含土壤+海浪+新增 15 个） | **100%+** |
| IFS 压力层参数（pl） | 10 个（含 z） | 9 个（z 在 sfc 中覆盖） | **100%** |
| 压力层（hPa） | 14 层 | 14 层 | **100%** |
| 海浪参数 | 13 个 | 13 个 | **100%** |
| AIFS 单模型参数 | 44 个（36 sfc + 6 pl + 2 sol） | 部分 | ~50% |
| AIFS 集合参数 | 41 个（33 sfc + 6 pl + 2 sol） | 部分 | ~50% |
| 集合统计产品 | em/es 类型（4 变量） | 未覆盖 | 0% |
| 概率产品 | ep 类型（20+ 变量） | 未覆盖 | 0% |
| 热带气旋路径 | BUFR 格式 | 未覆盖 | 0% |
| 空间分辨率 | 0.25° | 0.25° | **100%** |
| 数据格式 | GRIB2 (CCSDS 压缩) | GRIB2 | **100%** |

> **一句话结论**：数据流和步长结构完全一致，核心气象参数（风、温、压、降水）覆盖完整。差距主要在**辐射/海洋/云层分类**等扩展参数和**概率/统计类**衍生产品。

---

## 2. 数据流对比

### 2.1 IFS 数据流

| 项目 | 官网声明 | AWS 实测 | 一致？ |
|------|----------|----------|--------|
| **oper** 时次 | 00/06/12/18z | 00/06/12/18z | ✓ |
| **oper** 步长 (00/12z) | 0-144h @3h, 150-360h @6h | 0-144h @3h, 150-360h @6h | ✓ |
| **oper** 步长 (06/18z) | 0-144h @3h | 0-144h @3h | ✓ |
| **oper** type | fc | fc | ✓ |
| **enfo** 时次 | 00/06/12/18z | 00/06/12/18z | ✓ |
| **enfo** 步长 | 同 oper | 同 oper | ✓ |
| **enfo** type | ef | ef | ✓ |
| **wave** 时次 | 00/06/12/18z | 00/06/12/18z | ✓ |
| **wave** 步长 (00/12z) | 0-144h @3h, 150-240h @6h | 0-144h @3h, 150-240h @6h | ✓ |
| scda / scwv | 50r1 起废弃，合并入 oper/wave | 不存在 | ✓ |

### 2.2 AIFS 数据流

| 项目 | 官网声明 | AWS 实测 | 一致？ |
|------|----------|----------|--------|
| **aifs-single** 时次 | 00/06/12/18z | 00/06/12/18z | ✓ |
| **aifs-single** 步长 | 0-360h @6h | 0-360h @6h | ✓ |
| **aifs-ens** 时次 | 00/06/12/18z | 待验证 | ❓ |
| **aifs-ens** 步长 | 0-360h @6h | 待验证 | ❓ |

> **注**：aifs-ens 在最近的实测中四家镜像均返回 404，可能该时次尚未发布或路径有变。

### 2.3 我们未覆盖的产品类型

| 产品类型 | 官网 type | 说明 | 覆盖状态 |
|----------|-----------|------|---------|
| 集合平均 | `em` | gh, t, ws, msl 在特定层 | **未覆盖** |
| 集合标准差 | `es` | 同上 | **未覆盖** |
| 概率产品（日事件） | `ep` | 降水/阵风超阈值概率 | **未覆盖** |
| 概率产品（瞬时事件） | `ep` | 温度异常/波高概率 | **未覆盖** |
| 热带气旋路径 | BUFR | TC 路径和强度 | **未覆盖** |
| 季节预报 | — | 官网标注"尚未可用" | 不适用 |

---

## 3. 参数对比

### 3.1 地面层参数（levtype=sfc）

**图例**: ✓ 我们已覆盖 | ⚠️ 官网有但我们缺 | 🔸 参数 ID 不一致

| short_name | ID（官网） | ID（我们） | 名称 | 状态 |
|------------|-----------|-----------|------|------|
| `10u` | 165 | 165 | 10m U wind component | ✓ |
| `10v` | 166 | 166 | 10m V wind component | ✓ |
| `100u` | 228246 | 228246 | 100m U wind component | ✓ |
| `100v` | 228247 | 228247 | 100m V wind component | ✓ |
| `10fg` | 49/228028 | 49/228028 | Max 10m wind gust | ✓ |
| `2t` | 167 | 167 | 2m temperature | ✓ |
| `2d` | 168 | 168 | 2m dewpoint temperature | ✓ |
| `msl` | 151 | 151 | Mean sea level pressure | ✓ |
| `sp` | 134 | 134 | Surface pressure | ✓ |
| `tp` | 228 | 228 | Total precipitation | ✓ |
| `sf` | 144 | 144 | Snowfall water equivalent | ✓ |
| `sd` | 141 | 141 | Snow depth water equivalent | ✓ |
| `tcc` | 164 | 164 | Total cloud cover | ✓ |
| `tcwv` | 137 | 137 | Total column water vapour | ✓ |
| `tcw` | 136 | 136 | Total column water | ✓ |
| `ro` | 205 | 205 | Runoff | ✓ |
| `mucape` | 228235 | 228235 | Most-unstable CAPE | ✓ |
| `asn` | 32 | 32 | Snow albedo | ✓ |
| `skt` | 235 | 235 | Skin temperature | ✓ |
| `mn2t3` | 228027 | 228027 | Min 2m temp last 3h | ✓ |
| `mx2t3` | 228026 | 228026 | Max 2m temp last 3h | ✓ |
| `mn2t6` | **122** | **228019** | Min 2m temp last 6h | 🔸 ID 不一致 |
| `mx2t6` | **121** | **228018** | Max 2m temp last 6h | 🔸 ID 不一致 |
| `ssrd` | 169 | 169 | Surface solar radiation downwards | ✓ |
| `strd` | 175 | 175 | Surface thermal radiation downwards | ✓ |
| `slhf` | — | 147 | Surface latent heat flux | ✓ 脚本已有（官网未显式列出） |
| `sshf` | — | 146 | Surface sensible heat flux | ✓ 脚本已有（官网未显式列出） |
| `e` | — | 182 | Evaporation | ✓ 脚本已有（官网未显式列出） |
| `pev` | — | 228251 | Potential evaporation | ✓ 脚本已有（官网未显式列出） |
| `fdir` | — | 228021 | Direct solar radiation (3h) | ✓ 脚本已有（官网未显式列出） |
| `z` | 129 | 129 | Geopotential (step=0) | ✓ |
| `sdor` | 160 | 160 | Std dev sub-gridscale orography | ✓ |
| `slor` | 163 | 163 | Slope sub-gridscale orography | ✓ |
| `lsm` | 172 | 172 | Land-sea mask | ✓ |
| `tprate` | 260048 | 260048 | Total precipitation rate | ✓ 已补充 |
| `ptype` | 260015 | 260015 | Precipitation type | ✓ 已补充 |
| `cp` | 228143 | 228143 | Convective precipitation | ✓ 已补充 |
| `lcc` | 3073 | 3073 | Low cloud cover | ✓ 已补充 |
| `mcc` | 3074 | 3074 | Medium cloud cover | ✓ 已补充 |
| `hcc` | 3075 | 3075 | High cloud cover | ✓ 已补充 |
| `ttr` | 179 | 179 | Top net thermal radiation | ✓ 已补充 |
| `str` | 177 | 177 | Surface net thermal radiation | ✓ 已补充 |
| `ssr` | 176 | 176 | Surface net solar radiation | ✓ 已补充 |
| `rsn` | 33 | 33 | Snow density | ✓ 已补充 |
| `fscov` | 260289 | 260289 | Fraction of snow cover | ✓ 已补充 |
| `rowe` | 231002 | 231002 | Runoff water equivalent | ✓ 已补充 |
| `nsss` | 181 | 181 | Northward turbulent surface stress | ✓ 已补充 |
| `ewss` | 180 | 180 | Eastward turbulent surface stress | ✓ 已补充 |
| `sst` | 34 | 34 | Sea-surface temperature | ✓ 已补充 |
| `sve` | 262140 | — | Eastward sea water velocity | ⚠️ 海洋模式专属，未纳入 |
| `svn` | 262139 | — | Northward sea water velocity | ⚠️ 海洋模式专属，未纳入 |
| `sithick` | 262000 | — | Sea ice thickness | ⚠️ 海洋模式专属，未纳入 |
| `zos` | 262124 | — | Sea surface height | ⚠️ 海洋模式专属，未纳入 |

### 3.2 压力层参数（levtype=pl）

| short_name | ID | 名称 | 我们覆盖？ |
|------------|-----|------|-----------|
| `gh` | 156 | Geopotential height | ✓ |
| `t` | 130 | Temperature | ✓ |
| `u` | 131 | U component of wind | ✓ |
| `v` | 132 | V component of wind | ✓ |
| `q` | 133 | Specific humidity | ✓ |
| `r` | 157 | Relative humidity | ✓ |
| `w` | 135 | Vertical velocity | ✓ |
| `vo` | 138 | Vorticity (relative) | ✓ |
| `d` | 155 | Divergence | ✓ |
| `z` | 129 | Geopotential | ✓ 已在 sfc 中覆盖（step=0 静态场，非逐层变量） |

**压力层（hPa）**：1000, 925, 850, 700, 600, 500, 400, 300, 250, 200, 150, 100, 50, 10 — **完全一致** ✓

### 3.3 海浪参数（stream=wave）

| short_name | ID | 名称 | 我们覆盖？ |
|------------|-----|------|-----------|
| `swh` | 140229 | Significant wave height | ✓ |
| `mwd` | 140230 | Mean wave direction | ✓ |
| `mwp` | 140232 | Mean wave period | ✓ |
| `pp1d` | 140231 | Peak wave period | ✓ |
| `mp2` | 140221 | Mean zero-crossing wave period | ✓ |
| `h1012` | 140114 | Sig wave height 10-12s | ✓ |
| `h1214` | 140115 | Sig wave height 12-14s | ✓ |
| `h1417` | 140116 | Sig wave height 14-17s | ✓ |
| `h1721` | 140117 | Sig wave height 17-21s | ✓ |
| `h2125` | 140118 | Sig wave height 21-25s | ✓ |
| `h2530` | 140119 | Sig wave height 25-30s | ✓ |
| `cdww` | 140233 | Coefficient of drag with waves | ✓ |
| `wmb` | 140219 | Model bathymetry | ✓ |

> 海浪参数 **100% 覆盖** ✓

### 3.4 土壤层参数（levtype=sol）

| short_name | ID | 名称 | 层 | 我们覆盖？ |
|------------|-----|------|-----|-----------|
| `vsw` | 260199 | Volumetric soil water | Layers 1-4 | ✓ |
| `sot` | 260360 | Soil temperature | Layers 1-4 | ✓ |

> 土壤层 **100% 覆盖** ✓

### 3.5 AIFS 单模型参数（aifs-single）

官网声明 AIFS 单模型包含 36 个 sfc + 6 个 pl + 2 个 sol 参数，远超我们脚本中列出的 11 个变量。

<details>
<summary><strong>展开完整 AIFS 单模型参数表（44 个）</strong></summary>

**地面层（levtype=sfc）— 36 个**：

| short_name | ID | 名称 | 我们覆盖？ |
|------------|-----|------|-----------|
| `z` | 129 | Geopotential | ✓ |
| `sp` | 134 | Surface pressure | ✓ |
| `tcw` | 136 | Total column water | ✓ |
| `msl` | 151 | Mean sea level pressure | ✓ |
| `sdor` | 160 | Std dev sub-gridscale orography | ✓ |
| `slor` | 163 | Slope sub-gridscale orography | ✓ |
| `10u` | 165 | 10m U wind | ✓ |
| `10v` | 166 | 10m V wind | ✓ |
| `2t` | 167 | 2m temperature | ✓ |
| `2d` | 168 | 2m dewpoint | ✓ |
| `ssrd` | 169 | Surface solar radiation downwards | ✓ |
| `lsm` | 172 | Land-sea mask | ✓ |
| `strd` | 175 | Surface thermal radiation downwards | ✓ |
| `skt` | 235 | Skin temperature | ✓ |
| `100u` | 228246 | 100m U wind | ✓ |
| `100v` | 228247 | 100m V wind | ✓ |
| `sst` | 34 | Sea-surface temperature | ⚠️ 缺失 |
| `lcc` | 3073 | Low cloud cover | ⚠️ 缺失 |
| `mcc` | 3074 | Medium cloud cover | ⚠️ 缺失 |
| `hcc` | 3075 | High cloud cover | ⚠️ 缺失 |
| `rowe` | 231002 | Runoff water equivalent | ⚠️ 缺失 |
| `cp` | 228143 | Convective precipitation | ⚠️ 缺失 |
| `sf` | 228144 | Snowfall water equivalent | 🔸 AIFS 用 ID 228144，IFS 用 144 |
| `tcc` | 228164 | Total cloud cover | 🔸 AIFS 用 ID 228164，IFS 用 164 |
| `tp` | 228228 | Total precipitation | 🔸 AIFS 用 ID 228228，IFS 用 228 |
| `fscov` | 260289 | Fraction of snow cover | ⚠️ 缺失 |
| `mwp` | 140232 | Mean wave period | ✓ |
| `mwd` | 140230 | Mean wave direction | ✓ |
| `cdww` | 140233 | Coefficient of drag with waves | ✓ |
| `swh` | 140229 | Significant wave height | ✓ |
| `h1012` | 140114 | Sig wave height 10-12s | ✓ |
| `h1214` | 140115 | Sig wave height 12-14s | ✓ |
| `h1417` | 140116 | Sig wave height 14-17s | ✓ |
| `h1721` | 140117 | Sig wave height 17-21s | ✓ |
| `h2125` | 140118 | Sig wave height 21-25s | ✓ |
| `h2530` | 140119 | Sig wave height 25-30s | ✓ |
| `wmb` | 140219 | Model bathymetry | ✓ |

**压力层（levtype=pl）— 6 个**：

| short_name | ID | 名称 | 我们覆盖？ |
|------------|-----|------|-----------|
| `z` | 129 | Geopotential | ⚠️ 缺失 |
| `t` | 130 | Temperature | ✓ |
| `u` | 131 | U wind | ✓ |
| `v` | 132 | V wind | ✓ |
| `q` | 133 | Specific humidity | ✓ |
| `w` | 135 | Vertical velocity | ✓ |

> 注：AIFS pl 比 IFS pl 少 3 个变量（gh, r, vo, d 不在 AIFS 中）

**土壤层（levtype=sol）— 2 个**：vsw, sot — 与 IFS 一致 ✓

</details>

### 3.6 AIFS 集合参数（aifs-ens）

官网声明 AIFS 集合包含 33 个 sfc + 6 个 pl + 2 个 sol 参数，与 aifs-single 基本一致（少 sst, mp2, pp1d）。

> **注**：aifs-ens 在实测中四家镜像均返回 404，参数表来源为官网声明。

---

## 4. 未覆盖的产品类型

### 4.1 集合平均与标准差（type=em/es，仅 00/12z）

| short_name | ID | 名称 | 压力层 |
|------------|-----|------|--------|
| `gh` | 156 | Geopotential height | 300, 500, 1000 hPa |
| `t` | 130 | Temperature | 250, 500, 850 hPa |
| `ws` | 10 | Wind speed | 250, 850 hPa |
| `msl` | 151 | Mean sea level pressure | 单层 |

步长：0-144h @3h + 150-360h @6h

### 4.2 概率产品 — 日天气事件（type=ep，仅 00/12z）

| short_name | ID | 阈值 |
|------------|-----|------|
| `tpg1` | 131060 | 总降水 >= 1 mm |
| `tpg5` | 131061 | 总降水 >= 5 mm |
| `tpg10` | 131062 | 总降水 >= 10 mm |
| `tpg20` | 131063 | 总降水 >= 20 mm |
| `tpg25` | 131098 | 总降水 >= 25 mm |
| `tpg50` | 131099 | 总降水 >= 50 mm |
| `tpg100` | 131085 | 总降水 >= 100 mm |
| `10fgg10` | 131100 | 10m 阵风 >= 10 m/s |
| `10fgg15` | 131070 | 10m 阵风 >= 15 m/s |
| `10fgg25` | 131072 | 10m 阵风 >= 25 m/s |

步长：0-24h 到 336-360h，每 12h

### 4.3 概率产品 — 瞬时事件（type=ep，仅 00/12z）

**大气（850 hPa 温度异常概率）**：

| short_name | 说明 |
|------------|------|
| `ptsa_gt_1stdev` | 温度距平 > 1 标准差概率 |
| `ptsa_gt_1p5stdev` | 温度距平 > 1.5 标准差概率 |
| `ptsa_gt_2stdev` | 温度距平 > 2 标准差概率 |
| `ptsa_lt_1stdev` | 温度距平 < -1 标准差概率 |
| `ptsa_lt_1p5stdev` | 温度距平 < -1.5 标准差概率 |
| `ptsa_lt_2stdev` | 温度距平 < -2 标准差概率 |

**海浪（波高超阈值概率）**：

| short_name | ID | 阈值 |
|------------|-----|------|
| `swhg2` | 131074 | 有效波高 >= 2 m |
| `swhg4` | 131075 | 有效波高 >= 4 m |
| `swhg6` | 131076 | 有效波高 >= 6 m |
| `swhg8` | 131077 | 有效波高 >= 8 m |

步长：12-360h，每 12h

### 4.4 热带气旋路径

- 格式：**BUFR**（非 GRIB2）
- HRES：00/12z 至 240h，06/18z 至 90h
- ENS：00/12z 至 360h，06/18z 至 144h

---

## 5. 时效性

### 4.1 官网声明

| 信息 | 说明 |
|------|------|
| IFS 发布时间 | 实时分发计划结束后发布 |
| AIFS 发布时间 | 生产完成后**立即**发布（比 IFS 更快） |
| 滚动存档 | 保留最近 **12 次**预报运行（约 2-3 天） |
| 并发限制 | 最多 **500** 个同时连接 |
| 数据格式 | GRIB2，2023 年 7 月起使用 **CCSDS 压缩** |

### 4.2 各时次典型可用时间（北京时间）

基于实测经验，ECMWF 数据从运行到可用通常有 5-8 小时延迟：

| 运行时次 (UTC) | 北京时间 | 预计数据可用时间 (BJT) | 适用场景 |
|---------------|----------|----------------------|---------|
| 00z | 08:00 | ~13:00-16:00 | 当日下午签派参考 |
| 06z | 14:00 | ~19:00-22:00 | 当日晚间航班 |
| 12z | 20:00 | ~01:00-04:00 (+1天) | 次日凌晨/早班 |
| 18z | 02:00 (+1天) | ~07:00-10:00 (+1天) | 次日上午签派 |

> **注**：AIFS 数据通常比 IFS 早 1-2 小时可用，可作为快速参考。

---

## 6. 参数 ID 差异

以下参数在我们的脚本中使用了与官网不同的 ECMWF Parameter ID：

| 参数 | 官网 ID | 我们的 ID | 影响 |
|------|---------|-----------|------|
| `mn2t6` | 122 | 228019 | 可能是不同表（本地表 vs 全局表），实际 GRIB2 编码中两个 ID 指向同一物理量 |
| `mx2t6` | 121 | 228018 | 同上 |

> 这类差异通常不影响数据获取（GRIB2 文件按 shortName 打包），但在编程解码时需注意。

---

## 7. 结论与建议

### 一致性判定

| 维度 | 判定 |
|------|------|
| 数据流结构 | **完全一致** — oper/enfo/wave/aifs 时次和步长与官网声明完全匹配 |
| 核心气象参数 | **基本覆盖** — 风、温、压、降水、云量等核心要素齐全 |
| 扩展参数 | **存在缺口** — 云层分类（lcc/mcc/hcc）、海洋参数、降水类型等 ~10 个变量未纳入 |
| 衍生产品 | **未覆盖** — 概率产品、集合统计、热带气旋路径需另行开发 |
| 压力层/海浪 | **100% 覆盖** |

### 对数据使用者的建议

1. **常规天气预报**：当前工具已完全满足（风、温、压、降水、云量均已覆盖）
2. **航空气象**：核心参数齐全，建议补充 `lcc/mcc/hcc`（低中高云量）和 `ptype`（降水类型）
3. **新能源/辐射**：需补充 `ssr/str/ttr`（辐射收支三件套）
4. **海洋应用**：需补充 `sve/svn`（海流）、`sithick`（海冰）、`zos`（海面高度）
5. **概率预报**：需开发新脚本支持 type=ep/em/es 产品

### 未来扩展路线

```
Phase 1（当前）: 核心参数 ✓
Phase 2（建议）: + lcc/mcc/hcc + ptype + cp + fscov（航空+降水增强）
Phase 3（建议）: + 辐射参数 + 海洋参数（新能源+海洋增强）
Phase 4（建议）: + 概率产品 + 集合统计（风险决策增强）
```

---

## 8. 数据获取方式对比

| 方式 | 优点 | 缺点 | 适用场景 |
|------|------|------|---------|
| **直接 HTTP** (`wget`/`curl`) | 简单、无依赖 | 需要知道完整 URL | 少量文件下载 |
| **ecmwf-opendata** Python 包 | 官方支持、参数化查询、自动选源 | 需安装、学习 API | 程序化获取、筛选参数 |
| **本工具包** | 自动探测时次、生成报告、站点提取 | 仅覆盖核心参数 | 数据发现 + 航空气象 |
| **AWS S3 CLI** (`aws s3 ls/cp`) | 直接浏览 bucket、支持通配符 | 需 AWS CLI、配置 | 批量下载整个时次 |

```bash
# 方式 1: 直接 wget
wget "https://ecmwf-forecasts.s3.eu-central-1.amazonaws.com/20260601/18z/ifs/0p25/oper/20260601180000-24h-oper-fc.grib2"

# 方式 2: ecmwf-opendata Python 包
pip install ecmwf-opendata
python -c "
from ecmwf.opendata import Client
client = Client(source='aws')
client.retrieve(date='20260601', time='18', step=24, stream='oper', type='fc',
                target='oper_f024.grib2')
"

# 方式 3: 本工具包
python ecmwf_aws_explorer2md.py    # 发现数据
python scripts/zpjh_weather.py     # 提取站点
```

---

## 9. 许可证与引用

| 项目 | 说明 |
|------|------|
| 许可证 | **Creative Commons CC-BY-4.0** |
| 商业使用 | 允许（需署名） |
| DOI | `https://doi.org/10.21957/open-data` |
| 社区邮件列表 | `open-data-community-subscribe@lists.ecmwf.int` |
| 并发限制 | 最多 500 个同时连接 |

> 引用格式：ECMWF (2024). ECMWF Open Data: Real-time forecasts. doi:10.21957/open-data

---

## 参考资料

- [ECMWF Open Data 官网](https://www.ecmwf.int/en/forecasts/datasets/open-data)
- [ECMWF Open Data 用户文档](https://confluence.ecmwf.int/display/DAC/ECMWF+open+data%3A+real-time+forecasts+from+IFS+and+AIFS)
- [ECMWF Parameter Database](https://apps.ecmwf.int/codes/grib/param-db/)
- 许可证：Creative Commons CC-BY-4.0

---

*本文档由 ECMWF-OpenDataOnAWS 项目维护 · 对比基准日期 2026-06-02*
