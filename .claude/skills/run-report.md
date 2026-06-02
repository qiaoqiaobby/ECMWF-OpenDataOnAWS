---
name: run-report
description: 运行 ECMWF 数据资产盘点报告，探测最新可用时次并生成 Markdown
triggers:
  - "运行报告"
  - "生成报告"
  - "探索数据"
  - "最新数据"
  - "run report"
---

# 运行数据报告

## 步骤

1. 运行脚本生成报告：
   ```bash
   python ecmwf_aws_explorer2md.py
   ```
   可选参数：`--date YYYYMMDD --cycle 00/06/12/18 --stream oper/enfo/wave -o filename.md`

2. 确认输出文件已生成（文件名格式：`ecmwf_aws_YYYYMMDD_HHz.md`）

3. 读取生成的 Markdown 文件，向用户展示**总览部分**（前 30 行），包括：
   - 最新可用时次（UTC + 北京时间）
   - 预报覆盖范围
   - 按产品线的文件统计
   - 一句话结论

4. 询问用户是否需要查看特定产品的详细文件清单
