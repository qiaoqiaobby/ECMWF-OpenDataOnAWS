"""
china_upperair.py
=================
下载 ECMWF IFS 高空数据（压力层 levtype=pl），裁剪中国区域，
提取 ZPJH 西双版纳机场各层气象要素，输出高空风温简报。

三步流程:
    1. 下载全球 GRIB2 文件（~140 MB/步长）
    2. 筛选压力层 + 裁剪中国区域（15-55°N, 70-140°E）→ 保存 NetCDF
    3. 提取 ZPJH (22.00°N, 100.75°E) 各层数据 → 输出高空简报

压力层参数（9 变量 × 14 层）:
    gh(位势高度), t(温度), u(U风), v(V风), q(比湿),
    r(相对湿度), w(垂直速度), vo(涡度), d(散度)

14 层（hPa）: 1000,925,850,700,600,500,400,300,250,200,150,100,50,10

依赖:
    pip install requests xarray cfgrib eccodes netCDF4
    # Windows: conda install -c conda-forge eccodes cfgrib xarray netCDF4

用法:
    python scripts/china_upperair.py                       # 自动最新时次
    python scripts/china_upperair.py --date 20260602 --cycle 00
    python scripts/china_upperair.py --steps 0,6,12,24,48
    python scripts/china_upperair.py --download-only       # 只下载
    python scripts/china_upperair.py --keep-global         # 保留全球文件
"""

import os
import sys
import math
import argparse
import requests
from datetime import datetime, timedelta, timezone
from pathlib import Path

# ─── 配置 ─────────────────────────────────────────────────────────────────────

AWS_BASE = "https://ecmwf-forecasts.s3.eu-central-1.amazonaws.com"
BJT = timezone(timedelta(hours=8))

CHINA_LAT_RANGE = (55, 15)
CHINA_LON_RANGE = (70, 140)

ZPJH_LAT = 22.00
ZPJH_LON = 100.75
ZPJH_ICAO = "ZPJH"
ZPJH_NAME = "西双版纳嘎洒机场"

PRESSURE_LEVELS = [1000, 925, 850, 700, 600, 500, 400, 300, 250, 200, 150, 100, 50, 10]

PL_PARAMS = {
    "gh":  {"name": "Geopotential height",  "unit": "gpm",   "aviation": "高度层"},
    "t":   {"name": "Temperature",           "unit": "K",     "aviation": "温度"},
    "u":   {"name": "U wind",                "unit": "m/s",   "aviation": "风"},
    "v":   {"name": "V wind",                "unit": "m/s",   "aviation": "风"},
    "q":   {"name": "Specific humidity",     "unit": "kg/kg", "aviation": "积冰"},
    "r":   {"name": "Relative humidity",     "unit": "%",     "aviation": "云/冰"},
    "w":   {"name": "Vertical velocity",     "unit": "Pa/s",  "aviation": "颠簸"},
    "vo":  {"name": "Vorticity",             "unit": "s⁻¹",  "aviation": "气旋"},
    "d":   {"name": "Divergence",            "unit": "s⁻¹",  "aviation": "辐散"},
}

DEFAULT_STEPS = [0, 6, 12, 24, 48]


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
        r = requests.get(url, timeout=600, stream=True)
        if r.status_code != 200:
            print(f"HTTP {r.status_code}")
            return False
        total = int(r.headers.get("Content-Length", 0))
        downloaded = 0
        with open(dest, "wb") as f:
            for chunk in r.iter_content(chunk_size=1024 * 1024):
                f.write(chunk)
                downloaded += len(chunk)
                if total > 0:
                    pct = downloaded / total * 100
                    print(f"\r    下载 {dest.name} ... {pct:.0f}%", end="", flush=True)
        size_mb = dest.stat().st_size / 1024 / 1024
        print(f"\r    下载 {dest.name} ... {size_mb:.1f} MB  OK")
        return True
    except Exception as e:
        print(f"\n    下载失败: {e}")
        return False


def wind_dir_speed(u: float, v: float) -> tuple[int, int]:
    speed_ms = math.sqrt(u**2 + v**2)
    speed_kt = int(round(speed_ms * 1.94384))
    if speed_kt == 0:
        return 0, 0
    direction = (270 - math.degrees(math.atan2(v, u))) % 360
    direction = int(round(direction / 10) * 10) % 360
    if direction == 0:
        direction = 360
    return direction, speed_kt


# ─── GRIB2 → 中国区 NetCDF ───────────────────────────────────────────────────

