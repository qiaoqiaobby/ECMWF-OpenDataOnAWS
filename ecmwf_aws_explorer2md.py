"""
ecmwf_aws_explorer2md.py
========================
实时探索 ECMWF AWS S3 bucket 中的文件结构与可用数据集，
输出业务导向的 Markdown 数据资产盘点报告（总-分结构）。

运行环境: Python 3.10+
安装依赖: pip install requests

用法:
    python ecmwf_aws_explorer2md.py                          # 自动探测最新时次
    python ecmwf_aws_explorer2md.py --date 20260602 --cycle 00
    python ecmwf_aws_explorer2md.py --stream oper            # 只看 HRES
    python ecmwf_aws_explorer2md.py -o report.md             # 指定输出文件名
"""

import requests
import sys
import argparse
from datetime import datetime, timedelta, timezone
from concurrent.futures import ThreadPoolExecutor, as_completed

# ─── 数据源配置 ────────────────────────────────────────────────────────────────

SOURCES = {
    "aws":    "https://ecmwf-forecasts.s3.eu-central-1.amazonaws.com",
    "ecmwf":  "https://data.ecmwf.int/forecasts",
    "azure":  "https://ai4edataeuwest.blob.core.windows.net/ecmwf",
    "google": "https://storage.googleapis.com/ecmwf-opendata",
}

# ─── ECMWF 开放子集参数表（来自官网 + IFS Cycle 50r1，2026-05-13 更新）──────

