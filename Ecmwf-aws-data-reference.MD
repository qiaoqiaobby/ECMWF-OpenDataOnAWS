# ECMWF AWS 开放数据参考手册

> **数据来源**：`ecmwf-forecasts.s3.eu-central-1.amazonaws.com`
> **本文依据**：实际探索结果（运行时次 20260601 18z，2026-06-02 生成）
> **与官网一致性**：AWS bucket 是 ECMWF `data.ecmwf.int` 的完整镜像，同一 GRIB2 文件

---

## 总览

| 维度 | 说明 |
|------|------|
| 数据更新频率 | 每日 4 次（00 / 06 / 12 / 18 UTC） |
| 滚动保留窗口 | 最近 12 次运行（约 2–3 天） |
| 文件格式 | GRIB2（CCSDS 压缩，Cycle 48r1 起） |
| 空间分辨率 | 0.25°（约 28 km） |
| 授权协议 | CC-BY-4.0，可商业使用须注明来源 |
| 可用数据集 | IFS HRES 确定性预报 / IFS ENS 集合预报 / 海浪预报 / AIFS AI预报 |
| 探索工具 | `https://data.ecmwf.int/forecasts/`（官方文件浏览器） |

**URL 通用模板：**
```
https://ecmwf-forecasts.s3.eu-central-1.amazonaws.com
  /{YYYYMMDD}/{HH}z/{model}/{resolution}/{stream}
  /{YYYYMMDD}{HH}0000-{step}h-{stream}-{type}.grib2
```

---

## 一、IFS HRES 高分辨率确定性预报（首选）

**定位**：全球最高质量的确定性数值天气预报，ATC 流量管理的核心数据源。

| 属性 | 值 |
|------|-----|
| 模型路径 | `ifs/0p25/oper/` |
| 文件类型标识 | `oper-fc` |
| 单文件大小 | 约 130–142 MB |
| 运行时次 | 00 / 06 / 12 / 18 UTC（每日 4 次） |
| 预报步长（00/12z） | 0–144h 每 3h，150–360h 每 6h |
| 预报步长（06/18z） | 0–144h 每 3h（50r1 起从 scda 合并） |

**下载地址模板：**
```
https://ecmwf-forecasts.s3.eu-central-1.amazonaws.com
  /20260601/18z/ifs/0p25/oper/
  /20260601180000-{step}h-oper-fc.grib2
```

**实测可用步长示例（20260601 18z）：**

| 步长 | 预报时效 | 文件大小 | 直接下载地址 |
|------|---------|---------|-------------|
| f000 | 分析场（初始场） | 129.7 MB | `…/20260601180000-0h-oper-fc.grib2` |
| f003 | +3h | 137.6 MB | `…/20260601180000-3h-oper-fc.grib2` |
| f006 | +6h | 137.9 MB | `…/20260601180000-6h-oper-fc.grib2` |
| f024 | +24h | 139.7 MB | `…/20260601180000-24h-oper-fc.grib2` |
| f048 | +48h | 141.6 MB | `…/20260601180000-48h-oper-fc.grib2` |

> 注：一个 GRIB2 文件**同时包含**地面层（sfc）和压力层（pl）所有变量，不分文件。

---

### 1.1 压力层参数（levtype=pl）——高空数据

**压力层（hPa）共 14 层：**
```
1000 · 925 · 850 · 700 · 600 · 500 · 400 · 300 · 250 · 200 · 150 · 100 · 50 · 10
```
> 10 hPa 为 IFS Cycle 50r1（2026-05-13）新增

**9 个变量 × 14 层 = 最多 126 个格点场 / 每步长文件：**

| short_name | ECMWF ID | 完整变量名 | 单位 | ATC 场景用途 |
|-----------|---------|-----------|------|-------------|
| `gh` | 156 | Geopotential height | gpm | 飞行高度层基准、等压面高度 |
| `t` | 130 | Temperature | K | 各高度气温、积冰判断、DA 计算 |
| `u` | 131 | U component of wind | m/s | 高空风东西分量、颠簸分析 |
| `v` | 132 | V component of wind | m/s | 高空风南北分量、颠簸分析 |
| `q` | 133 | Specific humidity | kg/kg | 积冰、云中含水量判断 |
| `r` | 157 | Relative humidity | % | 云层判断、结冰区识别 |
| `w` | 135 | Vertical velocity | Pa/s | 上升/下沉气流、对流强度 |
| `vo` | 138 | Vorticity (relative) | s⁻¹ | 气旋识别、天气系统分析 |
| `d` | 155 | Divergence | s⁻¹ | 辐散辐合、天气系统演变 |

