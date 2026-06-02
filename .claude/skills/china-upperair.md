---
name: china-upperair
description: 下载 ECMWF IFS 压力层高空数据，裁剪中国区域（15-55°N, 70-140°E），提取 ZPJH 高空风温简报
triggers:
  - "高空数据"
  - "压力层"
  - "upper air"
  - "中国区"
  - "高空风温"
---

# 下载中国区高空数据

## 步骤

1. 运行脚本：
   ```bash
   python scripts/china_upperair.py
   ```
   可选参数：`--date YYYYMMDD --cycle 00/06/12/18 --steps 0,6,12,24,48 --download-only --keep-global`

2. 脚本三步流程：
   - 下载全球 GRIB2（~140 MB/步长）
   - 筛选压力层 + 裁剪中国区 → 保存 NetCDF
   - 提取 ZPJH 各层数据 → 输出高空简报

3. 确认输出：
   - NetCDF 文件：`china_pl_data/china_pl_YYYYMMDD_HHz_fXXX.nc`
   - 高空简报：`china_pl_data/zpjh_upperair_YYYYMMDD_HHz.txt`

4. 向用户展示高空简报（各层高度/温度/风向风速/湿度/垂直速度）

## 注意

- 每个步长的全球文件约 140 MB，裁剪后中国区约 10-15 MB
- 默认裁剪后删除全球文件以省空间，`--keep-global` 可保留
- 依赖：`pip install xarray cfgrib eccodes netCDF4`