OPEN_DATA_PARAMS = {
    "sfc": {
        "z":       {"id": 129,    "name": "Geopotential",                          "note": "step=0 静态场"},
        "sdor":    {"id": 160,    "name": "Std dev of sub-gridscale orography",    "note": "step=0 静态场"},
        "slor":    {"id": 163,    "name": "Slope of sub-gridscale orography",      "note": "step=0 静态场"},
        "lsm":     {"id": 172,    "name": "Land-sea mask",                         "note": ""},
        "10u":     {"id": 165,    "name": "10m U wind component",                  "note": ""},
        "10v":     {"id": 166,    "name": "10m V wind component",                  "note": ""},
        "100u":    {"id": 228246, "name": "100m U wind component",                 "note": ""},
        "100v":    {"id": 228247, "name": "100m V wind component",                 "note": ""},
        "10fg":    {"id": "49/228028", "name": "Max 10m wind gust (3h/6h)",        "note": "step 3-144 显示为 10fg3"},
        "2t":      {"id": 167,    "name": "2m temperature",                        "note": ""},
        "2d":      {"id": 168,    "name": "2m dewpoint temperature",               "note": ""},
        "msl":     {"id": 151,    "name": "Mean sea level pressure",               "note": ""},
        "sp":      {"id": 134,    "name": "Surface pressure",                      "note": ""},
        "tp":      {"id": 228,    "name": "Total precipitation",                   "note": ""},
        "sf":      {"id": 144,    "name": "Snowfall water equivalent",             "note": ""},
        "sd":      {"id": 141,    "name": "Snow depth water equivalent",           "note": ""},
        "tcc":     {"id": 164,    "name": "Total cloud cover",                     "note": ""},
        "tcwv":    {"id": 137,    "name": "Total column water vapour",             "note": ""},
        "tcw":     {"id": 136,    "name": "Total column water",                    "note": ""},
        "ro":      {"id": 205,    "name": "Runoff",                                "note": ""},
        "mucape":  {"id": 228235, "name": "Most-unstable CAPE",                    "note": ""},
        "asn":     {"id": 32,     "name": "Snow albedo",                           "note": ""},
        "skt":     {"id": 235,    "name": "Skin temperature",                      "note": ""},
        "mn2t3":   {"id": 228027, "name": "Min 2m temp last 3h",                   "note": ""},
        "mx2t3":   {"id": 228026, "name": "Max 2m temp last 3h",                   "note": ""},
        "mn2t6":   {"id": 228019, "name": "Min 2m temp last 6h",                   "note": ""},
        "mx2t6":   {"id": 228018, "name": "Max 2m temp last 6h",                   "note": ""},
        "fdir":    {"id": 228021, "name": "Direct solar radiation (3h)",           "note": ""},
        "ssrd":    {"id": 169,    "name": "Surface solar radiation downwards",     "note": ""},
        "strd":    {"id": 175,    "name": "Surface thermal radiation downwards",   "note": ""},
        "slhf":    {"id": 147,    "name": "Surface latent heat flux",              "note": ""},
        "sshf":    {"id": 146,    "name": "Surface sensible heat flux",            "note": ""},
        "e":       {"id": 182,    "name": "Evaporation",                           "note": ""},
        "pev":     {"id": 228251, "name": "Potential evaporation",                 "note": ""},
        "tprate":  {"id": 260048, "name": "Total precipitation rate",              "note": ""},
        "ptype":   {"id": 260015, "name": "Precipitation type",                    "note": ""},
        "cp":      {"id": 228143, "name": "Convective precipitation",              "note": ""},
        "lcc":     {"id": 3073,   "name": "Low cloud cover",                       "note": ""},
        "mcc":     {"id": 3074,   "name": "Medium cloud cover",                    "note": ""},
        "hcc":     {"id": 3075,   "name": "High cloud cover",                      "note": ""},
        "ttr":     {"id": 179,    "name": "Top net thermal radiation",             "note": ""},
        "str":     {"id": 177,    "name": "Surface net thermal radiation",         "note": ""},
        "ssr":     {"id": 176,    "name": "Surface net solar radiation",           "note": ""},
        "rsn":     {"id": 33,     "name": "Snow density",                          "note": ""},
        "fscov":   {"id": 260289, "name": "Fraction of snow cover",                "note": ""},
        "rowe":    {"id": 231002, "name": "Runoff water equivalent",               "note": ""},
        "nsss":    {"id": 181,    "name": "Northward turbulent surface stress",    "note": ""},
        "ewss":    {"id": 180,    "name": "Eastward turbulent surface stress",     "note": ""},
        "sst":     {"id": 34,     "name": "Sea-surface temperature",               "note": ""},
        "vsw":     {"id": 260199, "name": "Volumetric soil water (layers 1-4)",    "note": "levtype=sol"},
        "sot":     {"id": 260360, "name": "Soil temperature (layers 1-4)",         "note": "levtype=sol"},
        "swh":     {"id": 140229, "name": "Significant wave height",               "note": "stream=wave"},
        "mwd":     {"id": 140230, "name": "Mean wave direction",                   "note": "stream=wave"},
        "mwp":     {"id": 140232, "name": "Mean wave period",                      "note": "stream=wave"},
        "pp1d":    {"id": 140231, "name": "Peak wave period",                      "note": "stream=wave"},
        "mp2":     {"id": 140221, "name": "Mean zero-crossing wave period",        "note": "stream=wave，50r1新增"},
        "h1012":   {"id": 140114, "name": "Sig wave height 10-12s",                "note": "stream=wave，50r1新增"},
        "h1214":   {"id": 140115, "name": "Sig wave height 12-14s",                "note": "stream=wave，50r1新增"},
        "h1417":   {"id": 140116, "name": "Sig wave height 14-17s",                "note": "stream=wave，50r1新增"},
        "h1721":   {"id": 140117, "name": "Sig wave height 17-21s",                "note": "stream=wave，50r1新增"},
        "h2125":   {"id": 140118, "name": "Sig wave height 21-25s",                "note": "stream=wave，50r1新增"},
        "h2530":   {"id": 140119, "name": "Sig wave height 25-30s",                "note": "stream=wave，50r1新增"},
        "cdww":    {"id": 140233, "name": "Coefficient of drag with waves",        "note": "stream=wave，50r1新增"},
        "wmb":     {"id": 140219, "name": "Model bathymetry",                      "note": "stream=wave"},
    },
    "pl": {
        "gh":  {"id": 156, "name": "Geopotential height",   "unit": "gpm",    "aviation": "飞行高度层基准"},
        "t":   {"id": 130, "name": "Temperature",           "unit": "K",      "aviation": "各层温度/积冰"},
        "u":   {"id": 131, "name": "U component of wind",   "unit": "m/s",    "aviation": "高空风/颠簸"},
        "v":   {"id": 132, "name": "V component of wind",   "unit": "m/s",    "aviation": "高空风/颠簸"},
        "q":   {"id": 133, "name": "Specific humidity",     "unit": "kg/kg",  "aviation": "积冰判断"},
        "r":   {"id": 157, "name": "Relative humidity",     "unit": "%",      "aviation": "云层/结冰"},
        "w":   {"id": 135, "name": "Vertical velocity",     "unit": "Pa/s",   "aviation": "上升/下沉气流"},
        "vo":  {"id": 138, "name": "Vorticity (relative)",  "unit": "s⁻¹",   "aviation": "气旋识别"},
        "d":   {"id": 155, "name": "Divergence",            "unit": "s⁻¹",   "aviation": "辐散辐合"},
    },
}

