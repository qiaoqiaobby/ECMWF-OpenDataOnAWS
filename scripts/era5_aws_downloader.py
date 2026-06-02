"""
era5_aws_downloader.py
======================
从 AWS S3 (nsf-ncar-era5) 自动下载最新可用的 ERA5 历史数据。

特性：
- 自动计算最新可用月份（今天 - 90天）
- 支持压力层（关键5层 / 全量37层）+ 地面层
- 逐小时全量 + 00/06/12/18z 四时次子集
- ZPJH 区域裁剪（18–28°N, 96–106°E）
- 保留 NetCDF4 格式输出
- 自动生成 Markdown 数据报告

运行环境: VS Code + Anaconda3, Python 3.10+
安装依赖:
    conda install -c conda-forge boto3 s3fs xarray netcdf4 scipy rich -y
    pip install herbie-data  # 可选，用于补充下载

用法:
    python era5_aws_downloader.py                        # 默认：关键5层 + 逐小时
    python era5_aws_downloader.py --mode full            # 全量37层
    python era5_aws_downloader.py --mode synoptic        # 仅00/06/12/18z四时次
    python era5_aws_downloader.py --month 202503         # 指定月份 YYYYMM
    python era5_aws_downloader.py --mode full --dry-run  # 仅列出文件不下载
"""

import argparse
import json
import os
import sys
import logging
from datetime import datetime, timedelta, timezone
from pathlib import Path

import boto3
import numpy as np
import pandas as pd
import xarray as xr
from botocore import UNSIGNED
from botocore.config import Config

try:
    from rich.console import Console
    from rich.table import Table
    from rich.panel import Panel
    from rich.progress import Progress, SpinnerColumn, BarColumn, TextColumn, TimeElapsedColumn
    from rich import box
    USE_RICH = True
    console = Console()
except ImportError:
    USE_RICH = False
    console = None

# ── 配置 ─────────────────────────────────────────────────────────────────────

BUCKET = "nsf-ncar-era5"
REGION = "us-east-1"

# ZPJH 西双版纳嘎洒国际机场
ZPJH_LAT = 21.9738
ZPJH_LON = 100.7600

# 区域裁剪边界 [N, S, W, E]（ZPJH 周边 ±5°）
REGION_BBOX = {"lat_min": 18.0, "lat_max": 28.0, "lon_min": 96.0, "lon_max": 106.0}

# ERA5 在 nsf-ncar-era5 上的路径结构
# 格式: e5.oper.an.{domain}/{YYYYMM}/{filename}.nc
# 文件名格式: e5.oper.an.{domain}.{table}_{param}_{shortname}.ll025{type}.{YYYYMMDDHH}_{YYYYMMDDHH}.nc

DOMAIN_MAP = {
    "pl": "pl",    # 压力层分析场
    "sfc": "sfc",  # 地面层分析场
}

# ── 变量定义 ──────────────────────────────────────────────────────────────────

# 压力层变量（ECMWF GRIB 表格128的参数编号）
PL_VARIABLES = {
    "128_129_z":   {"short": "z",   "name": "Geopotential",          "unit": "m²/s²", "aviation": "飞行高度层"},
    "128_130_t":   {"short": "t",   "name": "Temperature",           "unit": "K",     "aviation": "各层温度/积冰"},
    "128_131_u":   {"short": "u",   "name": "U component of wind",   "unit": "m/s",   "aviation": "高空风东西分量"},
    "128_132_v":   {"short": "v",   "name": "V component of wind",   "unit": "m/s",   "aviation": "高空风南北分量"},
    "128_133_q":   {"short": "q",   "name": "Specific humidity",     "unit": "kg/kg", "aviation": "积冰判断"},
    "128_135_w":   {"short": "w",   "name": "Vertical velocity",     "unit": "Pa/s",  "aviation": "上升/下沉气流"},
    "128_138_vo":  {"short": "vo",  "name": "Vorticity (relative)",  "unit": "s⁻¹",  "aviation": "气旋识别"},
    "128_155_d":   {"short": "d",   "name": "Divergence",            "unit": "s⁻¹",  "aviation": "辐散辐合"},
    "128_157_r":   {"short": "r",   "name": "Relative humidity",     "unit": "%",     "aviation": "云层/结冰"},
}

