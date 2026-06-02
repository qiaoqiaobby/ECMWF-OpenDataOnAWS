---
description: 核心编码规则 — Python 风格、时间处理、并发模式、输出格式
globs: "**/*.py"
---

# 核心编码规则

## Python

- Python 3.10+，类型注解用 `X | Y` 不用 `Optional[X]`
- 不引入新的第三方依赖（requests 和 rich 之外），除非有明确理由

## 数据常量同步

三个脚本各自定义了 SOURCES、STREAMS、OPEN_DATA_PARAMS、PRESSURE_LEVELS、AIFS_MODELS。修改任一常量时，必须在所有引用它的脚本中同步更新。

## 时间

- 内部计算一律 UTC（`datetime.now(timezone.utc)`）
- 所有面向用户的时间显示必须同时给出 UTC 和北京时间（BJT = UTC+8）
- 运行时次用 `run_time_display()` 格式化，如 `20260601 18z（北京时间 06-02 02:00）`

## HTTP 探测

- 统一通过 `head_file()` 发起 HEAD 请求
- 超时 10-15s，返回 `{"ok", "status", "size_mb", "latency_ms", ...}`
- 并发用 `ThreadPoolExecutor`，max_workers 20~32

## Markdown 输出

- 输出函数命名 `md_xxx()`，返回 markdown 字符串
- 报告结构：总览 → 分产品明细 → 附录
- 文件大小显示用 `fmt_size()` 自动切换 MB/GB
- URL 构造用 `build_url()`

## 生成物

`ecmwf_aws_*.md`、`*.json`、`ecmwf_mirror_compare_*.md` 是自动生成文件，不要手动编辑。