PRESSURE_LEVELS = [1000, 925, 850, 700, 600, 500, 400, 300, 250, 200, 150, 100, 50, 10]

STREAMS = {
    "oper": {
        "desc": "IFS HRES 高分辨率确定性预报",
        "cycles": [0, 6, 12, 18],
        "steps_00_12": list(range(0, 145, 3)) + list(range(150, 361, 6)),
        "steps_06_18": list(range(0, 145, 3)),
        "type": "fc",
        "note": "50r1起，06/18z 从 scda 合并入 oper",
    },
    "enfo": {
        "desc": "IFS ENS 集合预报（51成员）",
        "cycles": [0, 6, 12, 18],
        "steps_00_12": list(range(0, 145, 3)) + list(range(150, 361, 6)),
        "steps_06_18": list(range(0, 145, 3)),
        "type": "ef",
        "note": "50r1起，enfo type=cf 废弃，控制预报改用 oper fc",
    },
    "wave": {
        "desc": "海浪模式高分辨率预报",
        "cycles": [0, 6, 12, 18],
        "steps_00_12": list(range(0, 145, 3)) + list(range(150, 241, 6)),
        "steps_06_18": list(range(0, 145, 3)),
        "type": "fc",
        "note": "50r1起，06/18z 从 scwv 合并入 wave",
    },
}

AIFS_MODELS = {
    "aifs-single": {
        "desc": "AIFS 单模型确定性预报（0.25°）",
        "path_prefix": "aifs-single",
        "steps": list(range(0, 361, 6)),
        "variables": ["2t", "10u", "10v", "msl", "tp", "tcc", "gh", "t", "u", "v", "q"],
        "note": "AI驱动，所有参数完全开放，无子集限制",
    },
    "aifs-ens": {
        "desc": "AIFS 集合预报（50成员，0.25°）",
        "path_prefix": "aifs-ens",
        "steps": list(range(0, 361, 6)),
        "note": "AI集合预报，全参数开放",
    },
}

# ─── 产品业务描述 ─────────────────────────────────────────────────────────────

PRODUCT_PROFILES = {
    "oper": {
        "title": "HRES 高分辨率确定性预报",
        "value": "IFS 全球 0.25° 确定性预报 —— 气象业务最核心的产品。"
                 "适用于天气预报、航空气象、电力调度、农业气象等几乎所有业务场景。",
        "resolution": "0.25°（约 28km）",
        "members": "1（确定性）",
        "contains": "地面层 49 个变量 + 压力层 9 个变量 × 14 层，打包在同一 GRIB2 文件内",
    },
    "enfo": {
        "title": "ENS 集合概率预报",
        "value": "51 成员集合预报（1 控制 + 50 扰动），量化预报不确定性。"
                 "适用于风险决策、极端天气概率预警、中期趋势研判。",
        "resolution": "0.25°（约 28km）",
        "members": "51（1 控制 + 50 扰动）",
        "contains": "与 HRES 相同的变量集，每个成员独立文件",
    },
    "wave": {
        "title": "Wave 海浪预报",
        "value": "ECMWF 海浪模式预报，提供波高、波向、波周期等海洋参数。"
                 "适用于航运安全、海洋工程、近海作业、海上风电。",
        "resolution": "0.25°（约 28km）",
        "members": "1（确定性）",
        "contains": "13 个海浪参数（含 50r1 新增的频段波高、拖曳系数等）",
    },
}

AIFS_PROFILES = {
    "aifs-single": {
        "title": "AIFS 单模型 AI 确定性预报",
        "value": "ECMWF 新一代 AI 驱动预报系统，数据驱动模型。"
                 "全参数开放，无子集限制，是传统 IFS 的 AI 对标产品。",
        "resolution": "0.25°",
        "members": "1（确定性）",
    },
    "aifs-ens": {
        "title": "AIFS 集合 AI 概率预报",
        "value": "AI 驱动的 50 成员集合预报，结合机器学习与集合方法。"
                 "全参数开放，可与传统 ENS 对比验证。",
        "resolution": "0.25°",
        "members": "50",
    },
}


