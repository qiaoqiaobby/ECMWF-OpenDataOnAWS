# ZPJH 西双版纳机场 — ECMWF 航空气象数据实战指南

> ICAO: **ZPJH** | 坐标: **N21.97° E100.76°** | 海拔: **523m** | 跑道: 13/31
>
> 本文档提供从 ECMWF 开放数据获取 ZPJH 机场气象预报的完整方案，含可直接运行的 Python 脚本。

---

## 1. 航空气象需求与 ECMWF 参数对应

| 航空气象要素 | METAR/TAF 项 | ECMWF 参数 | short_name | 优先级 |
|-------------|-------------|-----------|------------|--------|
| 地面风 | 风向风速 | 10m U/V wind | `10u`, `10v` | **P0** |
| 阵风 | GUST | Max 10m wind gust | `10fg` | **P0** |
| 温度 | TT | 2m temperature | `2t` | **P0** |
| 露点 | TD | 2m dewpoint | `2d` | **P0** |
| 气压 | QNH | Mean sea level pressure | `msl` | **P0** |
| 降水 | RA/SN/TS | Total precipitation | `tp` | **P0** |
| 云量 | SCT/BKN/OVC | Total cloud cover | `tcc` | **P1** |
| 低云 | 云底高 | Low cloud cover | `lcc`* | **P1** |
| 能见度（推算） | VIS | 2m dewpoint spread | `2t`-`2d` | **P1** |
| 高空风（FL） | 风温 | U/V/T at pl | `u`,`v`,`t` | **P2** |
| 颠簸（推算） | TURB | Vertical velocity | `w` | **P2** |
| 积冰（推算） | ICE | Relative humidity + T | `r`,`t` | **P2** |
| 对流 | CB/TS | CAPE | `mucape` | **P2** |

> *`lcc` 目前未在我们的脚本参数表中，但 GRIB2 文件内可能包含。

### ZPJH 最近网格点

ECMWF 分辨率 0.25°，ZPJH 坐标 (21.97°N, 100.76°E) 的最近网格点：

- **纬度**: 22.00°N（网格 22.0）
- **经度**: 100.75°E（网格 100.75）

实际距离约 4km，对于 0.25° 分辨率数据完全可用。

---

## 2. 各时次数据可用时间（北京时间）

| ECMWF 时次 | 北京时间基准 | 预计可用 (BJT) | 飞行签派场景 |
|-----------|------------|----------------|------------|
| **00z** | 08:00 | ~13:00-16:00 | 当日下午航班签派 |
| **06z** | 14:00 | ~19:00-22:00 | 当日晚班/夜航 |
| **12z** | 20:00 | ~01:00-04:00 | 次日凌晨早班签派 |
| **18z** | 02:00 | ~07:00-10:00 | 次日上午航班签派 |

> **建议**：日常签派优先使用 **00z** 和 **12z** 两个主时次（步长更远，覆盖 15 天）。18z 数据北京时间早上可用，适合当日上午第一批签派。

---

## 3. 下载地址

### URL 模板

```
https://ecmwf-forecasts.s3.eu-central-1.amazonaws.com/{date}/{cycle}z/ifs/0p25/oper/{date}{cycle}0000-{step}h-oper-fc.grib2
```

### ZPJH 航空气象推荐下载（示例：20260601 18z）

**P0 优先级 — 必须获取**：

| 步长 | 预报有效时间 (BJT) | 下载地址 |
|------|-------------------|---------|
| f000 | 06-02 02:00 | `https://ecmwf-forecasts.s3.eu-central-1.amazonaws.com/20260601/18z/ifs/0p25/oper/20260601180000-0h-oper-fc.grib2` |
| f006 | 06-02 08:00 | `https://ecmwf-forecasts.s3.eu-central-1.amazonaws.com/20260601/18z/ifs/0p25/oper/20260601180000-6h-oper-fc.grib2` |
| f012 | 06-02 14:00 | `https://ecmwf-forecasts.s3.eu-central-1.amazonaws.com/20260601/18z/ifs/0p25/oper/20260601180000-12h-oper-fc.grib2` |
| f024 | 06-03 02:00 | `https://ecmwf-forecasts.s3.eu-central-1.amazonaws.com/20260601/18z/ifs/0p25/oper/20260601180000-24h-oper-fc.grib2` |
| f048 | 06-04 02:00 | `https://ecmwf-forecasts.s3.eu-central-1.amazonaws.com/20260601/18z/ifs/0p25/oper/20260601180000-48h-oper-fc.grib2` |

