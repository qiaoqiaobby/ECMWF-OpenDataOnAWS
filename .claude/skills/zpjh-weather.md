---
name: zpjh-weather
description: 获取 ZPJH 西双版纳机场的 ECMWF 地面气象数据，下载 GRIB2 并提取航空气象简报
triggers:
  - "ZPJH"
  - "西双版纳"
  - "机场气象"
  - "航空气象"
  - "zpjh weather"
---

# 获取 ZPJH 航空气象数据

## 步骤

1. 运行脚本：
   ```bash
   python scripts/zpjh_weather.py
   ```
   可选参数：`--date YYYYMMDD --cycle 00/06/12/18 --steps 0,6,12,24,48 --download-only`

2. 若只需下载不解析（无 cfgrib 环境），使用 `--download-only`

3. 确认输出：
   - GRIB2 文件保存在 `zpjh_data/`
   - 航空气象简报保存在 `zpjh_data/zpjh_YYYYMMDD_HHz.txt`

4. 向用户展示简报内容（风向/风速/温度/露点/气压/降水/云量）

## 注意

- 需要扩展依赖：`pip install xarray cfgrib eccodes`
- Windows 建议：`conda install -c conda-forge eccodes cfgrib xarray`
- ZPJH 最近网格点：22.00°N, 100.75°E（距机场 ~4km）