def extract_china_pl(grib_path: Path, nc_path: Path) -> bool:
    """从全球 GRIB2 中提取中国区压力层数据，保存为 NetCDF。"""
    try:
        import xarray as xr
    except ImportError:
        print("  [错误] 需要: pip install xarray cfgrib eccodes netCDF4")
        return False

    try:
        ds = xr.open_dataset(
            grib_path,
            engine="cfgrib",
            backend_kwargs={
                "indexpath": "",
                "filter_by_keys": {"typeOfLevel": "isobaricInhPa"},
            },
        )
    except Exception as e:
        print(f"    [警告] 无法解析压力层数据: {e}")
        return False

    lat_s, lat_n = CHINA_LAT_RANGE
    lon_w, lon_e = CHINA_LON_RANGE
    china = ds.sel(
        latitude=slice(lat_s, lat_n),
        longitude=slice(lon_w, lon_e),
    )

    china.to_netcdf(nc_path)
    size_mb = nc_path.stat().st_size / 1024 / 1024
    n_vars = len(china.data_vars)
    n_levels = len(china.coords.get("isobaricInhPa", []))
    lat_size = len(china.coords.get("latitude", []))
    lon_size = len(china.coords.get("longitude", []))
    print(f"    中国区 PL: {n_vars} 变量 × {n_levels} 层 × "
          f"{lat_size}×{lon_size} 网格 → {size_mb:.1f} MB")

    ds.close()
    return True


# ─── ZPJH 各层提取 ───────────────────────────────────────────────────────────

def extract_zpjh_profile(grib_path: Path, step: int) -> dict | None:
    """从 GRIB2 提取 ZPJH 各压力层数据。"""
    try:
        import xarray as xr
    except ImportError:
        return None

    try:
        ds = xr.open_dataset(
            grib_path,
            engine="cfgrib",
            backend_kwargs={
                "indexpath": "",
                "filter_by_keys": {"typeOfLevel": "isobaricInhPa"},
            },
        )
    except Exception:
        return None

    zpjh = ds.sel(latitude=ZPJH_LAT, longitude=ZPJH_LON, method="nearest")

    levels = sorted(zpjh.coords["isobaricInhPa"].values, reverse=True)

    profile = {"step": step, "levels": []}
    for lev in levels:
        point = zpjh.sel(isobaricInhPa=lev)
        layer = {"pressure": float(lev)}

        for var in ds.data_vars:
            try:
                val = float(point[var].values)
                layer[var] = val
            except (KeyError, ValueError, TypeError):
                pass

        profile["levels"].append(layer)

    ds.close()
    return profile


# ─── 高空简报 ─────────────────────────────────────────────────────────────────

def format_upperair_briefing(date_str: str, cycle_str: str,
                              profiles: list[dict]) -> str:
    run_utc = datetime.strptime(f"{date_str}{cycle_str}", "%Y%m%d%H").replace(
        tzinfo=timezone.utc)
    run_bjt = run_utc.astimezone(BJT).strftime("%m-%d %H:%M BJT")

    lines = []
    lines.append("")
    lines.append("=" * 80)
    lines.append(f"  {ZPJH_ICAO} {ZPJH_NAME} — ECMWF IFS 高空风温简报")
    lines.append(f"  数据来源: IFS HRES {date_str} {cycle_str}z (AWS)")
    lines.append(f"  运行时间: {run_bjt}")
    lines.append(f"  网格点: {ZPJH_LAT}°N, {ZPJH_LON}°E")
    lines.append("=" * 80)

    for prof in profiles:
        step = prof["step"]
        valid_utc = run_utc + timedelta(hours=step)
        valid_bjt = valid_utc.astimezone(BJT).strftime("%m-%d %H:%M BJT")

        lines.append("")
        lines.append(f"  ─── f{step:03d}  有效时间: {valid_bjt} ───")
        lines.append("")
        lines.append(f"  {'层(hPa)':>8}  {'高度(m)':>8}  {'温度(°C)':>9}  "
                     f"{'风向':>4}  {'风速':>6}  {'湿度(%)':>7}  {'W(Pa/s)':>8}")
        lines.append(f"  {'─'*8}  {'─'*8}  {'─'*9}  {'─'*4}  {'─'*6}  {'─'*7}  {'─'*8}")

        for layer in prof["levels"]:
            p = layer["pressure"]

            gh_val = layer.get("gh", layer.get("z", 0))
            height_m = int(gh_val) if gh_val < 100000 else int(gh_val / 9.80665)

            t_k = layer.get("t", 273.15)
            t_c = t_k - 273.15

            u_val = layer.get("u", 0)
            v_val = layer.get("v", 0)
            w_dir, w_spd = wind_dir_speed(u_val, v_val)
            dir_str = f"{w_dir:3d}°" if w_spd > 0 else " VRB"

            r_val = layer.get("r", 0)
            rh = r_val if r_val > 1 else r_val * 100

            w_val = layer.get("w", 0)

            lines.append(
                f"  {p:8.0f}  {height_m:8d}  {t_c:8.1f}°  "
                f"{dir_str}  {w_spd:4d}kt  {rh:6.0f}%  {w_val:8.3f}"
            )

    lines.append("")
    lines.append("=" * 80)
    lines.append(f"  航空气象参考层: 850(低空) 700(中低空) 500(中空) "
                 f"300(高空) 200(急流层)")
    lines.append(f"  W>0 下沉, W<0 上升 | 湿度>70% 注意云层/积冰")
    lines.append("=" * 80)
    lines.append("")

    return "\n".join(lines)