# ─── 工具函数 ──────────────────────────────────────────────────────────────────

def head_file(url: str, timeout: int = 10) -> dict:
    try:
        r = requests.head(url, timeout=timeout, allow_redirects=True)
        return {
            "ok": r.status_code == 200,
            "status": r.status_code,
            "size_mb": int(r.headers.get("Content-Length", 0)) / 1024 / 1024,
            "last_modified": r.headers.get("Last-Modified", ""),
            "etag": r.headers.get("ETag", ""),
        }
    except Exception as e:
        return {"ok": False, "status": 0, "error": str(e), "size_mb": 0}


def build_url(source: str, date_str: str, cycle_str: str,
              model: str, resolution: str, stream: str,
              step: int, type_str: str) -> str:
    base = SOURCES[source]
    fname = f"{date_str}{cycle_str}0000-{step}h-{stream}-{type_str}.grib2"
    return f"{base}/{date_str}/{cycle_str}z/{model}/{resolution}/{stream}/{fname}"


def fmt_size(size_mb: float) -> str:
    """格式化文件大小，MB/GB 自动切换。"""
    if size_mb >= 1024:
        return f"{size_mb / 1024:.1f} GB"
    return f"{size_mb:.1f} MB"


BJT = timezone(timedelta(hours=8))


def utc_to_bjt(dt_utc: datetime) -> str:
    """UTC datetime → 北京时间字符串。"""
    return dt_utc.astimezone(BJT).strftime("%Y-%m-%d %H:%M BJT")


def run_time_display(date_str: str, cycle_str: str) -> str:
    """运行时次的 UTC + 北京时间显示。"""
    run_utc = datetime.strptime(f"{date_str}{cycle_str}", "%Y%m%d%H").replace(
        tzinfo=timezone.utc)
    bjt_str = run_utc.astimezone(BJT).strftime("%m-%d %H:%M")
    return f"{date_str} {cycle_str}z（北京时间 {bjt_str}）"


def calc_freshness(date_str: str, cycle_str: str) -> str:
    """计算数据新鲜度，返回人类可读的时间差描述。"""
    run_time = datetime.strptime(f"{date_str}{cycle_str}", "%Y%m%d%H").replace(
        tzinfo=timezone.utc)
    delta = datetime.now(timezone.utc) - run_time
    total_hours = int(delta.total_seconds() / 3600)
    if total_hours < 1:
        return f"{int(delta.total_seconds() / 60)} 分钟前"
    if total_hours < 24:
        return f"{total_hours} 小时前"
    days = total_hours // 24
    hours = total_hours % 24
    return f"{days} 天 {hours} 小时前"


def calc_forecast_valid_range(date_str: str, cycle_str: str,
                               files: list[dict]) -> tuple[str, str]:
    """计算预报有效时间范围（起止 UTC 时间）。"""
    run_time = datetime.strptime(f"{date_str}{cycle_str}", "%Y%m%d%H").replace(
        tzinfo=timezone.utc)
    if not files:
        return "—", "—"
    max_step = max(f["step"] for f in files)
    end_utc = run_time + timedelta(hours=max_step)
    start = (f"{run_time.strftime('%Y-%m-%d %H:%M UTC')} / "
             f"{utc_to_bjt(run_time)}")
    end = (f"{end_utc.strftime('%Y-%m-%d %H:%M UTC')} / "
           f"{utc_to_bjt(end_utc)}")
    return start, end


# ─── 数据探测 ─────────────────────────────────────────────────────────────────

