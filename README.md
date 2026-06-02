<p align="center">
  <h1 align="center">🌍 ECMWF-OpenDataOnAWS</h1>
  <p align="center">
    <strong>ECMWF 气象开放数据发现工具包</strong><br>
    <em>Real-time discovery toolkit for ECMWF Open Data across cloud mirrors</em>
  </p>
  <p align="center">
    <img src="https://img.shields.io/badge/Python-3.10%2B-3776AB?style=flat-square&logo=python&logoColor=white" alt="Python 3.10+">
    <img src="https://img.shields.io/badge/ECMWF-Open%20Data-00599C?style=flat-square" alt="ECMWF Open Data">
    <img src="https://img.shields.io/badge/IFS-Cycle%2050r1-orange?style=flat-square" alt="IFS Cycle 50r1">
    <img src="https://img.shields.io/badge/Data-GRIB2-green?style=flat-square" alt="GRIB2">
    <img src="https://img.shields.io/badge/License-MIT-blue?style=flat-square" alt="MIT License">
  </p>
</p>

---

> **一句话说清**：自动探测 ECMWF 全球气象预报数据在 AWS / ECMWF / Azure / Google Cloud 四家镜像上的实时可用性，生成可直接执行的数据获取清单。

**三大核心能力**：

- 📊 **数据资产盘点** — 探测最新可用时次，输出业务导向的 Markdown 报告（产品说明 + 下载地址 + wget 命令）
- ⚡ **镜像对比测速** — 并发探测四家云镜像的可用性与响应延迟，一键得出"该用哪家"
- 🔍 **参数速查** — IFS 压力层 9 变量 × 14 层 + 地面层 34 变量 + 海浪 13 参数，完整索引

---

## 📋 目录