# 全量37层压力层（hPa）
ALL_PRESSURE_LEVELS = [
    1, 2, 3, 5, 7, 10, 20, 30, 50, 70,
    100, 125, 150, 175, 200, 225, 250, 300, 350,
    400, 450, 500, 550, 600, 650, 700, 750, 775,
    800, 825, 850, 875, 900, 925, 950, 975, 1000
]

# 关键5层（ATC/航空气象最相关）
KEY_PRESSURE_LEVELS = [200, 300, 500, 700, 850]

# 地面层变量
SFC_VARIABLES = {
    "128_165_10u":  {"short": "10u",  "name": "10m U wind",          "unit": "m/s",   "aviation": "跑道风"},
    "128_166_10v":  {"short": "10v",  "name": "10m V wind",          "unit": "m/s",   "aviation": "跑道风"},
    "128_167_2t":   {"short": "2t",   "name": "2m Temperature",      "unit": "K",     "aviation": "跑道温度/DA"},
    "128_168_2d":   {"short": "2d",   "name": "2m Dewpoint",         "unit": "K",     "aviation": "露点/能见度"},
    "128_151_msl":  {"short": "msl",  "name": "Mean sea level pres", "unit": "Pa",    "aviation": "QNH"},
    "128_228_tp":   {"short": "tp",   "name": "Total precipitation", "unit": "m",     "aviation": "降水预警"},
    "128_164_tcc":  {"short": "tcc",  "name": "Total cloud cover",   "unit": "0-1",   "aviation": "云量"},
    "128_137_tcwv": {"short": "tcwv", "name": "Total column WV",     "unit": "kg/m²", "aviation": "可降水量"},
}

# ── 工具函数 ──────────────────────────────────────────────────────────────────

def log(msg: str, style: str = ""):
    if USE_RICH and console:
        console.print(msg, style=style)
    else:
        print(msg)


def extract_date_from_key(key: str) -> str | None:
    """从 S3 key 提取结束日期 YYYYMMDD。
    文件名格式: ...YYYYMMDDHH_YYYYMMDDHH.nc
    """
    fname = key.split("/")[-1].removesuffix(".nc")
    tail = fname.rsplit(".", 1)[-1]
    parts = tail.split("_")
    for p in reversed(parts):
        if len(p) == 10 and p.isdigit():
            return p[:8]
    return None


def get_latest_available_month() -> str:
    """
    计算当前 AWS S3 上最新可用的 ERA5 月份。
    ERA5 延迟约 90 天，取保守值 95 天。
    返回 YYYYMM 字符串。
    """
    cutoff = datetime.now(timezone.utc) - timedelta(days=95)
    return cutoff.strftime("%Y%m")


def get_s3_client():
    """创建匿名 S3 客户端（无需 AWS 账号）。"""
    return boto3.client(
        "s3",
        region_name=REGION,
        config=Config(signature_version=UNSIGNED),
    )


def list_bucket_prefixes(s3, prefix: str = "", delimiter: str = "/") -> list[str]:
    """列出 S3 bucket 下的所有前缀（目录），自动分页。"""
    paginator = s3.get_paginator("list_objects_v2")
    prefixes = []
    for page in paginator.paginate(Bucket=BUCKET, Prefix=prefix, Delimiter=delimiter):
        for cp in page.get("CommonPrefixes", []):
            prefixes.append(cp["Prefix"])
    return prefixes


def list_files_in_prefix(s3, prefix: str) -> list[dict]:
    """列出某个前缀下的所有文件。"""
    files = []
    paginator = s3.get_paginator("list_objects_v2")
    for page in paginator.paginate(Bucket=BUCKET, Prefix=prefix):
        for obj in page.get("Contents", []):
            files.append({
                "key":           obj["Key"],
                "size_mb":       obj["Size"] / 1024 / 1024,
                "last_modified": obj["LastModified"].isoformat(),
            })
    return files


# ── Step 1：探测 bucket 结构 ──────────────────────────────────────────────────

