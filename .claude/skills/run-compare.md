---
name: run-compare
description: 运行四家镜像对比，探测 AWS/ECMWF/Azure/Google 的数据可用性和响应速度
triggers:
  - "对比镜像"
  - "比较数据源"
  - "哪家快"
  - "mirror compare"
  - "compare sources"
---

# 运行镜像对比

## 步骤

1. 运行对比脚本：
   ```bash
   python ecmwf_mirror_compare.py
   ```
   可选参数：`--date YYYYMMDD --cycle 00/06/12/18 -o filename.md`

2. 确认输出文件已生成（文件名格式：`ecmwf_mirror_compare_YYYYMMDD_HHz.md`）

3. 读取生成的报告，向用户展示关键结论：
   - 各源汇总对比表（可用文件数、可用率、数据总量、平均延迟）
   - 选源建议（推荐哪家作为主源）
   - 是否存在差异（哪些文件只在部分镜像上可用）

4. 如有差异，展示差异分析部分