# ─── 主流程 ───────────────────────────────────────────────────────────────────

def main():
    parser = argparse.ArgumentParser(
        description="下载 ECMWF IFS 压力层数据（中国区）+ ZPJH 高空简报"
    )
    parser.add_argument("--date", help="指定日期 YYYYMMDD")
    parser.add_argument("--cycle", help="指定时次 00/06/12/18")
    parser.add_argument("--steps", default=None,
                        help="预报步长，逗号分隔（默认 0,6,12,24,48）")
    parser.add_argument("--output-dir", default="china_pl_data",
                        help="输出目录（默认 china_pl_data/）")
    parser.add_argument("--download-only", action="store_true",
                        help="只下载 GRIB2，不裁剪不解析")
    parser.add_argument("--keep-global", action="store_true",
                        help="保留全球 GRIB2 文件（默认裁剪后删除以省空间）")
    args = parser.parse_args()

    print(f"\n  ECMWF IFS 压力层数据 — 中国区下载 + {ZPJH_ICAO} 高空简报")
    print(f"  区域: {CHINA_LAT_RANGE[1]}-{CHINA_LAT_RANGE[0]}°N, "
          f"{CHINA_LON_RANGE[0]}-{CHINA_LON_RANGE[1]}°E")
    print(f"  参数: {len(PL_PARAMS)} 变量 × {len(PRESSURE_LEVELS)} 层\n")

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
    global_dir = out_dir / "global"
    global_dir.mkdir(exist_ok=True)

    # Step 1: 下载
    print(f"\n  [1/3] 下载 {len(steps)} 个步长的全球 GRIB2 ...")
    downloaded = []
    for step in steps:
        url = build_url(date_str, cycle_str, step)
        dest = global_dir / f"oper_f{step:03d}.grib2"
        if download_file(url, dest):
            downloaded.append((step, dest))

    if not downloaded:
        print("  没有成功下载的文件")
        sys.exit(1)
    print(f"  下载完成: {len(downloaded)} / {len(steps)}")

    if args.download_only:
        print(f"  文件保存在: {global_dir}/")
        return

    # Step 2: 裁剪中国区 + 保存 NetCDF
    print(f"\n  [2/3] 裁剪中国区压力层数据 → NetCDF ...")
    nc_files = []
    for step, grib_path in downloaded:
        nc_path = out_dir / f"china_pl_{date_str}_{cycle_str}z_f{step:03d}.nc"
        if extract_china_pl(grib_path, nc_path):
            nc_files.append(nc_path)

        if not args.keep_global:
            grib_path.unlink(missing_ok=True)

    if not args.keep_global and not any(global_dir.iterdir()):
        global_dir.rmdir()

    # Step 3: ZPJH 高空简报
    print(f"\n  [3/3] 提取 {ZPJH_ICAO} 各层数据 ...")
    profiles = []
    for step, grib_path in downloaded:
        nc_path = out_dir / f"china_pl_{date_str}_{cycle_str}z_f{step:03d}.nc"
        source = nc_path if nc_path.exists() else grib_path
        if not source.exists():
            continue

        if source.suffix == ".nc":
            try:
                import xarray as xr
                ds = xr.open_dataset(source)
                zpjh = ds.sel(latitude=ZPJH_LAT, longitude=ZPJH_LON, method="nearest")
                levels = sorted(zpjh.coords["isobaricInhPa"].values, reverse=True)
                prof = {"step": step, "levels": []}
                for lev in levels:
                    point = zpjh.sel(isobaricInhPa=lev)
                    layer = {"pressure": float(lev)}
                    for var in ds.data_vars:
                        try:
                            layer[var] = float(point[var].values)
                        except (KeyError, ValueError, TypeError):
                            pass
                    prof["levels"].append(layer)
                profiles.append(prof)
                ds.close()
                print(f"    f{step:03d}: {len(prof['levels'])} 层")
            except Exception as e:
                print(f"    f{step:03d}: 提取失败 - {e}")
        else:
            prof = extract_zpjh_profile(source, step)
            if prof:
                profiles.append(prof)
                print(f"    f{step:03d}: {len(prof['levels'])} 层")

    if profiles:
        briefing = format_upperair_briefing(date_str, cycle_str, profiles)
        print(briefing)

        briefing_file = out_dir / f"zpjh_upperair_{date_str}_{cycle_str}z.txt"
        with open(briefing_file, "w", encoding="utf-8") as f:
            f.write(briefing)
        print(f"  高空简报已保存: {briefing_file}")

    if nc_files:
        total_mb = sum(f.stat().st_size / 1024 / 1024 for f in nc_files)
        print(f"  中国区 NetCDF: {len(nc_files)} 个文件，共 {total_mb:.1f} MB")
        print(f"  输出目录: {out_dir}/")


if __name__ == "__main__":
    main()