def explore_bucket_structure(s3) -> dict:
    """
    探测 nsf-ncar-era5 bucket 的顶层目录结构，
    找出所有可用的域（pl/sfc等）和最新月份。
    """
    log("\n[bold cyan]▶ Step 1: 探测 bucket 结构[/bold cyan]")

    top_prefixes = list_bucket_prefixes(s3, prefix="", delimiter="/")
    log(f"  顶层目录数: {len(top_prefixes)}")

    structure = {}
    for prefix in top_prefixes:
        domain = prefix.rstrip("/")
        month_prefixes = list_bucket_prefixes(s3, prefix=prefix, delimiter="/")
        months = sorted([m.rstrip("/").split("/")[-1] for m in month_prefixes])
        if months:
            structure[domain] = {
                "months_available": len(months),
                "earliest":        months[0]  if months else "",
                "latest":          months[-1] if months else "",
                "latest_date":     "",
            }

    # 对按天切分的域（an.pl）探测最新日期
    for domain, info in structure.items():
        if "an.pl" in domain and info["latest"]:
            probe_prefix = f"{domain}/{info['latest']}/e5.oper.an.pl.128_129_z"
            probe_files = list_files_in_prefix(s3, probe_prefix)
            dates = [extract_date_from_key(f["key"]) for f in probe_files]
            dates = [d for d in dates if d]
            if dates:
                info["latest_date"] = max(dates)
                log(f"  {domain} 最新可用日期: [bold yellow]{max(dates)}[/bold yellow]")

    # 打印结构
    if USE_RICH:
        t = Table(title="nsf-ncar-era5 bucket 目录结构", show_lines=False, box=box.SIMPLE)
        t.add_column("域（Domain）",  style="cyan",   no_wrap=True)
        t.add_column("可用月份数",    style="green",  no_wrap=True)
        t.add_column("最早",          style="dim",    no_wrap=True)
        t.add_column("最新月份",      style="yellow", no_wrap=True)
        t.add_column("最新日期",      style="bold yellow", no_wrap=True)
        for domain, info in sorted(structure.items()):
            latest_date = info.get("latest_date", "")
            if latest_date:
                fmt_date = f"{latest_date[:4]}-{latest_date[4:6]}-{latest_date[6:]}"
            else:
                fmt_date = "-"
            t.add_row(domain, str(info["months_available"]),
                      info["earliest"], info["latest"], fmt_date)
        console.print(t)
    else:
        for domain, info in sorted(structure.items()):
            latest_date = info.get("latest_date", "")
            date_str = f", 最新日期: {latest_date}" if latest_date else ""
            print(f"  {domain}: {info['months_available']}个月, "
                  f"{info['earliest']}-{info['latest']}{date_str}")

    return structure


# ── Step 2：确定目标月份和文件列表 ───────────────────────────────────────────

def find_target_files(s3, yyyymm: str, mode: str) -> dict:
    """
    在 bucket 中找到目标月份的所有相关 ERA5 文件。
    mode: 'key5' | 'full' | 'synoptic'
    返回按域分组的文件字典。
    """
    log(f"\n[bold cyan]▶ Step 2: 查找目标文件 ({yyyymm}, mode={mode})[/bold cyan]")

    target_files = {"pl": [], "sfc": []}

    for domain in ["pl", "sfc"]:
        prefix = f"e5.oper.an.{domain}/{yyyymm}/"
        files = list_files_in_prefix(s3, prefix)

        if not files:
            log(f"  [yellow]⚠ {prefix} 无文件，尝试备用路径...[/yellow]")
            # 备用路径格式（部分变量有不同前缀）
            alt_prefix = f"e5.oper.an.{domain}.128/"
            files = list_files_in_prefix(s3, alt_prefix)

        # 按变量过滤
        if domain == "pl":
            target_vars = set(PL_VARIABLES.keys())
        else:
            target_vars = set(SFC_VARIABLES.keys())

        filtered = []
        for f in files:
            fname = f["key"].split("/")[-1]
            # 检查文件名是否包含目标变量编号
            for var_key in target_vars:
                if var_key in fname:
                    filtered.append({**f, "var_key": var_key})
                    break

        target_files[domain] = filtered
        log(f"  {domain}: 找到 {len(filtered)} 个目标文件")

    return target_files


# ── Step 3：下载文件 ──────────────────────────────────────────────────────────