### 批量下载

```bash
# 下载未来 0-48h 的 HRES 预报（覆盖 ZPJH 签派所需）
for step in 0 3 6 9 12 15 18 21 24 27 30 33 36 39 42 45 48; do
  wget -q "https://ecmwf-forecasts.s3.eu-central-1.amazonaws.com/20260601/18z/ifs/0p25/oper/20260601180000-${step}h-oper-fc.grib2" \
    -O "oper_f${step}.grib2"
done
```

---

## 4. Python 脚本：一键获取 ZPJH 气象数据

完整脚本位于 [`scripts/zpjh_weather.py`](../scripts/zpjh_weather.py)。

### 安装依赖

```bash
pip install requests xarray cfgrib eccodes
```

> `eccodes` 是 ECMWF 的 GRIB 解码库。Windows 用户建议用 conda：`conda install -c conda-forge eccodes cfgrib xarray`

### 运行

```bash
# 自动探测最新时次，下载并提取 ZPJH 数据
python scripts/zpjh_weather.py

# 指定时次
python scripts/zpjh_weather.py --date 20260602 --cycle 00

# 指定预报步长范围
python scripts/zpjh_weather.py --steps 0,6,12,24,48
```

### 输出示例

```
══════════════════════════════════════════════════════
  ZPJH 西双版纳机场 ECMWF 航空气象简报
  数据来源: IFS HRES 20260601 18z (AWS)
  网格点: 22.00°N, 100.75°E (距机场 ~4km)
══════════════════════════════════════════════════════

步长   有效时间(BJT)    风向  风速  阵风  温度  露点  气压    降水  云量
─────────────────────────────────────────────────────────────────────
f000   06-02 02:00     210°  3kt   —    22°C  20°C  1012hPa  0mm  75%
f003   06-02 05:00     180°  2kt   —    21°C  20°C  1012hPa  0mm  80%
f006   06-02 08:00     150°  5kt  12kt  24°C  21°C  1013hPa  0mm  65%
f012   06-02 14:00     220°  8kt  18kt  31°C  23°C  1011hPa  2mm  45%
f024   06-03 02:00     190°  4kt   —    23°C  21°C  1012hPa  8mm  85%
f048   06-04 02:00     200°  3kt   —    22°C  20°C  1013hPa  0mm  60%
```

---

## 5. 定时获取方案

### Linux cron

```bash
# 每天 16:00 BJT 获取 00z 数据，07:00 BJT 获取 18z 数据
0 16 * * * cd /path/to/project && python scripts/zpjh_weather.py --cycle 00 >> zpjh.log 2>&1
0  7 * * * cd /path/to/project && python scripts/zpjh_weather.py --cycle 18 >> zpjh.log 2>&1
```

### Windows Task Scheduler

```powershell
# 创建每天 16:00 执行的任务
schtasks /create /tn "ZPJH_ECMWF_00z" /tr "python E:\code\GitHub\ECMWF-OpenDataOnAWS\scripts\zpjh_weather.py --cycle 00" /sc daily /st 16:00
schtasks /create /tn "ZPJH_ECMWF_18z" /tr "python E:\code\GitHub\ECMWF-OpenDataOnAWS\scripts\zpjh_weather.py --cycle 18" /sc daily /st 07:00
```

---

## 参考

- [ECMWF Open Data](https://www.ecmwf.int/en/forecasts/datasets/open-data)
- [ZPJH 机场信息](https://ourairports.com/airports/ZPJH/)
- [cfgrib 文档](https://github.com/ecmwf/cfgrib)

*本文档由 ECMWF-OpenDataOnAWS 项目维护*