**ZPJH 机场（lat=21.97, lon=100.76）最关键压力层组合：**

| 压力层 | 对应高度（参考） | 优先变量 | 原因 |
|--------|--------------|---------|------|
| 850 hPa | ~1500m | `t` `u` `v` `r` | 低空急流、谷地风、低层湿度 |
| 700 hPa | ~3000m | `t` `u` `v` `gh` | 中低层天气系统、云顶高度 |
| 500 hPa | ~5500m | `gh` `t` `w` | 高空槽线、上升运动 |
| 200 hPa | ~12000m | `u` `v` `gh` | 急流核、高空颠簸（越洋航路） |

---

### 1.2 地面层参数（levtype=sfc）

同一 GRIB2 文件内，地面层参数共 **35 个变量**：

**气象核心（ATC 直接相关）：**

| short_name | 完整名称 | 单位 | 用途 |
|-----------|---------|------|------|
| `2t` | 2m temperature | K | 跑道温度、DA/PA 计算 |
| `2d` | 2m dewpoint | K | 地面露点、相对湿度推算 |
| `10u` / `10v` | 10m wind U/V | m/s | 地面风、跑道风分量 |
| `100u` / `100v` | 100m wind U/V | m/s | 低空风切变参考 |
| `10fg` | Max 10m wind gust | m/s | 阵风、低空风切预警 |
| `msl` | Mean sea level pressure | Pa | QNH、天气系统识别 |
| `sp` | Surface pressure | Pa | QFE、高原机场气压修正 |
| `tcc` | Total cloud cover | 0–1 | 云量、VMC/IMC 判断 |
| `tp` | Total precipitation | m | 降水、跑道积水风险 |
| `sf` | Snowfall water equivalent | m | 降雪、跑道积雪风险 |
| `mucape` | Most-unstable CAPE | J/kg | 对流强度、雷暴风险 |
| `tcwv` | Total column water vapour | kg/m² | 整层可降水量 |

**地表与土壤（间接参考）：**

| short_name | 完整名称 | 备注 |
|-----------|---------|------|
| `z` | Geopotential（地形） | step=0 静态场，只有初始场 |
| `lsm` | Land-sea mask | 陆海掩膜 |
| `skt` | Skin temperature | 地面皮温 |
| `sd` | Snow depth water equivalent | 积雪深度 |
| `ssrd` / `strd` | 短波/长波辐射 | 能见度、云量间接指标 |
| `vsw` | Volumetric soil water (4层) | levtype=sol |
| `sot` | Soil temperature (4层) | levtype=sol |
| `mn2t3` / `mx2t3` | 3h最低/最高气温 | 极端温度监控 |
| `mn2t6` / `mx2t6` | 6h最低/最高气温 | 极端温度监控 |

---

## 二、IFS ENS 集合预报（不确定性评估）

**定位**：51 个集合成员，用于预报概率评估和极端事件识别。

| 属性 | 值 |
|------|-----|
| 模型路径 | `ifs/0p25/enfo/` |
| 文件类型标识 | `enfo-ef` |
| 单文件大小 | 约 **5.9–6.5 GB**（含全部 51 成员） |
| 集合成员数 | 50 扰动成员（50r1 起控制预报改用 oper fc） |
| 步长 | 00/12z: 0–360h @ 3h/6h；06/18z: 0–144h @ 3h |

**下载地址模板：**
```
https://ecmwf-forecasts.s3.eu-central-1.amazonaws.com
  /20260601/18z/ifs/0p25/enfo/
  /20260601180000-{step}h-enfo-ef.grib2
```

> ⚠ 单文件 6 GB，仅建议在需要概率预报时下载。对 PlanFlight 当前阶段，优先用 oper（140 MB）。

---

## 三、海浪预报（levtype=sfc，stream=wave）

**定位**：全球海浪模式预报，对内陆机场 ZPJH 参考价值有限，可忽略。

| 属性 | 值 |
|------|-----|
| 模型路径 | `ifs/0p25/wave/` |
| 文件类型标识 | `wave-fc` |
| 单文件大小 | 约 **10 MB** |
| 步长 | 0–240h @ 3h/6h |

**海浪参数（50r1 新增多个）：**

| short_name | 完整名称 |
|-----------|---------|
| `swh` | Significant wave height |
| `mwd` | Mean wave direction |
| `mwp` | Mean wave period |
| `pp1d` | Peak wave period |
| `mp2` / `h1012`…`h2530` | 50r1 新增分周期波高 |