def download_files(
    s3,
    target_files: dict,
    output_dir: Path,
    dry_run: bool = False,
) -> list[dict]:
    """
    从 S3 下载 ERA5 NetCDF4 文件到本地。
    支持断点续传（文件已存在且大小一致则跳过）。
    返回下载结果列表。
    """
    log(f"\n[bold cyan]▶ Step 3: 下载文件{'（DRY RUN）' if dry_run else ''}[/bold cyan]")
    output_dir.mkdir(parents=True, exist_ok=True)

    results = []
    all_files = (
        [(f, "pl")  for f in target_files["pl"]] +
        [(f, "sfc") for f in target_files["sfc"]]
    )

    for file_info, domain in all_files:
        key       = file_info["key"]
        size_mb   = file_info["size_mb"]
        var_key   = file_info.get("var_key", "unknown")
        fname     = key.split("/")[-1]
        local_path = output_dir / fname

        status = "skip"

        if dry_run:
            log(f"  [DRY] {fname}  {size_mb:.1f} MB")
            status = "dry_run"
        elif local_path.exists() and local_path.stat().st_size > 0:
            local_mb = local_path.stat().st_size / 1024 / 1024
            if abs(local_mb - size_mb) < 0.1:
                log(f"  [dim]✓ 已存在: {fname}[/dim]")
                status = "cached"
            else:
                log(f"  [yellow]⚠ 大小不匹配，重新下载: {fname}[/yellow]")
                status = "redownload"
        else:
            status = "download"

        if status in ("download", "redownload"):
            try:
                log(f"  ↓ {fname}  ({size_mb:.1f} MB)")
                s3.download_file(BUCKET, key, str(local_path))
                status = "success"
                log(f"    [green]✓ 完成[/green]")
            except Exception as e:
                log(f"    [red]✗ 下载失败: {e}[/red]")
                status = "error"

        results.append({
            "domain":     domain,
            "var_key":    var_key,
            "filename":   fname,
            "size_mb":    size_mb,
            "local_path": str(local_path),
            "status":     status,
        })

    success = sum(1 for r in results if r["status"] in ("success", "cached"))
    log(f"\n  总计: {len(results)} 文件，成功/缓存: {success}")
    return results


# ── Step 4：裁剪区域 + 提取时次 ──────────────────────────────────────────────

