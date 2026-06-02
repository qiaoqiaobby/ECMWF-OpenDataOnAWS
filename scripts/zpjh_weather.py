"""
zpjh_weather.py
===============
ZPJH 西双版纳机场 — ECMWF 航空气象数据一键获取脚本。

自动探测最新可用时次，下载 IFS HRES GRIB2 文件，
提取 ZPJH 机场最近网格点的气象要素，输出航空气象简报。

机场信息:
    ICAO: ZPJH (西双版纳嘎洒机场)
    坐标: N21.97° E100.76°  海拔: 523m
    最近网格点 (0.25°): 22.00°N, 100.75°E

依赖:
    pip install requests xarray cfgrib eccodes
    # Windows 建议: conda install -c conda-forge eccodes cfgrib xarray

用法:
    python scripts/zpjh_weather.py                    # 自动探测最新时次
    python scripts/zpjh_weather.py --date 20260602 --cycle 00
    python scripts/zpjh_weather.py --steps 0,6,12,24,48
    python scripts/zpjh_weather.py --download-only     # 只下载不解析
"""

import os
import sys
import math
import argparse
import requests
from datetime import datetime, timedelta, timezone
from pathlib import Path

# ─── ZPJH 机场配置 ────────────────────────────────────────────────────────────

ZPJH_LAT = 21.97
ZPJH_LON = 100.76
ZPJH_ELEV = 523
ZPJH_NAME = "西双版纳嘎洒机场"
ZPJH_ICAO = "ZPJH"

GRID_LAT = 22.00
GRID_LON = 100.75

BJT = timezone(timedelta(hours=8))
AWS_BASE = "https://ecmwf-forecasts.s3.eu-central-1.amazonaws.com"

DEFAULT_STEPS = [0, 3, 6, 9, 12, 15, 18, 21, 24, 30, 36, 42, 48]

AVIATION_PARAMS = {
    "sfc": ["10u", "10v", "10fg", "2t", "2d", "msl", "tp", "tcc", "sp", "mucape"],
    "pl":  ["gh", "t", "u", "v", "r", "w"],
}

AVIATION_PL_LEVELS = [850, 700, 500, 300]


# ─── 工具函数 ──────────────────────────────────────────────────────────────────

def head_file(url: str, timeout: int = 15) -> dict:
    try:
        r = requests.head(url, timeout=timeout, allow_redirects=True)
        return {
            "ok": r.status_code == 200,
            "status": r.status_code,
            "size_mb": int(r.headers.get("Content-Length", 0)) / 1024 / 1024,
        }
    except Exception as e:
        return {"ok": False, "status": 0, "error": str(e), "size_mb": 0}


def build_url(date_str: str, cycle_str: str, step: int) -> str:
    fname = f"{date_str}{cycle_str}0000-{step}h-oper-fc.grib2"
    return f"{AWS_BASE}/{date_str}/{cycle_str}z/ifs/0p25/oper/{fname}"