**下载地址模板：**
```
https://ecmwf-forecasts.s3.eu-central-1.amazonaws.com
  /20260601/18z/ifs/0p25/wave/
  /20260601180000-{step}h-wave-fc.grib2
```

---

## 四、AIFS AI 预报系统

**定位**：ECMWF 数据驱动 AI 预报，精度已超越 GraphCast，**所有参数完全开放无子集限制**。

### 4.1 AIFS 单模型确定性预报（aifs-single）

| 属性 | 值 |
|------|-----|
| 模型路径 | `aifs-single/0p25/oper/` |
| 文件标识 | `oper-fc` |
| 单文件大小 | 约 **82–86 MB** |
| 步长 | 0–360h @ 6h（每 6h 一个文件） |
| 可用变量 | `2t` `10u` `10v` `msl` `tp` `tcc` `gh` `t` `u` `v` `q` 等 |
| 特点 | 无 IFS 开放子集的变量限制，发布时间比 IFS 更早 |

**实测下载地址（20260601 18z）：**
```
https://ecmwf-forecasts.s3.eu-central-1.amazonaws.com/20260601/18z/aifs-single/0p25/oper/20260601180000-0h-oper-fc.grib2
https://ecmwf-forecasts.s3.eu-central-1.amazonaws.com/20260601/18z/aifs-single/0p25/oper/20260601180000-24h-oper-fc.grib2
https://ecmwf-forecasts.s3.eu-central-1.amazonaws.com/20260601/18z/aifs-single/0p25/oper/20260601180000-120h-oper-fc.grib2
https://ecmwf-forecasts.s3.eu-central-1.amazonaws.com/20260601/18z/aifs-single/0p25/oper/20260601180000-240h-oper-fc.grib2
```

### 4.2 AIFS 集合预报（aifs-ens）

| 属性 | 值 |
|------|-----|
| 模型路径 | `aifs-ens/0p25/oper/` |
| 步长 | 0–360h @ 6h |
| 特点 | AI 集合预报，50 成员，全参数开放 |

---

## 五、数据流（Stream）速查

| Stream | 含义 | type | 文件命名 | 单文件大小 |
|--------|------|------|---------|----------|
| `oper` | IFS HRES 确定性 | `fc` | `*-oper-fc.grib2` | ~130–142 MB |
| `enfo` | IFS ENS 集合 | `ef` | `*-enfo-ef.grib2` | ~6 GB |
| `wave` | 海浪模式 | `fc` | `*-wave-fc.grib2` | ~10 MB |
| `oper`（AIFS）| AIFS 确定性 | `fc` | `*-oper-fc.grib2` | ~82–86 MB |

---

## 六、PlanFlight 推荐下载策略

### 最小可用集（每次运行约 280 MB）

```
# 取最新 18z 运行，下载 f000 / f006 / f012 / f024 四个步长
oper f000  →  分析场（当前实况参考）
oper f006  →  未来 6h
oper f012  →  未来 12h
oper f024  →  未来 24h（次日航班计划参考）
```

### 完整 24h 预报集（每次运行约 1.4 GB）

```
oper f000 → f024，步长 3h，共 9 个文件
每文件 ~140 MB，含 sfc + pl 全部变量
```

### 下载脚本片段（Python）

```python
import requests
from datetime import datetime, timezone

BASE = "https://ecmwf-forecasts.s3.eu-central-1.amazonaws.com"
DATE = "20260601"
CYCLE = "18"
STEPS = [0, 6, 12, 24]   # 按需调整

for step in STEPS:
    fname = f"{DATE}{CYCLE}0000-{step}h-oper-fc.grib2"
    url = f"{BASE}/{DATE}/{CYCLE}z/ifs/0p25/oper/{fname}"
    r = requests.get(url, stream=True)
    with open(fname, "wb") as f:
        for chunk in r.iter_content(1024 * 1024):
            f.write(chunk)
    print(f"✓ {fname}  {r.headers.get('Content-Length','?')} bytes")
```

---

## 附：镜像源对照

同一数据在三个云上同步，网络不通时切换：

| 云服务商 | 基础 URL |
|---------|---------|
| **AWS**（主）| `https://ecmwf-forecasts.s3.eu-central-1.amazonaws.com` |
| Azure | `https://ai4edataeuwest.blob.core.windows.net/ecmwf` |
| Google Cloud | `https://storage.googleapis.com/ecmwf-opendata` |

路径结构三者完全一致，替换域名即可。

---

*基于实际探索数据生成 · IFS Cycle 50r1（2026-05-13）· CC-BY-4.0*