def process_netcdf(
    results: list[dict],
    output_dir: Path,
    mode: str,
    pressure_levels: list[int],
) -> dict:
    """
    对下载的 NetCDF4 文件做：
    1. 区域裁剪（ZPJH ±5°）
    2. 压力层筛选
    3. 时次提取（如果 mode=synoptic，只保留 00/06/12/18z）
    4. 保存处理后的 NetCDF4
    5. 提取 ZPJH 坐标点时间序列

    返回统计信息字典。
    """
    log(f"\n[bold cyan]▶ Step 4: 处理 NetCDF4 文件[/bold cyan]")

    processed_dir = output_dir / "processed"
    processed_dir.mkdir(exist_ok=True)

    stats = {}
    zpjh_records = []

    for res in results:
        if res["status"] not in ("success", "cached"):
            continue

        local_path = Path(res["local_path"])
        if not local_path.exists():
            continue

        try:
            ds = xr.open_dataset(local_path, engine="netcdf4")

            # ── 区域裁剪 ──
            lat_dim = [d for d in ds.dims if "lat" in d.lower()]
            lon_dim = [d for d in ds.dims if "lon" in d.lower()]
            if lat_dim and lon_dim:
                lat_d, lon_d = lat_dim[0], lon_dim[0]
                lat_vals = ds[lat_d].values
                if lat_vals[0] > lat_vals[-1]:
                    lat_sl = slice(REGION_BBOX["lat_max"], REGION_BBOX["lat_min"])
                else:
                    lat_sl = slice(REGION_BBOX["lat_min"], REGION_BBOX["lat_max"])
                lon_sl = slice(REGION_BBOX["lon_min"], REGION_BBOX["lon_max"])
                ds = ds.sel({lat_d: lat_sl, lon_d: lon_sl})

            # ── 压力层筛选（仅压力层数据）──
            if res["domain"] == "pl":
                lev_dim = [d for d in ds.dims if "lev" in d.lower() or "level" in d.lower() or "pressure" in d.lower()]
                if lev_dim:
                    lev_d = lev_dim[0]
                    avail_levs = ds[lev_d].values
                    target_levs = [l for l in pressure_levels if any(abs(avail_levs - l) < 1)]
                    if target_levs:
                        ds = ds.sel({lev_d: target_levs}, method="nearest")

            # ── 时次筛选（synoptic 模式）──
            if mode == "synoptic":
                time_dim = [d for d in ds.dims if "time" in d.lower()]
                if time_dim:
                    t_d = time_dim[0]
                    synoptic_hours = [0, 6, 12, 18]
                    mask = ds[t_d].dt.hour.isin(synoptic_hours)
                    ds = ds.isel({t_d: mask})

            # ── 保存处理后文件 ──
            out_fname = f"proc_{local_path.name}"
            out_path = processed_dir / out_fname
            ds.to_netcdf(out_path)

            # ── ZPJH 点提取 ──
            lat_dim2 = [d for d in ds.dims if "lat" in d.lower()]
            lon_dim2 = [d for d in ds.dims if "lon" in d.lower()]
            if lat_dim2 and lon_dim2:
                lat_d2, lon_d2 = lat_dim2[0], lon_dim2[0]
                ds_pt = ds.sel({
                    lat_d2: ZPJH_LAT,
                    lon_d2: ZPJH_LON,
                }, method="nearest")

                for var in ds_pt.data_vars:
                    da = ds_pt[var]
                    time_dim2 = [d for d in da.dims if "time" in d.lower()]
                    if time_dim2:
                        t_d2 = time_dim2[0]
                        for t in da[t_d2].values:
                            val = float(da.sel({t_d2: t}).values.flat[0])
                            zpjh_records.append({
                                "time":      pd.Timestamp(t),
                                "var":       var,
                                "var_key":   res["var_key"],
                                "domain":    res["domain"],
                                "value":     val,
                                "unit":      da.attrs.get("units", ""),
                                "long_name": da.attrs.get("long_name", ""),
                            })

            # ── 统计信息 ──
            for var in ds.data_vars:
                da = ds[var]
                arr = da.values.astype(float)
                arr_valid = arr[~np.isnan(arr)]
                stats[f"{res['var_key']}_{var}"] = {
                    "variable":   var,
                    "var_key":    res["var_key"],
                    "domain":     res["domain"],
                    "shape":      str(da.shape),
                    "dims":       str(list(da.dims)),
                    "units":      da.attrs.get("units", ""),
                    "long_name":  da.attrs.get("long_name", ""),
                    "count":      int(arr_valid.size),
                    "missing":    int(arr.size - arr_valid.size),
                    "missing_pct": round((arr.size - arr_valid.size) / arr.size * 100, 2),
                    "mean":       round(float(arr_valid.mean()), 4) if arr_valid.size else None,
                    "std":        round(float(arr_valid.std()),  4) if arr_valid.size else None,
                    "min":        round(float(arr_valid.min()),  4) if arr_valid.size else None,
                    "max":        round(float(arr_valid.max()),  4) if arr_valid.size else None,
                }

            ds.close()
            log(f"  ✓ {local_path.name}")

        except Exception as e:
            log(f"  [red]✗ 处理失败 {local_path.name}: {e}[/red]")

    # 保存 ZPJH 时间序列
    if zpjh_records:
        df_zpjh = pd.DataFrame(zpjh_records)
        zpjh_csv = output_dir / "zpjh_timeseries.csv"
        df_zpjh.to_csv(zpjh_csv, index=False, encoding="utf-8-sig")
        log(f"\n  ZPJH 时间序列已保存: {zpjh_csv} ({len(df_zpjh)} 条记录)")

    return stats, zpjh_records


# ── Step 5：生成 Markdown 报告 ────────────────────────────────────────────────

