# ECMWF-OpenDataOnAWS

ECMWF 气象开放数据发现与获取工具包 —— 实时探测四家云镜像的 IFS/AIFS 预报数据可用性，生成业务导向的数据资产报告，并支持按区域/站点提取航空气象数据。

## 项目结构

```
ECMWF-OpenDataOnAWS/
├── ecmwf_aws_explorer.py        # Rich 终端交互式探索 + JSON 导出
├── ecmwf_aws_explorer2md.py     # Markdown 数据资产盘点报告
├── ecmwf_mirror_compare.py      # 四家镜像对比测速
├── scripts/
│   ├── avmet_core.py            # 航空气象垂直产品 · 共享核心（主题/选址/取数）
│   ├── avmet_skewt.py           # T-logP / Skew-T 探空图（MetPy 版·全量参数）
│   ├── avmet_xsection.py        # 时间-气压剖面序列图（RH+温度+垂直速度+风）
│   ├── Era5 weather.py          # ERA5 历史天气逐小时回放
│   ├── zpjh_weather.py          # ZPJH 机场地面气象提取
│   └── china_upperair.py        # 中国区压力层数据下载 + ZPJH 高空简报
├── docs/
│   ├── ecmwf-opendata-vs-aws.md # 官网规格 vs AWS 实测对比
│   ├── zpjh-aviation-weather.md # ZPJH 航空气象实战指南
│   └── skew-t-reading-guide.md  # Skew-T log-P 探空图 中文读图指南
└── .claude/                     # Claude Code 配置
```

## 脚本速查

| 脚本 | 用途 | 运行 |
|------|------|------|
| `ecmwf_aws_explorer.py` | Rich 终端探索 | `python ecmwf_aws_explorer.py` |
| `ecmwf_aws_explorer2md.py` | Markdown 数据盘点报告 | `python ecmwf_aws_explorer2md.py` |
| `ecmwf_mirror_compare.py` | 镜像对比测速 | `python ecmwf_mirror_compare.py` |
| `scripts/avmet_xsection.py` | 时间-气压剖面图 | `cd scripts && python avmet_xsection.py --location ZULZ --hours 72` |
| `scripts/avmet_skewt.py` | T-logP 探空图 | `cd scripts && python avmet_skewt.py --location ZUUU --hour 0` |
| `scripts/Era5 weather.py` | ERA5 逐小时天气 | `python "scripts/Era5 weather.py" --location 成都` |
| `scripts/zpjh_weather.py` | ZPJH 地面气象 | `python scripts/zpjh_weather.py` |
| `scripts/china_upperair.py` | 中国区高空数据 | `python scripts/china_upperair.py` |

avmet 参数：`--location ICAO/城市名/lat,lon --date YYYY-MM-DD --save --no-show`
根目录通用参数：`--date YYYYMMDD --cycle 00/06/12/18 -o output.md`

## 依赖

```bash
# 核心依赖（根目录 3 个脚本）
pip install requests             # 必需
pip install rich                 # 可选，仅 explorer.py

# avmet 航空气象垂直产品（scripts/avmet_*.py）
pip install numpy matplotlib     # 剖面图最小依赖
pip install metpy                # 探空图额外需要（带入 pint/scipy/pandas）

# GRIB2 数据提取脚本（scripts/zpjh_weather.py, china_upperair.py）
pip install xarray cfgrib netCDF4
# eccodes（GRIB2 解码器）建议用 conda：
conda install -c conda-forge eccodes
```

## 核心数据常量

根目录三个脚本共享以下数据结构（各自独立定义，修改时需全部同步）：

| 常量 | 含义 | 出现位置 |
|------|------|---------|
| `SOURCES` | 四家镜像 base URL | 全部 5 个脚本 |
| `STREAMS` | IFS 数据流（oper/enfo/wave） | 根目录 3 个 |
| `OPEN_DATA_PARAMS` | 开放子集参数表（sfc + pl） | explorer.py, explorer2md.py |
| `PRESSURE_LEVELS` | 14 个压力层（hPa） | explorer.py, explorer2md.py, china_upperair.py |
| `AIFS_MODELS` | AI 预报系统配置 | 根目录 3 个 |

scripts/ 下的脚本使用简化版常量（仅 AWS_BASE + 步长列表）。

## 编码约定

- **时间**: 内部统一 UTC，显示同时给出北京时间（BJT = UTC+8）
- **文件大小**: `fmt_size()` 自动切换 MB/GB
- **URL 构造**: `build_url()` 函数
- **HTTP 探测**: `head_file()` 函数，超时 10-15s
- **并发**: `ThreadPoolExecutor`，max_workers 20~32
- **Markdown 输出**: `md_xxx()` 返回字符串
- **报告结构**: 总览 → 分产品明细 → 附录
- **扩展依赖**: 用 `try/except ImportError` 保护，缺失时给出安装提示

## 输出与数据文件

以下均为生成物，已在 `.gitignore` 中排除：
- `ecmwf_aws_*.md` / `*.json` / `ecmwf_mirror_compare_*.md` — 报告
- `*_skewt_*.png` / `*_xsection_*.png` / `era5_*.png` — avmet/ERA5 出图
- `zpjh_data/` — ZPJH GRIB2 下载缓存
- `china_pl_data/` — 中国区数据下载缓存

## ZPJH 机场

ICAO: ZPJH | 坐标: N21.97° E100.76° | 海拔: 523m | 最近网格点: 22.00°N, 100.75°E