def find_latest_run(source: str = "aws") -> tuple[str, str] | None:
    print("  探测最新 ECMWF 运行时次...")
    now = datetime.now(timezone.utc)

    for offset_h in range(0, 72, 6):
        candidate = now - timedelta(hours=offset_h)
        cycle_h = (candidate.hour // 6) * 6
        run = candidate.replace(hour=cycle_h, minute=0, second=0, microsecond=0)
        date_str = run.strftime("%Y%m%d")
        cycle_str = f"{cycle_h:02d}"

        url = build_url(source, date_str, cycle_str,
                        "ifs", "0p25", "oper", 24, "fc")
        result = head_file(url)

        if result["ok"]:
            print(f"  -> 最新运行: {date_str} {cycle_str}z "
                  f"(f024={result['size_mb']:.1f} MB)")
            return date_str, cycle_str
        else:
            print(f"  -> {date_str} {cycle_str}z: HTTP {result['status']}")

    print("  -> 未找到最近 72h 内的可用运行")
    return None


def list_all_files(date_str: str, cycle_str: str,
                   source: str = "aws") -> list[dict]:
    cycle_int = int(cycle_str)
    tasks = []

    for stream_name, stream_cfg in STREAMS.items():
        if cycle_int in (0, 12):
            steps = stream_cfg["steps_00_12"][:30]
        else:
            steps = stream_cfg["steps_06_18"][:20]

        type_str = stream_cfg["type"]
        for step in steps:
            url = build_url(source, date_str, cycle_str,
                            "ifs", "0p25", stream_name, step, type_str)
            tasks.append({
                "stream": stream_name,
                "step": step,
                "type": type_str,
                "url": url,
            })

    for aifs_name, aifs_cfg in AIFS_MODELS.items():
        for step in [0, 24, 120, 240]:
            url = build_url(source, date_str, cycle_str,
                            aifs_cfg["path_prefix"], "0p25", "oper", step, "fc")
            tasks.append({
                "stream": aifs_name,
                "step": step,
                "type": "fc",
                "url": url,
            })

    available = []
    print(f"  并发探测 {len(tasks)} 个文件...")

    with ThreadPoolExecutor(max_workers=20) as pool:
        futures = {pool.submit(head_file, t["url"]): t for t in tasks}
        for future in as_completed(futures):
            task = futures[future]
            result = future.result()
            if result["ok"]:
                available.append({**task, **result})

    available.sort(key=lambda x: (x["stream"], x["step"]))
    print(f"  -> 找到 {len(available)} 个可用文件")
    return available


# ─── Markdown 生成（业务导向 · 总-分结构）────────────────────────────────────

def md_title_block(date_str: str, cycle_str: str, source: str) -> str:
    freshness = calc_freshness(date_str, cycle_str)
    now_utc = datetime.now(timezone.utc)
    now_str = (f"{now_utc.strftime('%Y-%m-%d %H:%M UTC')} / "
               f"{utc_to_bjt(now_utc)}")
    run_display = run_time_display(date_str, cycle_str)
    md = [
        f"# ECMWF 开放数据 — 最新可用数据报告",
        "",
        f"> **运行时次**: {run_display} &nbsp;|&nbsp; "
        f"**数据新鲜度**: {freshness}",
        f">",
        f"> **报告生成**: {now_str}",
        "",
    ]
    return "\n".join(md)


def md_executive_summary(date_str: str, cycle_str: str,
                          all_files: list[dict], source: str) -> str:
    freshness = calc_freshness(date_str, cycle_str)
    start, end = calc_forecast_valid_range(date_str, cycle_str, all_files)
    max_step = max((f["step"] for f in all_files), default=0)
    total_size = sum(f["size_mb"] for f in all_files)

    groups = {}
    for f in all_files:
        groups.setdefault(f["stream"], []).append(f)

    oper_files = groups.get("oper", [])
    enfo_files = groups.get("enfo", [])
    wave_files = groups.get("wave", [])
    aifs_single = groups.get("aifs-single", [])
    aifs_ens = groups.get("aifs-ens", [])
    aifs_total = len(aifs_single) + len(aifs_ens)

    md = [
        "---",
        "",
        "## 总览",
        "",
        "| 指标 | 值 |",
        "|------|------|",
        f"| 最新可用时次 | **{run_time_display(date_str, cycle_str)}** ({freshness}发布) |",
        f"| 数据源 | `{SOURCES[source]}` |",
        f"| 预报有效期 | {start} → {end}（最远 **{max_step}h / "
        f"{max_step // 24} 天**）|",
        f"| 可用文件总数 | **{len(all_files)}** 个 |",
        f"| 总数据量（已探测部分）| **{fmt_size(total_size)}** |",
        "",
        "### 按产品线统计",
        "",
        "| 产品 | 文件数 | 用途 |",
        "|------|--------|------|",
        f"| HRES 确定性预报 | {len(oper_files)} | "
        f"天气预报、航空气象、电力调度 |",
        f"| ENS 集合概率预报 | {len(enfo_files)} | "
        f"风险决策、极端天气概率预警 |",
        f"| Wave 海浪预报 | {len(wave_files)} | "
        f"航运安全、海洋工程、海上风电 |",
        f"| AIFS AI 预报 | {aifs_total} | "
        f"AI 驱动新一代预报，全参数开放 |",
        "",
        f"> **一句话结论**: 当前可获取 ECMWF {date_str} {cycle_str}z "
        f"运行的全套开放数据，覆盖未来 {max_step // 24} 天预报，"
        f"包含确定性/集合/海浪/AI 四类产品共 {len(all_files)} 个 GRIB2 文件，"
        f"可直接通过 HTTP 下载。",
        "",
    ]
    return "\n".join(md)


def md_product_section(section_num: int, stream_key: str,
                        files: list[dict], date_str: str,
                        cycle_str: str) -> str:
    if stream_key in PRODUCT_PROFILES:
        profile = PRODUCT_PROFILES[stream_key]
    elif stream_key in AIFS_PROFILES:
        profile = AIFS_PROFILES[stream_key]
    else:
        return ""

    if not files:
        return ""

    total_size = sum(f["size_mb"] for f in files)
    max_step = max(f["step"] for f in files)
    min_step = min(f["step"] for f in files)

    md = [
        "---",
        "",
        f"## {section_num}. {profile['title']}",
        "",
        f"{profile['value']}",
        "",
        "| 属性 | 值 |",
        "|------|------|",
        f"| 空间分辨率 | {profile['resolution']} |",
        f"| 成员数 | {profile['members']} |",
        f"| 可用步长范围 | f{min_step:03d} → f{max_step:03d}"
        f"（{min_step}h – {max_step}h）|",
        f"| 已探测文件数 | {len(files)} 个 |",
        f"| 数据量合计 | {fmt_size(total_size)} |",
    ]
    if "contains" in profile:
        md.append(f"| 包含变量 | {profile['contains']} |")
    md.append("")

    md.append(f"### {section_num}.1 可用文件清单")
    md.append("")
    md.append("| 步长 | 有效时间 UTC | 北京时间 | 文件大小 | 下载地址 |")
    md.append("|------|-------------|----------|----------|----------|")

    run_time = datetime.strptime(f"{date_str}{cycle_str}", "%Y%m%d%H").replace(
        tzinfo=timezone.utc)
    for f in files:
        valid_utc = run_time + timedelta(hours=f["step"])
        utc_str = valid_utc.strftime("%m-%d %H:%M")
        bjt_str = valid_utc.astimezone(BJT).strftime("%m-%d %H:%M")
        md.append(
            f"| f{f['step']:03d} | {utc_str} | {bjt_str} "
            f"| {fmt_size(f['size_mb'])} | {f['url']} |"
        )
    md.append("")

    md.append(f"### {section_num}.2 快速获取")
    md.append("")
    first_url = files[0]["url"]
    md.append("**下载单个文件**:")
    md.append("")
    md.append("```bash")
    md.append(f"wget \"{first_url}\"")
    md.append("```")
    md.append("")

    if len(files) > 1:
        md.append("**批量下载全部文件**:")
        md.append("")
        md.append("```bash")
        md.append("# 将以下 URL 保存为 urls.txt，然后执行 wget")
        md.append(f"cat > urls_{stream_key}.txt << 'EOF'")
        for f in files:
            md.append(f["url"])
        md.append("EOF")
        md.append(f"wget -i urls_{stream_key}.txt -P ./{stream_key}/")
        md.append("```")
        md.append("")

    return "\n".join(md)


def md_param_appendix() -> str:
    md = [
        "---",
        "",
        "## 附录 A：气象参数速查表",
        "",
        "### A.1 压力层参数（levtype=pl）",
        "",
        f"**{len(PRESSURE_LEVELS)} 个压力层（hPa）**: "
        f"{', '.join(str(l) for l in PRESSURE_LEVELS)}",
        "",
        f"共 {len(PRESSURE_LEVELS)} 层 × "
        f"{len(OPEN_DATA_PARAMS['pl'])} 变量 = "
        f"{len(PRESSURE_LEVELS) * len(OPEN_DATA_PARAMS['pl'])} 个格点场/步长",
        "",
        "> 压力层与地面层数据打包在同一个 GRIB2 文件内（`*-oper-fc.grib2`），"
        "不单独分文件。",
        "",
        "| short_name | ECMWF ID | 完整名称 | 单位 | 航空用途 |",
        "|------------|----------|----------|------|----------|",
    ]
    for name, meta in OPEN_DATA_PARAMS["pl"].items():
        md.append(f"| `{name}` | {meta['id']} | {meta['name']} "
                  f"| {meta['unit']} | {meta['aviation']} |")
    md.append("")

    md.append("### A.2 地面层 + 土壤层 + 海浪参数（levtype=sfc/sol）")
    md.append("")
    md.append("| short_name | ECMWF ID | 完整名称 | 备注 |")
    md.append("|------------|----------|----------|------|")
    for name, meta in OPEN_DATA_PARAMS["sfc"].items():
        note = meta["note"] if meta["note"] else "—"
        md.append(f"| `{name}` | {meta['id']} | {meta['name']} | {note} |")
    md.append("")
    return "\n".join(md)


def md_source_mirrors() -> str:
    md = [
        "## 附录 B：数据源镜像地址",
        "",
        "以下四个数据源提供完全相同的 ECMWF 开放数据（同一 GRIB2 文件），"
        "可根据网络延迟选择最优镜像：",
        "",
        "| 镜像 | 地域 | 地址 |",
        "|------|------|------|",
    ]
    regions = {"aws": "欧洲（法兰克福）", "ecmwf": "欧洲（ECMWF 官方）",
               "azure": "欧洲（西欧）", "google": "全球（GCS）"}
    for key, url in SOURCES.items():
        region = regions.get(key, "—")
        md.append(f"| **{key.upper()}** | {region} | `{url}` |")
    md.append("")
    md.append("---")
    md.append("")
    md.append(f"*本报告由 `ecmwf_aws_explorer2md.py` 自动生成 · "
              f"IFS Cycle 50r1（2026-05-13 起）*")
    md.append("")
    return "\n".join(md)


# ─── 主流程 ───────────────────────────────────────────────────────────────────

def main():
    parser = argparse.ArgumentParser(
        description="探索 ECMWF AWS S3 bucket，输出业务导向 Markdown 报告"
    )
    parser.add_argument("--date",   help="指定日期 YYYYMMDD（默认自动找最新）")
    parser.add_argument("--cycle",  help="指定运行时次 00/06/12/18（默认自动）")
    parser.add_argument("--source", default="aws",
                        choices=list(SOURCES.keys()),
                        help="数据源（默认 aws）")
    parser.add_argument("--stream", default=None,
                        choices=list(STREAMS.keys()),
                        help="只列出指定流的文件（默认全部）")
    parser.add_argument("-o", "--output", default=None,
                        help="输出文件名（默认自动命名）")
    args = parser.parse_args()

    print(f"ECMWF 数据资产盘点 -> Markdown")
    print(f"数据源: {SOURCES[args.source]}")

    if args.date and args.cycle:
        date_str, cycle_str = args.date, args.cycle
        print(f"  使用指定时次: {date_str} {cycle_str}z")
    else:
        run = find_latest_run(args.source)
        if not run:
            print("无法找到可用运行，请检查网络或指定 --date --cycle")
            sys.exit(1)
        date_str, cycle_str = run

    all_files = list_all_files(date_str, cycle_str, args.source)

    if args.stream:
        all_files = [f for f in all_files if f["stream"] == args.stream]

    groups = {}
    for f in all_files:
        groups.setdefault(f["stream"], []).append(f)

    product_order = [
        ("oper",         1),
        ("enfo",         2),
        ("wave",         3),
        ("aifs-single",  4),
        ("aifs-ens",     5),
    ]

    sections = [
        md_title_block(date_str, cycle_str, args.source),
        md_executive_summary(date_str, cycle_str, all_files, args.source),
    ]

    for stream_key, num in product_order:
        stream_files = groups.get(stream_key, [])
        if stream_files:
            sections.append(
                md_product_section(num, stream_key, stream_files,
                                   date_str, cycle_str)
            )

    sections.append(md_param_appendix())
    sections.append(md_source_mirrors())

    markdown = "\n".join(sections)

    fname = args.output or f"ecmwf_aws_{date_str}_{cycle_str}z.md"
    with open(fname, "w", encoding="utf-8") as f:
        f.write(markdown)

    print(f"\n  报告已生成: {fname}")


if __name__ == "__main__":
    main()