def generate_report(
    yyyymm:        str,
    mode:          str,
    bucket_struct: dict,
    download_results: list[dict],
    stats:         dict,
    zpjh_records:  list,
    output_dir:    Path,
    pressure_levels: list[int],
) -> Path:
    """生成完整的 Markdown 数据报告。"""
    log(f"\n[bold cyan]▶ Step 5: 生成数据报告[/bold cyan]")

    now = datetime.now(timezone.utc)
    year  = yyyymm[:4]
    month = yyyymm[4:6]

    # 统计下载
    total    = len(download_results)
    success  = sum(1 for r in download_results if r["status"] in ("success", "cached"))
    total_mb = sum(r["size_mb"] for r in download_results)

    # ZPJH 统计
    df_zpjh = pd.DataFrame(zpjh_records) if zpjh_records else pd.DataFrame()

    lines = []
    lines.append(f"# ERA5 数据下载报告")
    lines.append(f"")
    lines.append(f"| 项目 | 值 |")
    lines.append(f"|------|-----|")
    lines.append(f"| 生成时间 | {now.strftime('%Y-%m-%d %H:%M UTC')} |")
    lines.append(f"| 数据来源 | `s3://nsf-ncar-era5` (NSF NCAR, AWS us-east-1) |")
    pl_latest = ""
    for info in bucket_struct.values():
        if info.get("latest_date"):
            pl_latest = info["latest_date"]
            break
    lines.append(f"| 目标月份 | **{year} 年 {month} 月** |")
    if pl_latest:
        lines.append(f"| 最新可用日期（PL） | **{pl_latest[:4]}-{pl_latest[4:6]}-{pl_latest[6:]}** |")
    lines.append(f"| 下载模式 | `{mode}` |")
    lines.append(f"| 压力层 | {', '.join(str(l) for l in pressure_levels)} hPa |")
    lines.append(f"| 裁剪区域 | {REGION_BBOX['lat_min']}–{REGION_BBOX['lat_max']}°N, "
                 f"{REGION_BBOX['lon_min']}–{REGION_BBOX['lon_max']}°E |")
    lines.append(f"| ZPJH 坐标 | {ZPJH_LAT}°N, {ZPJH_LON}°E |")
    lines.append(f"| 文件总数 | {total} |")
    lines.append(f"| 成功/缓存 | {success} |")
    lines.append(f"| 数据总量 | {total_mb:.1f} MB |")
    lines.append(f"")

    # ── Bucket 结构 ──
    lines.append(f"---")
    lines.append(f"")
    lines.append(f"## 1. Bucket 结构（nsf-ncar-era5）")
    lines.append(f"")
    lines.append(f"| 域 | 可用月份数 | 最早 | 最新月份 | 最新日期 |")
    lines.append(f"|---|---|---|---|---|")
    for domain, info in sorted(bucket_struct.items()):
        ld = info.get("latest_date", "")
        fmt_ld = f"{ld[:4]}-{ld[4:6]}-{ld[6:]}" if ld else "-"
        lines.append(f"| `{domain}` | {info['months_available']} | {info['earliest']} | {info['latest']} | {fmt_ld} |")
    lines.append(f"")

    # ── 下载文件列表 ──
    lines.append(f"---")
    lines.append(f"")
    lines.append(f"## 2. 下载文件列表")
    lines.append(f"")
    lines.append(f"| 域 | 变量键 | 文件名 | 大小 (MB) | 状态 |")
    lines.append(f"|---|---|---|---|---|")
    for r in download_results:
        status_icon = {"success": "✅", "cached": "💾", "error": "❌", "dry_run": "🔍", "skip": "⏭"}.get(r["status"], "?")
        lines.append(f"| `{r['domain']}` | `{r['var_key']}` | `{r['filename']}` | {r['size_mb']:.1f} | {status_icon} {r['status']} |")
    lines.append(f"")

    # ── 变量说明 ──
    lines.append(f"---")
    lines.append(f"")
    lines.append(f"## 3. 变量说明")
    lines.append(f"")
    lines.append(f"### 3.1 压力层变量（levtype=pl）")
    lines.append(f"")
    lines.append(f"| short_name | ECMWF 编号 | 完整名称 | 单位 | 航空用途 |")
    lines.append(f"|---|---|---|---|---|")
    for key, meta in PL_VARIABLES.items():
        parts = key.split("_")
        ecmwf_id = f"{parts[0]}_{parts[1]}" if len(parts) >= 2 else key
        lines.append(f"| `{meta['short']}` | {ecmwf_id} | {meta['name']} | {meta['unit']} | {meta['aviation']} |")
    lines.append(f"")
    lines.append(f"**压力层（hPa）**: {', '.join(str(l) for l in pressure_levels)}")
    lines.append(f"")
    lines.append(f"### 3.2 地面层变量（levtype=sfc）")
    lines.append(f"")
    lines.append(f"| short_name | ECMWF 编号 | 完整名称 | 单位 | 航空用途 |")
    lines.append(f"|---|---|---|---|---|")
    for key, meta in SFC_VARIABLES.items():
        parts = key.split("_")
        ecmwf_id = f"{parts[0]}_{parts[1]}" if len(parts) >= 2 else key
        lines.append(f"| `{meta['short']}` | {ecmwf_id} | {meta['name']} | {meta['unit']} | {meta['aviation']} |")
    lines.append(f"")

    # ── 统计摘要 ──
    if stats:
        lines.append(f"---")
        lines.append(f"")
        lines.append(f"## 4. 数据统计摘要")
        lines.append(f"")
        lines.append(f"| 变量 | 域 | 形状 | 均值 | 标准差 | 最小 | 最大 | 缺测率 |")
        lines.append(f"|---|---|---|---|---|---|---|---|")
        for key, s in stats.items():
            lines.append(
                f"| `{s['variable']}` | {s['domain']} | {s['shape']} "
                f"| {s['mean']} | {s['std']} | {s['min']} | {s['max']} "
                f"| {s['missing_pct']}% |"
            )
        lines.append(f"")

    # ── ZPJH 时间序列摘要 ──
    if not df_zpjh.empty:
        lines.append(f"---")
        lines.append(f"")
        lines.append(f"## 5. ZPJH 机场坐标点时间序列摘要")
        lines.append(f"")
        lines.append(f"> 坐标: {ZPJH_LAT}°N, {ZPJH_LON}°E（西双版纳嘎洒国际机场）")
        lines.append(f"")
        lines.append(f"| 变量 | 均值 | 最小 | 最大 | 单位 |")
        lines.append(f"|---|---|---|---|---|")

        for var, grp in df_zpjh.groupby("var"):
            vals = grp["value"].dropna()
            unit = grp["unit"].iloc[0] if not grp.empty else ""
            if not vals.empty:
                lines.append(
                    f"| `{var}` | {vals.mean():.4f} | {vals.min():.4f} "
                    f"| {vals.max():.4f} | {unit} |"
                )
        lines.append(f"")

        # 取最后24小时样本
        lines.append(f"### 最新24条逐小时记录（2m温度示例）")
        lines.append(f"")
        t2_mask = df_zpjh["var"].str.contains("t", case=False, na=False) & (df_zpjh["domain"] == "sfc")
        df_t2 = df_zpjh[t2_mask].sort_values("time").tail(24)
        if not df_t2.empty:
            lines.append(f"| 时间(UTC) | 变量 | 值 | 单位 |")
            lines.append(f"|---|---|---|---|")
            for _, row in df_t2.iterrows():
                lines.append(f"| {row['time']} | `{row['var']}` | {row['value']:.4f} | {row['unit']} |")
        lines.append(f"")

    # ── 使用说明 ──
    lines.append(f"---")
    lines.append(f"")
    lines.append(f"## 6. 数据使用说明")
    lines.append(f"")
    lines.append(f"### 读取处理后的 NetCDF4 文件")
    lines.append(f"")
    lines.append(f"```python")
    lines.append(f"import xarray as xr")
    lines.append(f"import pandas as pd")
    lines.append(f"")
    lines.append(f"# 读取压力层温度（裁剪后）")
    lines.append(f"ds = xr.open_dataset('processed/proc_e5.oper.an.pl.128_130_t.*.nc')")
    lines.append(f"print(ds)")
    lines.append(f"")
    lines.append(f"# 提取 ZPJH 坐标点、850hPa 温度")
    lines.append(f"t850 = ds['T'].sel(")
    lines.append(f"    latitude={ZPJH_LAT},")
    lines.append(f"    longitude={ZPJH_LON},")
    lines.append(f"    level=850,")
    lines.append(f"    method='nearest'")
    lines.append(f")")
    lines.append(f"df = t850.to_dataframe().reset_index()")
    lines.append(f"print(df.head())")
    lines.append(f"")
    lines.append(f"# 读取 ZPJH 时间序列 CSV")
    lines.append(f"df_zpjh = pd.read_csv('zpjh_timeseries.csv', parse_dates=['time'])")
    lines.append(f"```")
    lines.append(f"")
    lines.append(f"### 注意事项")
    lines.append(f"")
    lines.append(f"- ERA5 数据延迟约 **90–95 天**（近实时版 ERA5T 约 5 天，但有小误差）")
    lines.append(f"- `nsf-ncar-era5` 数据格式为 CF-compliant NetCDF4，每文件含一个变量一个月")
    lines.append(f"- 压力层单位：温度 K（减 273.15 转 °C），风速 m/s，位势 m²/s²（除 9.80665 转 gpm）")
    lines.append(f"- 地面降水（tp）为累积量，需差分得小时降水率")
    lines.append(f"- 数据授权：CC-BY-4.0，引用格式：")
    lines.append(f"  > ECMWF ERA5 Reanalysis. NSF NCAR. Accessed via AWS S3 `nsf-ncar-era5`.")
    lines.append(f"")
    lines.append(f"---")
    lines.append(f"")
    lines.append(f"*本报告由 `era5_aws_downloader.py` 自动生成 · {now.strftime('%Y-%m-%d %H:%M UTC')}*")

    # 写入文件
    report_path = output_dir / f"era5_report_{yyyymm}.md"
    report_path.write_text("\n".join(lines), encoding="utf-8")
    log(f"  [green]✓ 报告已保存: {report_path}[/green]")
    return report_path