- [效果预览](#-效果预览)
- [快速开始](#-快速开始)
- [脚本详解](#-脚本详解)
  - [数据资产盘点报告](#1-数据资产盘点报告)
  - [四家镜像对比](#2-四家镜像对比)
  - [Rich 终端探索](#3-rich-终端探索)
- [数据源说明](#-数据源说明)
- [数据产品速查](#-数据产品速查)
- [项目架构](#-项目架构)
- [FAQ](#-faq)
- [License](#-license)

---

## 🖼 效果预览

### 数据资产盘点报告

```
# ECMWF 开放数据 — 最新可用数据报告

> 运行时次: 20260601 18z（北京时间 06-02 02:00） | 数据新鲜度: 8 小时前

## 总览
| 指标                   | 值                                          |
|------------------------|---------------------------------------------|
| 最新可用时次            | 20260601 18z（北京时间 06-02 02:00）          |
| 预报有效期              | 2026-06-01 18:00 UTC → 2026-06-11 18:00 UTC |
| 可用文件总数            | 64 个                                        |
| 总数据量                | 128.7 GB                                     |
```

### 镜像对比报告

```
| 数据源      | 可用文件 | 可用率 | 数据总量  | 平均延迟  |
|-------------|----------|--------|-----------|-----------|
| AWS S3      | 35/40    | 88%    | 64.1 GB   | 1416 ms   |
| ECMWF 官方  | 35/40    | 88%    | 64.1 GB   | 1949 ms   |
| Azure       | 0/40     | 0%     | —         | —         |
| Google      | 0/40     | 0%     | —         | —         |

> 推荐 AWS 作为主数据源 —— 数据最全，响应最快。
```

---

## 🚀 快速开始

### 1. 安装依赖

```bash
pip install requests        # 必需（仅此一个）
pip install rich             # 可选（仅终端版需要）
```

### 2. 运行

```bash
# 数据资产盘点 → 生成 Markdown 报告
python ecmwf_aws_explorer2md.py

# 四家镜像对比 → 谁最快？谁最全？
python ecmwf_mirror_compare.py

# Rich 终端交互式探索
python ecmwf_aws_explorer.py
```

### 3. 查看报告

输出文件自动命名为 `ecmwf_aws_YYYYMMDD_HHz.md`，用 VS Code 或任何 Markdown 阅读器打开即可。

```bash
# 示例输出文件
ecmwf_aws_20260601_18z.md
ecmwf_mirror_compare_20260601_18z.md
```

---

## 📖 脚本详解

### 1. 数据资产盘点报告

> `ecmwf_aws_explorer2md.py` — 核心脚本，回答"现在能拿到什么数据"

**用途**：自动探测最新可用运行时次，按产品分类列出所有可用文件及下载地址，生成可直接执行的数据获取清单。

**CLI 参数**：

| 参数 | 说明 | 默认值 |
|------|------|--------|
| `--date` | 指定日期 `YYYYMMDD` | 自动探测最新 |
| `--cycle` | 指定时次 `00/06/12/18` | 自动探测 |
| `--source` | 数据源 `aws/ecmwf/azure/google` | `aws` |
| `--stream` | 只看指定流 `oper/enfo/wave` | 全部 |
| `-o` | 输出文件名 | 自动命名 |

**输出报告结构**：

```
📄 报告
├── 总览 ─────────────── 30 秒读完核心数据
├── 1. HRES 确定性预报 ── 文件清单 + wget 命令
├── 2. ENS 集合概率预报 ── 文件清单 + wget 命令
├── 3. Wave 海浪预报 ──── 文件清单 + wget 命令
├── 4. AIFS AI 预报 ───── 文件清单 + wget 命令
├── 附录 A: 参数速查表 ── 压力层 + 地面层
└── 附录 B: 镜像地址 ─── 四家云服务商
```

**使用示例**：

```bash
# 自动探测最新数据
python ecmwf_aws_explorer2md.py

# 指定特定时次
python ecmwf_aws_explorer2md.py --date 20260602 --cycle 00

# 只看 HRES 确定性预报
python ecmwf_aws_explorer2md.py --stream oper

# 自定义输出文件名
python ecmwf_aws_explorer2md.py -o 今日数据.md
```

---

### 2. 四家镜像对比

> `ecmwf_mirror_compare.py` — 回答"该从哪家下载"

**用途**：并发向 AWS / ECMWF / Azure / Google Cloud 四家镜像发送 HEAD 请求，对比数据可用性和响应延迟，推荐最优数据源。

**CLI 参数**：

| 参数 | 说明 | 默认值 |
|------|------|--------|
| `--date` | 指定日期 `YYYYMMDD` | 自动探测最新 |
| `--cycle` | 指定时次 `00/06/12/18` | 自动探测 |
| `-o` | 输出文件名 | 自动命名 |

**输出报告结构**：

```
📄 对比报告
├── 总览 ─────────── 四家镜像可用率 + 延迟对比
├── 选源建议 ─────── 推荐哪家？为什么？
├── 逐文件对比 ───── 每个文件在四家的 ✓/✗ + 延迟
└── 差异分析 ─────── 哪些文件只在部分镜像上可用
```

**探测范围**：

| 产品 | 探测步长 |
|------|----------|
| HRES (oper) | f000, f003, f006, f012, f024, f048, f072, f096, f120, f144, f168, f240, f360 |
| ENS (enfo) | 同上 |
| Wave | 同上 |
| AIFS-single | f000, f024, f120, f240, f360 |
| AIFS-ens | f000, f024, f120, f240, f360 |

---

### 3. Rich 终端探索

> `ecmwf_aws_explorer.py` — 交互式终端查看，附带 JSON 导出

**用途**：在终端中以 Rich 表格和面板格式展示数据，适合快速浏览。支持导出 JSON 快照。

**额外依赖**：`pip install rich`（无 Rich 时自动降级为纯文本输出）

**CLI 参数**：

| 参数 | 说明 | 默认值 |
|------|------|--------|
| `--date` | 指定日期 `YYYYMMDD` | 自动探测 |
| `--cycle` | 指定时次 | 自动探测 |
| `--source` | 数据源 | `aws` |
| `--stream` | 只看指定流 | 全部 |
| `--no-json` | 不导出 JSON | 默认导出 |

---

## 🌐 数据源说明

### 四家镜像

ECMWF 开放数据同时托管在四家云服务商，**文件路径和内容完全一致**：

| 镜像 | 地域 | Base URL |
|------|------|----------|
| **AWS S3** | 欧洲 法兰克福 | `https://ecmwf-forecasts.s3.eu-central-1.amazonaws.com` |
| **ECMWF 官方** | 欧洲 ECMWF | `https://data.ecmwf.int/forecasts` |
| **Azure Blob** | 欧洲 西欧 | `https://ai4edataeuwest.blob.core.windows.net/ecmwf` |
| **Google Cloud** | 全球 | `https://storage.googleapis.com/ecmwf-opendata` |

### URL 模式

```
{base}/{date}/{cycle}z/{model}/0p25/{stream}/{date}{cycle}0000-{step}h-{stream}-{type}.grib2
```

**示例**：

```
https://ecmwf-forecasts.s3.eu-central-1.amazonaws.com
  /20260601/18z/ifs/0p25/oper/20260601180000-24h-oper-fc.grib2
   ~~~~~~~~ ~~~  ~~~ ~~~~ ~~~~  ~~~~~~~~~~~~~~~~~~~~~
   日期     时次 模型 分辨率 流    文件名（日期+时次+步长+流+类型）
```

### 运行时次

| 时次 | 类型 | IFS 预报范围 | Wave 预报范围 |
|------|------|-------------|--------------|
| **00z** / **12z** | 主时次 | 0–144h @3h + 150–360h @6h | 0–144h @3h + 150–240h @6h |
| **06z** / **18z** | 辅时次 | 0–144h @3h | 0–144h @3h |

> 北京时间换算：00z = 08:00 BJT, 06z = 14:00 BJT, 12z = 20:00 BJT, 18z = 02:00 BJT（次日）

### IFS Cycle 50r1 更新（2026-05-13 起）

- ✅ 新增 **10 hPa** 压力层（共 14 层）
- ✅ 新增 7 个海浪参数（频段波高 + 拖曳系数）
- ✅ 06/18z `scda` 合并入 `oper`，`scwv` 合并入 `wave`
- ✅ ENS `type=cf` 废弃，控制预报改用 `oper fc`

---

## 📊 数据产品速查

### IFS 数据流

| Stream | 产品名 | 成员数 | Type | 用途 |
|--------|--------|--------|------|------|
| `oper` | HRES 高分辨率确定性预报 | 1 | `fc` | 天气预报、航空气象、电力调度 |
| `enfo` | ENS 集合概率预报 | 51 (1+50) | `ef` | 风险决策、极端天气概率预警 |
| `wave` | Wave 海浪预报 | 1 | `fc` | 航运安全、海洋工程、海上风电 |

### AIFS AI 预报

| 模型 | 描述 | 步长 | 特点 |
|------|------|------|------|
| `aifs-single` | 单模型确定性预报 0.25° | 0–360h @6h | AI 驱动，全参数开放 |
| `aifs-ens` | 集合预报 50 成员 0.25° | 0–360h @6h | AI 集合，全参数开放 |

### 气象参数表

<details>
<summary><strong>🔽 压力层参数（levtype=pl）— 9 变量 × 14 层 = 126 格点场/步长</strong></summary>

**压力层（hPa）**：1000, 925, 850, 700, 600, 500, 400, 300, 250, 200, 150, 100, 50, 10

| short_name | ECMWF ID | 名称 | 单位 | 航空用途 |
|------------|----------|------|------|----------|
| `gh` | 156 | Geopotential height | gpm | 飞行高度层基准 |
| `t` | 130 | Temperature | K | 各层温度/积冰 |
| `u` | 131 | U component of wind | m/s | 高空风/颠簸 |
| `v` | 132 | V component of wind | m/s | 高空风/颠簸 |
| `q` | 133 | Specific humidity | kg/kg | 积冰判断 |
| `r` | 157 | Relative humidity | % | 云层/结冰 |
| `w` | 135 | Vertical velocity | Pa/s | 上升/下沉气流 |
| `vo` | 138 | Vorticity (relative) | s⁻¹ | 气旋识别 |
| `d` | 155 | Divergence | s⁻¹ | 辐散辐合 |

> ⚠️ 压力层与地面层数据打包在同一个 GRIB2 文件内（`*-oper-fc.grib2`），不按变量或层次分文件。

</details>

<details>
<summary><strong>🔽 地面层参数（levtype=sfc/sol）— 34 变量</strong></summary>

| short_name | ID | 名称 | 备注 |
|------------|----|------|------|
| `10u` | 165 | 10m U wind component | |
| `10v` | 166 | 10m V wind component | |
| `100u` | 228246 | 100m U wind component | |
| `100v` | 228247 | 100m V wind component | |
| `2t` | 167 | 2m temperature | |
| `2d` | 168 | 2m dewpoint temperature | |
| `msl` | 151 | Mean sea level pressure | |
| `sp` | 134 | Surface pressure | |
| `tp` | 228 | Total precipitation | |
| `tcc` | 164 | Total cloud cover | |
| `sf` | 144 | Snowfall water equivalent | |
| `sd` | 141 | Snow depth water equivalent | |
| `tcwv` | 137 | Total column water vapour | |
| `tcw` | 136 | Total column water | |
| `ro` | 205 | Runoff | |
| `mucape` | 228235 | Most-unstable CAPE | |
| `skt` | 235 | Skin temperature | |
| `10fg` | 49/228028 | Max 10m wind gust (3h/6h) | |
| `mn2t3` | 228027 | Min 2m temp last 3h | |
| `mx2t3` | 228026 | Max 2m temp last 3h | |
| `mn2t6` | 228019 | Min 2m temp last 6h | |
| `mx2t6` | 228018 | Max 2m temp last 6h | |
| `fdir` | 228021 | Direct solar radiation (3h) | |
| `ssrd` | 169 | Surface solar radiation downwards | |
| `strd` | 175 | Surface thermal radiation downwards | |
| `slhf` | 147 | Surface latent heat flux | |
| `sshf` | 146 | Surface sensible heat flux | |
| `e` | 182 | Evaporation | |
| `pev` | 228251 | Potential evaporation | |
| `asn` | 32 | Snow albedo | |
| `z` | 129 | Geopotential | step=0 静态场 |
| `lsm` | 172 | Land-sea mask | |
| `vsw` | 260199 | Volumetric soil water (layers 1-4) | levtype=sol |
| `sot` | 260360 | Soil temperature (layers 1-4) | levtype=sol |

</details>

<details>
<summary><strong>🔽 海浪参数（stream=wave）— 13 变量</strong></summary>

| short_name | ID | 名称 | 备注 |
|------------|----|------|------|
| `swh` | 140229 | Significant wave height | |
| `mwd` | 140230 | Mean wave direction | |
| `mwp` | 140232 | Mean wave period | |
| `pp1d` | 140231 | Peak wave period | |
| `wmb` | 140219 | Model bathymetry | |
| `mp2` | 140221 | Mean zero-crossing wave period | 50r1 新增 |
| `h1012` | 140114 | Sig wave height 10-12s | 50r1 新增 |
| `h1214` | 140115 | Sig wave height 12-14s | 50r1 新增 |
| `h1417` | 140116 | Sig wave height 14-17s | 50r1 新增 |
| `h1721` | 140117 | Sig wave height 17-21s | 50r1 新增 |
| `h2125` | 140118 | Sig wave height 21-25s | 50r1 新增 |
| `h2530` | 140119 | Sig wave height 25-30s | 50r1 新增 |
| `cdww` | 140233 | Coefficient of drag with waves | 50r1 新增 |

</details>

---

## 🏗 项目架构

```
ECMWF-OpenDataOnAWS/
│
├── ecmwf_aws_explorer.py        # 🖥  Rich 终端交互探索 + JSON 导出
├── ecmwf_aws_explorer2md.py     # 📄 业务导向 Markdown 报告（主力脚本）
├── ecmwf_mirror_compare.py      # ⚡ 四家镜像对比测速
│
├── CLAUDE.md                    # 🤖 Claude Code 项目文档
├── README.md                    # 📖 本文件
├── .gitignore                   # 🚫 排除生成物
│
└── .claude/                     # ⚙️ Claude Code 配置
    ├── settings.json            #    权限白名单
    ├── rules/
    │   ├── core.md              #    编码规则
    │   └── ecmwf-data.md        #    ECMWF 领域知识
    └── skills/
        ├── run-report.md        #    运行报告生成
        ├── run-compare.md       #    运行镜像对比
        └── update-params.md     #    更新参数表
```

### 核心流程

```
┌─────────────────────────────────────────────────────────┐
│                     用户运行脚本                          │
└────────────────────────┬────────────────────────────────┘
                         │
                         ▼
              ┌─────────────────────┐
              │  find_latest_run()  │  向前探测 72h 找最新时次
              └──────────┬──────────┘
                         │
                         ▼
              ┌─────────────────────┐
              │  build_probe_tasks  │  生成探测任务列表
              └──────────┬──────────┘
                         │
                         ▼
         ┌───────────────────────────────┐
         │   ThreadPoolExecutor (20~32)  │  并发 HEAD 请求
         │                               │
         │   head_file(url) ──→ {        │
         │     ok, status, size_mb,      │
         │     latency_ms, last_modified │
         │   }                           │
         └───────────────┬───────────────┘
                         │
                         ▼
              ┌─────────────────────┐
              │  md_xxx() 函数组装   │  总览 → 分产品 → 附录
              └──────────┬──────────┘
                         │
                         ▼
              ┌─────────────────────┐
              │  写入 .md 文件       │  ecmwf_aws_YYYYMMDD_HHz.md
              └─────────────────────┘
```

---

## ❓ FAQ

**Q: 需要 AWS 账号或 API Key 吗？**

不需要。ECMWF 开放数据是**完全公开**的，通过 HTTP GET/HEAD 直接访问，无需认证。

**Q: Azure 和 Google 的数据为什么显示不可用？**

Azure 返回 HTTP 409、Google 返回 404，可能是镜像路径结构变更或暂停同步。建议以 AWS 和 ECMWF 官方为主数据源。

**Q: 一次完整探测要多久？**

取决于网络延迟。从中国大陆访问 AWS 法兰克福，通常 30-60 秒完成 60-100 个文件的探测（并发 20 线程）。

**Q: 能下载实际的 GRIB2 数据吗？**

本工具只做**发现和编目**（HEAD 请求），不下载数据本身。报告中提供了 `wget` 命令，复制即可下载。

**Q: 如何适配 ECMWF 的接口更新？**

修改脚本中的数据常量（`SOURCES`、`STREAMS`、`OPEN_DATA_PARAMS`），或使用 Claude Code 的 `update-params` skill 自动同步三个文件。

---

## 📜 License

MIT License — 自由使用、修改和分发。

## 🙏 致谢

- [ECMWF](https://www.ecmwf.int/) — 全球领先的中期天气预报中心，开放数据惠及全球
- [ECMWF Open Data](https://www.ecmwf.int/en/forecasts/datasets/open-data) — IFS/AIFS 开放数据集文档
- [AWS Open Data](https://registry.opendata.aws/ecmwf-forecasts/) — ECMWF 数据 AWS 镜像

---

<p align="center">
  <em>Built with ❤️ for the meteorological community</em>
</p>
