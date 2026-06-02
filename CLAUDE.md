# ECMWF-OpenDataOnAWS

ECMWF 气象开放数据发现工具包 —— 实时探测 AWS / ECMWF / Azure / Google 四家镜像上的 IFS 预报数据，输出可执行的数据资产盘点报告。

## 脚本

| 脚本 | 用途 | 运行 |
|------|------|------|
| `ecmwf_aws_explorer.py` | Rich 终端输出，交互式探索 | `python ecmwf_aws_explorer.py` |
| `ecmwf_aws_explorer2md.py` | 生成业务导向 Markdown 报告（总-分结构） | `python ecmwf_aws_explorer2md.py` |
| `ecmwf_mirror_compare.py` | 四家镜像可用性 + 延迟对比 | `python ecmwf_mirror_compare.py` |

通用参数：`--date YYYYMMDD --cycle 00/06/12/18 -o output.md`

## 依赖

```bash
pip install requests rich   # rich 仅 explorer.py 需要，其余两个只需 requests
```

## 核心数据常量

三个脚本共享以下数据结构（各自独立定义，修改时需同步）：

| 常量 | 含义 |
|------|------|
| `SOURCES` | 四家镜像的 base URL |
| `STREAMS` | IFS 数据流配置（oper/enfo/wave） |
| `OPEN_DATA_PARAMS` | 开放子集参数表（sfc 地面 + pl 压力层） |
| `PRESSURE_LEVELS` | 14 个压力层（hPa） |
| `AIFS_MODELS` | AI 预报系统配置（aifs-single/aifs-ens） |

## 编码约定

- **时间**: 内部统一 UTC，显示时同时给出北京时间（BJT = UTC+8）
- **文件大小**: 用 `fmt_size()` 自动切换 MB/GB
- **URL 构造**: 统一走 `build_url()` 函数
- **HTTP 探测**: 统一走 `head_file()` 函数，超时 10-15s
- **并发**: `ThreadPoolExecutor`，max_workers 20~32
- **Markdown 输出**: 函数命名 `md_xxx()`，返回字符串，最终 `"\n".join(sections)`
- **报告结构**: 总览 → 分产品明细 → 附录

## 输出文件

`ecmwf_aws_*.md`、`ecmwf_aws_*.json`、`ecmwf_mirror_compare_*.md` 是自动生成物，已在 `.gitignore` 中排除。
