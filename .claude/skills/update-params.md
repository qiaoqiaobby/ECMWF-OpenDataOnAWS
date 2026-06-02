---
name: update-params
description: 更新 ECMWF 数据参数表（新增变量、修改流配置、更新压力层），确保三个脚本同步
triggers:
  - "更新参数"
  - "新增变量"
  - "ECMWF 更新了"
  - "添加参数"
  - "update params"
---

# 更新 ECMWF 参数表

## 前置确认

向用户确认：
- 要更新哪个参数表？（`sfc` 地面层 / `pl` 压力层 / `STREAMS` 数据流 / `AIFS_MODELS` AI模型 / `SOURCES` 数据源）
- 具体修改内容（新增哪个变量、ID 是什么、名称是什么）

## 修改步骤

1. **定位常量**：在以下三个文件中找到对应的数据常量定义：
   - `ecmwf_aws_explorer.py`
   - `ecmwf_aws_explorer2md.py`
   - `ecmwf_mirror_compare.py`（仅 SOURCES / STREAMS / AIFS_MODELS）

2. **同步修改**：在所有包含该常量的文件中做相同的修改

3. **验证**：依次运行三个脚本，确认无语法错误：
   ```bash
   python ecmwf_aws_explorer2md.py --date 20260601 --cycle 18
   python ecmwf_mirror_compare.py --date 20260601 --cycle 18
   ```

4. **更新规则文件**：如果是结构性变更（如新增压力层、新 stream），同步更新 `.claude/rules/ecmwf-data.md`

## 注意

- `OPEN_DATA_PARAMS` 只在 `explorer.py` 和 `explorer2md.py` 中定义（`mirror_compare.py` 不含完整参数表）
- `STREAMS` 和 `SOURCES` 在三个文件中都有，必须全部同步
