---
description: ECMWF 开放数据领域知识 — URL 模式、时次规则、IFS Cycle 变更
globs: "**/*.py"
---

# ECMWF 开放数据领域规则

## URL 模式

```
{base}/{date}/{cycle}z/{model}/0p25/{stream}/{date}{cycle}0000-{step}h-{stream}-{type}.grib2
```

- model: `ifs`（传统 IFS）或 `aifs-single` / `aifs-ens`（AI 系统）
- stream: `oper`（HRES）/ `enfo`（ENS）/ `wave`（海浪）
- type: `fc`（确定性预报）/ `ef`（集合预报）

## 运行时次

| 时次 | 类型 | IFS 步长 | Wave 步长 |
|------|------|----------|-----------|
| 00z / 12z | 主时次 | 0-144h @3h, 150-360h @6h | 0-144h @3h, 150-240h @6h |
| 06z / 18z | 辅时次 | 0-144h @3h | 0-144h @3h |

## IFS Cycle 50r1 变更（2026-05-13）

- 新增 10 hPa 压力层（共 14 层）
- 新增海浪参数：mp2, h1012-h2530, cdww
- 06/18z scda 合并入 oper，scwv 合并入 wave
- enfo type=cf 废弃，控制预报改用 oper fc

## 数据打包

压力层（pl）与地面层（sfc）数据打包在同一个 GRIB2 文件内（如 `*-oper-fc.grib2`），不按变量或层次单独分文件。

## 四家镜像

| 源 | Base URL |
|----|----------|
| AWS | `https://ecmwf-forecasts.s3.eu-central-1.amazonaws.com` |
| ECMWF | `https://data.ecmwf.int/forecasts` |
| Azure | `https://ai4edataeuwest.blob.core.windows.net/ecmwf` |
| Google | `https://storage.googleapis.com/ecmwf-opendata` |

四家镜像的文件路径结构完全相同，数据内容一致。