# ── 主流程 ────────────────────────────────────────────────────────────────────

def main():
    parser = argparse.ArgumentParser(
        description="从 AWS S3 (nsf-ncar-era5) 下载最新 ERA5 历史数据"
    )
    parser.add_argument(
        "--month", default=None,
        help="指定目标月份 YYYYMM（默认自动计算最新可用月份）"
    )
    parser.add_argument(
        "--mode", default="key5",
        choices=["key5", "full", "synoptic"],
        help="key5=关键5层, full=全量37层, synoptic=仅00/06/12/18z"
    )
    parser.add_argument(
        "--output", default="./era5_data",
        help="输出目录（默认: ./era5_data）"
    )
    parser.add_argument(
        "--dry-run", action="store_true",
        help="仅列出文件，不实际下载"
    )
    parser.add_argument(
        "--no-report", action="store_true",
        help="不生成 Markdown 报告"
    )
    args = parser.parse_args()

    if USE_RICH:
        console.print(Panel(
            "[bold white]ERA5 AWS S3 数据下载器[/bold white]\n"
            "数据源: s3://nsf-ncar-era5 (NSF NCAR, AWS us-east-1)\n"
            "覆盖范围: 1940年至今（延迟约90天）",
            style="bold blue",
        ))

    # 确定目标月份
    yyyymm = args.month if args.month else get_latest_available_month()
    log(f"\n目标月份: [bold yellow]{yyyymm}[/bold yellow]  "
        f"（自动计算: 今天 - 95天）" if not args.month else f"\n目标月份: [bold yellow]{yyyymm}[/bold yellow]（手动指定）")

    # 确定压力层
    if args.mode == "full":
        pressure_levels = ALL_PRESSURE_LEVELS
        log(f"压力层模式: 全量 {len(ALL_PRESSURE_LEVELS)} 层")
    else:
        pressure_levels = KEY_PRESSURE_LEVELS
        log(f"压力层模式: 关键 {len(KEY_PRESSURE_LEVELS)} 层 "
            f"({', '.join(str(l) for l in KEY_PRESSURE_LEVELS)} hPa)")

    output_dir = Path(args.output) / yyyymm
    log(f"输出目录: {output_dir}")

    # 创建 S3 客户端（匿名，无需 AWS 账号）
    s3 = get_s3_client()

    # Step 1: 探测结构
    bucket_struct = explore_bucket_structure(s3)

    # Step 2: 查找文件
    target_files = find_target_files(s3, yyyymm, args.mode)

    # Step 3: 下载
    download_results = download_files(
        s3, target_files, output_dir, dry_run=args.dry_run
    )

    # Step 4: 处理 NetCDF（非 dry_run 时）
    stats, zpjh_records = {}, []
    if not args.dry_run:
        stats, zpjh_records = process_netcdf(
            download_results, output_dir, args.mode, pressure_levels
        )

    # Step 5: 生成报告
    if not args.no_report:
        report_path = generate_report(
            yyyymm=yyyymm,
            mode=args.mode,
            bucket_struct=bucket_struct,
            download_results=download_results,
            stats=stats,
            zpjh_records=zpjh_records,
            output_dir=output_dir,
            pressure_levels=pressure_levels,
        )
        log(f"\n[bold green]✓ 全部完成！报告: {report_path}[/bold green]")

    if USE_RICH:
        console.print(Panel(
            f"输出目录: {output_dir}\n"
            f"处理文件: {len(download_results)} 个\n"
            f"ZPJH 记录: {len(zpjh_records)} 条",
            title="完成",
            style="green",
        ))


if __name__ == "__main__":
    main()