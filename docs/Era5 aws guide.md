# ERA5 AWS S3 数据下载器使用文档

> **脚本**：`era5_aws_downloader.py`
> **数据源**：`s3://nsf-ncar-era5`（NSF NCAR，AWS us-east-1，无需账号）
> **核心能力**：自动获取最新可用 ERA5 历史月份数据，裁剪区域，提取 ZPJH 时间序列，生成数据报告

---

## 目录

1. [环境安装](#1-环境安装)
2. [数据源说明](#2-数据源说明)
3. [快速开始](#3-快速开始)
4. [运行模式详解](#4-运行模式详解)
5. [输出文件结构](#5-输出文件结构)
6. [数据报告模板](#6-数据报告模板)
7. [读取数据示例](#7-读取数据示例)
8. [常见问题](#8-常见问题)
9. [变量完整参考](#9-变量完整参考)

---

## 1. 环境安装

### 1.1 创建 Conda 环境

```bash
conda create -n era5_env python=3.10 -y
conda activate era5_env
```

### 1.2 安装依赖

```bash
# 核心依赖（conda-forge 更稳定）
conda install -c conda-forge boto3 s3fs xarray netcdf4 scipy numpy pandas -y

# 终端美化（可选）
pip install rich

# 验证安装
python -c "import boto3, xarray, s3fs, pandas; print('✓ 全部依赖已就绪')"
```

### 1.3 VS Code 配置

```
Ctrl+Shift+P → Python: Select Interpreter → conda: era5_env
```

**无需任何 AWS 账号或密钥**，`nsf-ncar-era5` 是完全公开的 bucket，脚本使用匿名访问。

---

## 2. 数据源说明

### 2.1 nsf-ncar-era5 是什么

| 属性 | 值 |
|------|-----|
| Bucket | `s3://nsf-ncar-era5` |
| 维护方 | NSF NCAR（美国国家大气研究中心） |
| AWS 区域 | `us-east-1` |
| 数据格式 | CF-compliant NetCDF4 |
| 空间分辨率 | 0.25°（约 31 km）|
| 时间分辨率 | 逐小时 |
| 时间覆盖 | 1940 年至今（延迟约 90 天）|
| 垂直层次 | 37 个标准压力层（插值自 137 模式层）|
| 访问费用 | 免费（AWS Open Data Program）|
| 授权协议 | CC-BY-4.0 |

### 2.2 延迟机制

```
ERA5T（近实时版）  ──  约 5 天延迟（有小误差，后续会被修正）
       ↓ 约 2–3 个月后覆盖
ERA5（最终版）     ──  约 90 天延迟（经完整质控，数据稳定）
```

脚本默认使用 **95 天**作为保守切割点，确保获取到的是已稳定发布的数据。

### 2.3 Bucket 路径结构

```
s3://nsf-ncar-era5/
├── e5.oper.an.pl/                          ← 压力层分析场
│   └── YYYYMM/
│       └── e5.oper.an.pl.{table}_{param}_{short}.ll025sc.{start}_{end}.nc
├── e5.oper.an.sfc/                         ← 地面层分析场
│   └── YYYYMM/
│       └── e5.oper.an.sfc.{table}_{param}_{short}.ll025sc.{start}_{end}.nc
└── e5.oper.fc.sfc/                         ← 地面层短期预报场（累积量）
```

**文件命名解析示例：**

```
e5.oper.an.pl.128_130_t.ll025sc.1979010100_1979013123.nc
│           │  │   │   │  │
│           │  │   │   │  └─ 时间范围
│           │  │   │   └──── 分辨率/类型标识
│           │  │   └──────── short name (t = temperature)
│           │  └──────────── ECMWF 参数编号 (130 = temperature)
│           └─────────────── GRIB 表格编号 (128)
└─────────────────────────── 域 (pl = pressure levels)
```

---

## 3. 快速开始

### 3.1 基础运行（自动获取最新月份，关键5层）

```bash
python era5_aws_downloader.py
```

脚本自动计算「今天 − 95天」对应的月份，下载该月数据。

### 3.2 指定月份

```bash
python era5_aws_downloader.py --month 202503
```

### 3.3 全量37层模式

```bash
python era5_aws_downloader.py --mode full
```

### 3.4 仅00/06/12/18z四时次

```bash
python era5_aws_downloader.py --mode synoptic
```

### 3.5 预演（不下载，只列出文件）

```bash
python era5_aws_downloader.py --dry-run
```

### 3.6 完整参数说明

```
用法: python era5_aws_downloader.py [选项]

选项:
  --month   YYYYMM   指定目标月份（默认：自动计算最新可用）
  --mode    模式      key5    关键5层（200/300/500/700/850 hPa）[默认]
                      full    全量37层
                      synoptic 仅00/06/12/18z四时次（节省存储）
  --output  目录      输出根目录（默认：./era5_data）
  --dry-run           仅列出文件，不下载
  --no-report         不生成 Markdown 报告
```

---

## 4. 运行模式详解

### 4.1 key5 模式（默认，推荐 PlanFlight）

- **压力层**：200 / 300 / 500 / 700 / 850 hPa（5层）
- **时间**：逐小时（每月约 744 个时次）
- **单月预估大小**：约 2–5 GB（区域裁剪后约 200–500 MB）
- **适用场景**：ATC 流量管理的航空气象分析

### 4.2 full 模式（研究级）

- **压力层**：全量 37 层（1–1000 hPa）
- **时间**：逐小时
- **单月预估大小**：约 15–30 GB（区域裁剪后约 1–3 GB）
- **适用场景**：大气结构完整分析、ML 训练数据集

### 4.3 synoptic 模式（轻量级）

- **压力层**：关键5层
- **时间**：仅 00/06/12/18 UTC（每月 124 个时次）
- **单月预估大小**：约 50–150 MB（区域裁剪后）
- **适用场景**：快速验证、算法原型开发

### 4.4 压力层对应高度参考

| 压力层 (hPa) | 近似高度 | 航空意义 |
|-------------|---------|---------|
| 200 | ~12,000 m (FL390) | 急流、高空颠簸 |
| 300 | ~9,000 m (FL295) | 高空风分析 |
| 500 | ~5,500 m (FL180) | 天气系统分析、中层槽 |
| 700 | ~3,000 m (FL100) | 中低层天气、云顶 |
| 850 | ~1,500 m (FL050) | 低空急流、ZPJH 谷地 |

---

## 5. 输出文件结构

```
era5_data/
└── YYYYMM/                                   ← 目标月份目录
    ├── raw/                                  ← 原始下载文件（可选）
    │   ├── e5.oper.an.pl.128_130_t.*.nc      ← 压力层温度
    │   ├── e5.oper.an.pl.128_131_u.*.nc      ← 压力层U风
    │   ├── e5.oper.an.pl.128_132_v.*.nc      ← 压力层V风
    │   ├── e5.oper.an.pl.128_129_z.*.nc      ← 位势高度
    │   ├── e5.oper.an.pl.128_157_r.*.nc      ← 相对湿度
    │   ├── e5.oper.an.sfc.128_167_2t.*.nc    ← 2m温度
    │   ├── e5.oper.an.sfc.128_165_10u.*.nc   ← 10m U风
    │   ├── e5.oper.an.sfc.128_166_10v.*.nc   ← 10m V风
    │   ├── e5.oper.an.sfc.128_151_msl.*.nc   ← 海平面气压
    │   └── ...
    ├── processed/                            ← 裁剪+筛选后的文件
    │   ├── proc_e5.oper.an.pl.128_130_t.*.nc ← ZPJH区域，目标压力层
    │   └── ...
    ├── zpjh_timeseries.csv                   ← ZPJH 坐标点时间序列
    └── era5_report_YYYYMM.md                 ← 数据报告
```

---

## 6. 数据报告模板

脚本每次运行后自动生成 `era5_report_YYYYMM.md`，包含以下章节：

```
# ERA5 数据下载报告

## 总览信息
（目标月份、模式、数据量、区域等）

## 1. Bucket 结构
（nsf-ncar-era5 所有可用域和月份范围）

## 2. 下载文件列表
（每个文件的名称、大小、下载状态）

## 3. 变量说明
（压力层变量表 + 地面层变量表）

## 4. 数据统计摘要
（每个变量的均值、标准差、最大最小值、缺测率）

## 5. ZPJH 机场坐标点时间序列摘要
（各气象要素统计 + 最新24h样本）

## 6. 数据使用说明
（读取代码示例、注意事项、引用格式）
```

---

## 7. 读取数据示例

### 7.1 读取压力层温度

```python
import xarray as xr
import numpy as np

# 读取裁剪后的压力层温度
ds = xr.open_dataset(
    "era5_data/202503/processed/proc_e5.oper.an.pl.128_130_t.*.nc",
    engine="netcdf4"
)
print(ds)
# Dimensions: (time: 744, level: 5, latitude: 40, longitude: 40)
# Variables: T (temperature in K)

# 提取 ZPJH 坐标点、850hPa 温度，转换为摄氏度
t850_zpjh = ds["T"].sel(
    latitude=21.9738,
    longitude=100.7600,
    level=850,
    method="nearest"
) - 273.15

print(t850_zpjh.to_dataframe().head(24))
```

### 7.2 读取 ZPJH 时间序列 CSV

```python
import pandas as pd
import matplotlib.pyplot as plt

df = pd.read_csv(
    "era5_data/202503/zpjh_timeseries.csv",
    parse_dates=["time"]
)

# 筛选 2m 温度
df_2t = df[df["var"] == "VAR_2T"].copy()
df_2t["temp_c"] = df_2t["value"] - 273.15

# 绘制时间序列
plt.figure(figsize=(14, 4))
plt.plot(df_2t["time"], df_2t["temp_c"])
plt.title("ZPJH 2m 气温（ERA5 历史再分析）")
plt.ylabel("温度 (°C)")
plt.xlabel("时间 (UTC)")
plt.tight_layout()
plt.savefig("zpjh_t2m.png", dpi=150)
plt.show()
```

### 7.3 计算风速和风向

```python
import numpy as np

# 读取 U/V 风分量
ds_u = xr.open_dataset("era5_data/202503/processed/proc_*_131_u.*.nc")
ds_v = xr.open_dataset("era5_data/202503/processed/proc_*_132_v.*.nc")

# 850hPa 风速
u850 = ds_u["U"].sel(level=850, latitude=21.9738, longitude=100.76, method="nearest")
v850 = ds_v["V"].sel(level=850, latitude=21.9738, longitude=100.76, method="nearest")

wind_speed = np.sqrt(u850**2 + v850**2)
wind_dir   = (270 - np.degrees(np.arctan2(v850, u850))) % 360

print(f"850hPa 平均风速: {float(wind_speed.mean()):.2f} m/s")
print(f"850hPa 平均风向: {float(wind_dir.mean()):.1f}°")
```

### 7.4 批量下载多个月份

```python
# batch_download.py —— 下载2023年全年
import subprocess
from datetime import datetime, timedelta

start = datetime(2023, 1, 1)
for i in range(12):
    month = (start.replace(day=1) + timedelta(days=32 * i)).strftime("%Y%m")
    print(f"下载 {month}...")
    subprocess.run([
        "python", "era5_aws_downloader.py",
        "--month", month,
        "--mode", "key5",
        "--output", "./era5_batch"
    ])
```

---

## 8. 常见问题

### Q1：运行时报 `NoCredentialsError`

```
botocore.exceptions.NoCredentialsError
```

脚本使用匿名访问，无需凭证。检查是否正确初始化：

```python
from botocore import UNSIGNED
from botocore.config import Config
s3 = boto3.client("s3", config=Config(signature_version=UNSIGNED))
```

---

### Q2：下载速度很慢

`nsf-ncar-era5` 在 AWS `us-east-1`（美国东部）。从中国大陆访问可能受网络限制，建议：

```bash
# 使用系统代理
set HTTPS_PROXY=http://your-proxy:port
python era5_aws_downloader.py
```

或者在 Python 脚本开头添加：

```python
import os
os.environ["HTTPS_PROXY"] = "http://your-proxy:port"
```

---

### Q3：找不到某月份的文件

ERA5 延迟约 90 天，2026年6月能稳定拿到的最新月份约为 **2026年3月**。

```bash
# 先用 dry-run 确认文件是否存在
python era5_aws_downloader.py --month 202603 --dry-run
```

---

### Q4：`xarray` 读取 NetCDF 报错

```bash
# 确保安装了 netcdf4 和 scipy
conda install -c conda-forge netcdf4 scipy -y
```

---

### Q5：文件很大，磁盘空间不够

使用 `synoptic` 模式只下载四时次，文件量减少约 6 倍：

```bash
python era5_aws_downloader.py --mode synoptic
```

或者在处理时只读取需要的变量子集：

```python
# 只读温度，不读全文件
ds = xr.open_dataset("file.nc")[["T"]]
```

---

## 9. 变量完整参考

### 9.1 压力层变量（levtype=pl）

| short_name | ECMWF 参数编号 | 完整名称 | 单位 | 换算提示 |
|-----------|-------------|---------|------|---------|
| `z` | 128_129 | Geopotential | m²/s² | 除以 9.80665 → gpm |
| `t` | 128_130 | Temperature | K | 减 273.15 → °C |
| `u` | 128_131 | U component of wind | m/s | — |
| `v` | 128_132 | V component of wind | m/s | — |
| `q` | 128_133 | Specific humidity | kg/kg | × 1000 → g/kg |
| `w` | 128_135 | Vertical velocity | Pa/s | 负值=上升 |
| `vo` | 128_138 | Vorticity | s⁻¹ | — |
| `d` | 128_155 | Divergence | s⁻¹ | — |
| `r` | 128_157 | Relative humidity | % | — |

**全量37层（hPa）：**
```
1, 2, 3, 5, 7, 10, 20, 30, 50, 70,
100, 125, 150, 175, 200, 225, 250, 300, 350,
400, 450, 500, 550, 600, 650, 700, 750, 775,
800, 825, 850, 875, 900, 925, 950, 975, 1000
```

### 9.2 地面层变量（levtype=sfc）

| short_name | ECMWF 参数编号 | 完整名称 | 单位 | ATC 用途 |
|-----------|-------------|---------|------|---------|
| `10u` | 128_165 | 10m U wind | m/s | 跑道风东西分量 |
| `10v` | 128_166 | 10m V wind | m/s | 跑道风南北分量 |
| `2t` | 128_167 | 2m Temperature | K | 跑道温度、DA 计算 |
| `2d` | 128_168 | 2m Dewpoint | K | 露点、能见度估算 |
| `msl` | 128_151 | Mean sea level pressure | Pa | QNH |
| `tp` | 128_228 | Total precipitation | m | 降雨/降雪预警 |
| `tcc` | 128_164 | Total cloud cover | 0–1 | 云量、VMC/IMC |
| `tcwv` | 128_137 | Total column water vapour | kg/m² | 可降水量 |

### 9.3 ZPJH 坐标点关键数值参考

| 参数 | 典型值范围（西双版纳）| 关注阈值 |
|------|-----------------|---------|
| 2m 温度 | 15–38°C | < 5°C 结冰风险 |
| 850hPa 温度 | 5–25°C | — |
| 10m 风速 | 0–8 m/s | > 6 m/s 注意 |
| 850hPa 风速 | 2–20 m/s | > 15 m/s 低空急流 |
| 总云量 | 0.1–1.0 | > 0.8 低能见度 |
| 总降水 | 0–50 mm/h | > 10 mm/h 大雨 |
| MSLP | 1005–1020 hPa | — |

---

## 附录：数据引用格式

```
ECMWF ERA5 Reanalysis (0.25 Degree Latitude-Longitude Grid).
European Centre for Medium-Range Weather Forecasts. 2019, updated monthly.
Accessed via AWS Open Data: s3://nsf-ncar-era5. Licensed under CC-BY-4.0.
```

---

*文档版本：2026-06-02 | 对应脚本：`era5_aws_downloader.py`*