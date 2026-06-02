---
description: 核心编码规则 — Python 风格、时间处理、并发模式、依赖管理
globs: "**/*.py"
---

# 核心编码规则

## Python

- Python 3.10+，类型注解用 `X | Y` 不用 `Optional[X]`
- 根目录脚本仅依赖 `requests`（+ 可选 `rich`），不引入新第三方库
- scripts/ 脚本可使用扩展依赖（xarray, cfgrib, eccodes），但必须用 `try/except ImportError` 保护并给出安装提示

## 数据常量同步

根目录三个脚本各自定义了 SOURCES、STREAMS、OPEN_DATA_PARAMS、PRESSURE_LEVELS、AIFS_MODELS。修改任一常量时，必须在所有引用它的脚本中同步更新。scripts/ 下的脚本使用简化版常量（AWS_BASE 等），也需保持一致。

## 时间

- 内部计算一律 UTC（`datetime.now(timezone.utc)`）
- 所有面向用户的时间显示必须同时给出 UTC 和北京时间（BJT = UTC+8）
- 运行时次用 `run_time_display()` 格式化

## HTTP 探测与下载

- 探测：`head_file()` HEAD 请求，超时 10-15s
- 下载：`download_file()` GET + stream，超时 300-600s，显示进度
- 并发探测：`ThreadPoolExecutor`，max_workers 20~32
- Windows 终端避免使用 Unicode 特殊字符（✓✗ 等），用 ASCII 替代（OK / FAIL）

## Markdown 输出

- 函数命名 `md_xxx()`，返回 markdown 字符串
- 报告结构：总览 → 分产品明细 → 附录
- 文件大小用 `fmt_size()` 自动切换 MB/GB
- URL 构造用 `build_url()`

## 工具函数复用

scripts/ 下的脚本应复用以下模式（独立实现，保持签名一致）：
- `head_file(url) → dict` — HTTP 探测
- `build_url(date_str, cycle_str, step) → str` — URL 构造
- `find_latest_run() → tuple[str, str] | None` — 最新时次探测
- `download_file(url, dest) → bool` — 文件下载
- `wind_dir_speed(u, v) → tuple[int, int]` — UV 转风向风速

## 生成物

以下文件/目录是自动生成的，不要手动编辑也不要提交到 Git：
- `ecmwf_aws_*.md`、`*.json`、`ecmwf_mirror_compare_*.md`
- `zpjh_data/`、`china_pl_data/`