def find_latest_run() -> tuple[str, str] | None:
    print("  探测最新 ECMWF 运行时次...")
    now = datetime.now(timezone.utc)
    for offset_h in range(0, 72, 6):
        candidate = now - timedelta(hours=offset_h)
        cycle_h = (candidate.hour // 6) * 6
        run = candidate.replace(hour=cycle_h, minute=0, second=0, microsecond=0)
        date_str = run.strftime("%Y%m%d")
        cycle_str = f"{cycle_h:02d}"
        url = build_url(date_str, cycle_str, 24)
        result = head_file(url)
        if result["ok"]:
            print(f"  -> 最新运行: {date_str} {cycle_str}z")
            return date_str, cycle_str
        else:
            print(f"  -> {date_str} {cycle_str}z: HTTP {result['status']}")
    return None


def download_file(url: str, dest: Path) -> bool:
    if dest.exists():
        print(f"    [跳过] {dest.name} 已存在")
        return True
    try:
        print(f"    下载 {dest.name} ...", end=" ", flush=True)
        r = requests.get(url, timeout=300, stream=True)
        if r.status_code != 200:
            print(f"HTTP {r.status_code}")
            return False
        with open(dest, "wb") as f:
            for chunk in r.iter_content(chunk_size=1024 * 1024):
                f.write(chunk)
        size_mb = dest.stat().st_size / 1024 / 1024
        print(f"{size_mb:.1f} MB")
        return True
    except Exception as e:
        print(f"失败: {e}")
        return False


def wind_dir_speed(u: float, v: float) -> tuple[int, int]:
    """U/V 分量 → 风向(度) + 风速(kt)。"""
    speed_ms = math.sqrt(u**2 + v**2)
    speed_kt = int(round(speed_ms * 1.94384))
    if speed_kt == 0:
        return 0, 0
    direction = (270 - math.degrees(math.atan2(v, u))) % 360
    direction = int(round(direction / 10) * 10) % 360
    if direction == 0:
        direction = 360
    return direction, speed_kt


# ─── GRIB2 解析 ──────────────────────────────────────────────────────────────

def extract_zpjh_data(grib_path: Path, step: int) -> dict | None:
    """从 GRIB2 文件提取 ZPJH 网格点的航空气象要素。"""
    try:
        import xarray as xr
    except ImportError:
        print("  [错误] 需要安装 xarray 和 cfgrib: pip install xarray cfgrib eccodes")
        return None

    result = {"step": step}

    try:
        datasets = xr.open_datasets(
            grib_path,
            engine="cfgrib",
            backend_kwargs={"indexpath": ""},
        )
    except Exception as e:
        print(f"  [警告] 无法解析 {grib_path.name}: {e}")
        return None

    for ds in datasets:
        for var_name in ds.data_vars:
            try:
                da = ds[var_name]
                if "latitude" in da.dims and "longitude" in da.dims:
                    val = da.sel(
                        latitude=GRID_LAT,
                        longitude=GRID_LON,
                        method="nearest",
                    )
                    if "isobaricInhPa" in val.dims:
                        for lev in AVIATION_PL_LEVELS:
                            try:
                                v = float(val.sel(isobaricInhPa=lev).values)
                                result[f"{var_name}_{lev}"] = v
                            except (KeyError, ValueError):
                                pass
                    else:
                        result[var_name] = float(val.values)
            except Exception:
                pass

    return result if len(result) > 1 else None


# ─── 气象简报 ─────────────────────────────────────────────────────────────────

def format_briefing(date_str: str, cycle_str: str,
                     data_list: list[dict]) -> str:
    run_utc = datetime.strptime(f"{date_str}{cycle_str}", "%Y%m%d%H").replace(
        tzinfo=timezone.utc)
    run_bjt = run_utc.astimezone(BJT).strftime("%m-%d %H:%M BJT")

    lines = []
    lines.append("")
    lines.append("=" * 66)
    lines.append(f"  {ZPJH_ICAO} {ZPJH_NAME} ECMWF 航空气象简报")
    lines.append(f"  数据来源: IFS HRES {date_str} {cycle_str}z (AWS)")
    lines.append(f"  运行时间: {run_bjt}")
    lines.append(f"  网格点: {GRID_LAT}°N, {GRID_LON}°E (距机场 ~4km)")
    lines.append("=" * 66)
    lines.append("")
    lines.append(f"{'步长':<6} {'有效时间(BJT)':<17} {'风向':>4} {'风速':>5} "
                 f"{'阵风':>5} {'温度':>5} {'露点':>5} {'气压':>8} "
                 f"{'降水':>5} {'云量':>5}")
    lines.append("─" * 78)

    for d in data_list:
        step = d["step"]
        valid_utc = run_utc + timedelta(hours=step)
        valid_bjt = valid_utc.astimezone(BJT).strftime("%m-%d %H:%M")

        u10 = d.get("u10", d.get("10u", 0))
        v10 = d.get("v10", d.get("10v", 0))
        wind_dir, wind_spd = wind_dir_speed(u10, v10)

        gust_ms = d.get("i10fg", d.get("10fg", 0))
        gust_kt = int(round(gust_ms * 1.94384)) if gust_ms else 0

        t2m_k = d.get("t2m", d.get("2t", 273.15))
        d2m_k = d.get("d2m", d.get("2d", 273.15))
        t2m_c = t2m_k - 273.15
        d2m_c = d2m_k - 273.15

        msl_pa = d.get("msl", 101325)
        msl_hpa = msl_pa / 100

        tp_m = d.get("tp", 0)
        tp_mm = tp_m * 1000 if tp_m < 1 else tp_m

        tcc_frac = d.get("tcc", 0)
        tcc_pct = int(tcc_frac * 100) if tcc_frac <= 1 else int(tcc_frac)

        wind_str = f"{wind_dir:3d}°" if wind_spd > 0 else " VRB"
        gust_str = f"{gust_kt:3d}kt" if gust_kt >= 10 else "    —"

        lines.append(
            f"f{step:03d}   {valid_bjt:<17} {wind_str} {wind_spd:3d}kt "
            f"{gust_str} {t2m_c:4.0f}°C {d2m_c:4.0f}°C "
            f"{msl_hpa:6.0f}hPa {tp_mm:4.1f}mm {tcc_pct:4d}%"
        )

    lines.append("")
    return "\n".join(lines)


# ─── 主流程 ───────────────────────────────────────────────────────────────────

def main():
    parser = argparse.ArgumentParser(
        description=f"{ZPJH_ICAO} {ZPJH_NAME} ECMWF 航空气象数据获取"
    )
    parser.add_argument("--date", help="指定日期 YYYYMMDD")
    parser.add_argument("--cycle", help="指定时次 00/06/12/18")
    parser.add_argument("--steps", default=None,
                        help="预报步长，逗号分隔（默认 0,3,6,...,48）")
    parser.add_argument("--download-only", action="store_true",
                        help="只下载 GRIB2 文件，不解析")
    parser.add_argument("--output-dir", default="zpjh_data",
                        help="GRIB2 下载目录（默认 zpjh_data/）")
    args = parser.parse_args()

    print(f"\n  {ZPJH_ICAO} {ZPJH_NAME} — ECMWF 航空气象数据")
    print(f"  坐标: {ZPJH_LAT}°N {ZPJH_LON}°E  海拔: {ZPJH_ELEV}m\n")

    if args.date and args.cycle:
        date_str, cycle_str = args.date, args.cycle
    else:
        run = find_latest_run()
        if not run:
            print("  无法找到可用运行")
            sys.exit(1)
        date_str, cycle_str = run

    steps = DEFAULT_STEPS
    if args.steps:
        steps = [int(s) for s in args.steps.split(",")]

    out_dir = Path(args.output_dir)
    out_dir.mkdir(exist_ok=True)

    print(f"\n  下载 {len(steps)} 个步长的 GRIB2 文件...")
    downloaded = []
    for step in steps:
        url = build_url(date_str, cycle_str, step)
        dest = out_dir / f"oper_f{step:03d}.grib2"
        if download_file(url, dest):
            downloaded.append((step, dest))

    if not downloaded:
        print("  没有成功下载的文件")
        sys.exit(1)

    print(f"\n  成功下载 {len(downloaded)} / {len(steps)} 个文件")

    if args.download_only:
        print(f"  文件保存在: {out_dir}/")
        return

    print(f"\n  解析 GRIB2 并提取 ZPJH 网格点数据...")
    data_list = []
    for step, path in downloaded:
        d = extract_zpjh_data(path, step)
        if d:
            data_list.append(d)
            print(f"    f{step:03d}: {len(d)-1} 个变量")
        else:
            print(f"    f{step:03d}: 解析失败")

    if data_list:
        briefing = format_briefing(date_str, cycle_str, data_list)
        print(briefing)

        briefing_file = out_dir / f"zpjh_{date_str}_{cycle_str}z.txt"
        with open(briefing_file, "w", encoding="utf-8") as f:
            f.write(briefing)
        print(f"  简报已保存: {briefing_file}")
    else:
        print("  没有成功解析的数据（请确认 cfgrib/eccodes 已安装）")


if __name__ == "__main__":
    main()
