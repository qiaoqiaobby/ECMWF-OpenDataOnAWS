"""
download_from_report.py
=======================
自动探测 ECMWF 最新可用时次，交互式选择产品和步长，下载 GRIB2 文件，
并生成数据下载报告。

默认行为：探测最新时次 → 下载 HRES f000 → 生成下载报告。

用法:
    python scripts/download_from_report.py                  # 交互模式
    python scripts/download_from_report.py --product oper   # 直接指定
    python scripts/download_from_report.py --product oper --steps 0,6,12,24
    python scripts/download_from_report.py --all            # 下载全部产品
    python scripts/download_from_report.py --dry-run        # 只预览
"""

import sys
import argparse
import requests
from datetime import datetime, timedelta, timezone
from pathlib import Path

AWS_BASE = "https://ecmwf-forecasts.s3.eu-central-1.amazonaws.com"
BJT = timezone(timedelta(hours=8))

PRODUCTS = {
    "oper": {
        "name": "HRES 高分辨率确定性预报",
        "model": "ifs", "stream": "oper", "type": "fc",
        "size_hint": "~140 MB/步长",
        "steps_00_12": list(range(0, 145, 3)) + list(range(150, 361, 6)),
        "steps_06_18": list(range(0, 145, 3)),
    },
    "enfo": {
        "name": "ENS 集合概率预报",
        "model": "ifs", "stream": "enfo", "type": "ef",
        "size_hint": "~6.3 GB/步长",
        "steps_00_12": list(range(0, 145, 3)) + list(range(150, 361, 6)),
        "steps_06_18": list(range(0, 145, 3)),
    },
    "wave": {
        "name": "Wave 海浪预报",
        "model": "ifs", "stream": "wave", "type": "fc",
        "size_hint": "~10 MB/步长",
        "steps_00_12": list(range(0, 145, 3)) + list(range(150, 241, 6)),
        "steps_06_18": list(range(0, 145, 3)),
    },
    "aifs-single": {
        "name": "AIFS 单模型 AI 预报",
        "model": "aifs-single", "stream": "oper", "type": "fc",
        "size_hint": "~83 MB/步长",
        "steps_00_12": list(range(0, 361, 6)),
        "steps_06_18": list(range(0, 361, 6)),
    },
}

PRODUCT_ORDER = list(PRODUCTS.keys())


# ─── 工具函数 ──────────────────────────────────────────────────────────────────

def build_url(date_str: str, cycle_str: str, model: str,
              stream: str, step: int, type_str: str) -> str:
    fname = f"{date_str}{cycle_str}0000-{step}h-{stream}-{type_str}.grib2"
    return f"{AWS_BASE}/{date_str}/{cycle_str}z/{model}/0p25/{stream}/{fname}"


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


def find_latest_run() -> tuple[str, str] | None:
    print("  探测最新 ECMWF 运行时次...")
    now = datetime.now(timezone.utc)
    for offset_h in range(0, 72, 6):
        candidate = now - timedelta(hours=offset_h)
        cycle_h = (candidate.hour // 6) * 6
        run = candidate.replace(hour=cycle_h, minute=0, second=0, microsecond=0)
        date_str = run.strftime("%Y%m%d")
        cycle_str = f"{cycle_h:02d}"
        url = build_url(date_str, cycle_str, "ifs", "oper", 24, "fc")
        result = head_file(url)
        if result["ok"]:
            bjt = run.astimezone(BJT).strftime("%m-%d %H:%M BJT")
            print(f"  -> {date_str} {cycle_str}z (北京时间 {bjt})")
            return date_str, cycle_str
        else:
            print(f"  -> {date_str} {cycle_str}z: HTTP {result['status']}")
    return None


def fmt_size(size_bytes: int) -> str:
    mb = size_bytes / 1024 / 1024
    if mb >= 1024:
        return f"{mb / 1024:.1f} GB"
    return f"{mb:.1f} MB"


def download_one(url: str, dest: Path) -> dict:
    if dest.exists():
        return {"ok": True, "skipped": True, "size": dest.stat().st_size}
    try:
        r = requests.get(url, timeout=600, stream=True)
        if r.status_code != 200:
            return {"ok": False, "status": r.status_code}
        dest.parent.mkdir(parents=True, exist_ok=True)
        total = int(r.headers.get("Content-Length", 0))
        downloaded = 0
        with open(dest, "wb") as f:
            for chunk in r.iter_content(chunk_size=1024 * 1024):
                f.write(chunk)
                downloaded += len(chunk)
                if total > 0:
                    pct = downloaded / total * 100
                    print(f"\r    {pct:5.1f}%  "
                          f"({fmt_size(downloaded)} / {fmt_size(total)})",
                          end="", flush=True)
        print()
        return {"ok": True, "skipped": False, "size": downloaded}
    except Exception as e:
        print()
        return {"ok": False, "error": str(e)}


# ─── 交互选择 ─────────────────────────────────────────────────────────────────

def interactive_select_product() -> str:
    print("\n  可用产品:")
    print(f"  {'─' * 55}")
    for i, (key, cfg) in enumerate(PRODUCTS.items(), 1):
        print(f"  [{i}] {cfg['name']:<25} {cfg['size_hint']}")
    print(f"  {'─' * 55}")
    while True:
        try:
            choice = input(f"\n  选择产品 [1-{len(PRODUCTS)}]"
                          f"（默认 1 = HRES）: ").strip()
            if choice == "":
                return PRODUCT_ORDER[0]
            idx = int(choice) - 1
            if 0 <= idx < len(PRODUCT_ORDER):
                return PRODUCT_ORDER[idx]
        except (ValueError, EOFError):
            return PRODUCT_ORDER[0]
        print("  无效，请重试")


def interactive_select_steps(available_steps: list[int]) -> list[int]:
    steps_str = ", ".join(f"f{s:03d}" for s in available_steps[:15])
    if len(available_steps) > 15:
        steps_str += f" ... (共 {len(available_steps)} 个)"
    print(f"\n  可用步长: {steps_str}")
    print(f"  输入:  0        单个步长")
    print(f"         0,6,12   多个步长")
    print(f"         0-48     范围")
    print(f"         all      全部 ({len(available_steps)} 个)")
    while True:
        try:
            choice = input(f"\n  选择步长（默认 0）: ").strip()
            if choice == "":
                return [0]
            if choice.lower() == "all":
                return available_steps
            if "-" in choice and "," not in choice:
                lo, hi = choice.split("-")
                return [s for s in available_steps
                        if int(lo) <= s <= int(hi)]
            return [int(s.strip()) for s in choice.split(",")]
        except (ValueError, EOFError):
            return [0]
        print("  无效，请重试")


# ─── 下载报告生成 ─────────────────────────────────────────────────────────────

def generate_report(date_str: str, cycle_str: str,
                     downloaded: list[dict], out_dir: Path) -> str:
    run_utc = datetime.strptime(f"{date_str}{cycle_str}", "%Y%m%d%H").replace(
        tzinfo=timezone.utc)
    run_bjt = run_utc.astimezone(BJT).strftime("%Y-%m-%d %H:%M BJT")
    now_bjt = datetime.now(timezone.utc).astimezone(BJT).strftime(
        "%Y-%m-%d %H:%M BJT")

    lines = []
    lines.append(f"# ECMWF 数据下载报告")
    lines.append(f"")
    lines.append(f"> **运行时次**: {date_str} {cycle_str}z"
                 f"（北京时间 {run_bjt}）")
    lines.append(f">")
    lines.append(f"> **下载时间**: {now_bjt}")
    lines.append(f"")
    lines.append(f"---")
    lines.append(f"")

    total_size = sum(d["size"] for d in downloaded if d.get("size"))
    lines.append(f"## 总览")
    lines.append(f"")
    lines.append(f"| 指标 | 值 |")
    lines.append(f"|------|------|")
    lines.append(f"| 运行时次 | {date_str} {cycle_str}z（{run_bjt}）|")
    lines.append(f"| 下载文件数 | {len(downloaded)} |")
    lines.append(f"| 数据总量 | {fmt_size(total_size)} |")
    lines.append(f"| 保存目录 | `{out_dir}/` |")
    lines.append(f"")

    lines.append(f"## 文件清单")
    lines.append(f"")
    lines.append(f"| 产品 | 步长 | 有效时间 (BJT) | 文件大小 | 本地路径 |")
    lines.append(f"|------|------|----------------|----------|----------|")

    for d in downloaded:
        valid_utc = run_utc + timedelta(hours=d["step"])
        valid_bjt = valid_utc.astimezone(BJT).strftime("%m-%d %H:%M")
        name = PRODUCTS.get(d["product"], {}).get("name", d["product"])
        size = fmt_size(d["size"]) if d.get("size") else "—"
        status = "已存在" if d.get("skipped") else ""
        lines.append(f"| {name} | f{d['step']:03d} | {valid_bjt} "
                     f"| {size} | `{d['dest']}` |")
    lines.append(f"")
    lines.append(f"---")
    lines.append(f"")
    lines.append(f"*由 download_from_report.py 自动生成*")
    lines.append(f"")

    return "\n".join(lines)


# ─── 主流程 ───────────────────────────────────────────────────────────────────

def main():
    parser = argparse.ArgumentParser(
        description="探测最新 ECMWF 数据并下载 GRIB2 文件"
    )
    parser.add_argument("--date",    help="指定日期 YYYYMMDD")
    parser.add_argument("--cycle",   help="指定时次 00/06/12/18")
    parser.add_argument("--product", default=None,
                        choices=PRODUCT_ORDER,
                        help="产品类型（默认交互 / HRES）")
    parser.add_argument("--steps",   default=None,
                        help="步长（默认 0）")
    parser.add_argument("--all",     action="store_true",
                        help="下载全部产品全部步长")
    parser.add_argument("-o", "--output-dir", default="download",
                        help="下载目录（默认 download/）")
    parser.add_argument("--dry-run", action="store_true",
                        help="只预览，不下载")
    args = parser.parse_args()

    print(f"\n  ECMWF 数据下载工具")

    # Step 1: 确定时次
    if args.date and args.cycle:
        date_str, cycle_str = args.date, args.cycle
    else:
        run = find_latest_run()
        if not run:
            print("  未找到可用运行")
            sys.exit(1)
        date_str, cycle_str = run

    cycle_int = int(cycle_str)

    # Step 2: 确定产品
    if args.all:
        selected_products = PRODUCT_ORDER
    elif args.product:
        selected_products = [args.product]
    elif sys.stdin.isatty():
        selected_products = [interactive_select_product()]
    else:
        selected_products = ["oper"]

    # Step 3: 确定步长，构建下载列表
    download_list = []

    for prod_key in selected_products:
        cfg = PRODUCTS[prod_key]
        if cycle_int in (0, 12):
            avail_steps = cfg["steps_00_12"]
        else:
            avail_steps = cfg["steps_06_18"]

        if args.all:
            steps = avail_steps
        elif args.steps:
            steps = [int(s) for s in args.steps.split(",")]
        elif sys.stdin.isatty() and not args.product and len(selected_products) == 1:
            steps = interactive_select_steps(avail_steps)
        else:
            steps = [0]

        for step in steps:
            if step not in avail_steps:
                continue
            url = build_url(date_str, cycle_str,
                            cfg["model"], cfg["stream"],
                            step, cfg["type"])
            fname = url.rsplit("/", 1)[-1]
            download_list.append({
                "product": prod_key,
                "step": step,
                "url": url,
                "filename": fname,
            })

    if not download_list:
        print("  没有匹配的文件")
        sys.exit(0)

    # 显示计划
    run_bjt = datetime.strptime(f"{date_str}{cycle_str}", "%Y%m%d%H").replace(
        tzinfo=timezone.utc).astimezone(BJT).strftime("%m-%d %H:%M")

    print(f"\n  {'=' * 60}")
    print(f"  时次: {date_str} {cycle_str}z (北京时间 {run_bjt})")
    print(f"  文件: {len(download_list)} 个")
    print(f"  {'─' * 60}")
    for d in download_list:
        name = PRODUCTS[d["product"]]["name"]
        print(f"    f{d['step']:03d}  {name}")
    print(f"  {'─' * 60}")
    print(f"  保存: {args.output_dir}/")
    print(f"  {'=' * 60}")

    if args.dry_run:
        print("\n  [dry-run] 预览完成。\n")
        return

    if sys.stdin.isatty() and len(download_list) > 1:
        confirm = input(f"\n  确认下载 {len(download_list)} 个文件？[Y/n] ").strip()
        if confirm.lower() in ("n", "no"):
            print("  已取消")
            return

    # Step 4: 下载
    out_dir = Path(args.output_dir)
    results = []

    for i, d in enumerate(download_list, 1):
        dest = out_dir / d["product"] / d["filename"]
        print(f"\n  [{i}/{len(download_list)}] "
              f"{d['product']}/f{d['step']:03d}")

        result = download_one(d["url"], dest)

        entry = {**d, "dest": str(dest),
                 "ok": result["ok"],
                 "skipped": result.get("skipped", False),
                 "size": result.get("size", 0)}
        results.append(entry)

        if result["ok"]:
            tag = "已存在" if result["skipped"] else "OK"
            print(f"    [{tag}] {fmt_size(result['size'])}  {dest}")
        else:
            err = result.get("status", result.get("error", ""))
            print(f"    [失败] {err}")

    # Step 5: 生成报告
    ok_results = [r for r in results if r["ok"]]
    if ok_results:
        report = generate_report(date_str, cycle_str, ok_results, out_dir)
        report_path = out_dir / f"download_{date_str}_{cycle_str}z.md"
        report_path.parent.mkdir(parents=True, exist_ok=True)
        with open(report_path, "w", encoding="utf-8") as f:
            f.write(report)

    total_size = sum(r.get("size", 0) for r in results if r["ok"])
    ok_count = sum(1 for r in results if r["ok"] and not r["skipped"])
    skip_count = sum(1 for r in results if r.get("skipped"))
    fail_count = sum(1 for r in results if not r["ok"])

    print(f"\n  {'=' * 60}")
    print(f"  {ok_count} 下载 / {skip_count} 已存在 / {fail_count} 失败")
    print(f"  数据量: {fmt_size(total_size)}")
    if ok_results:
        print(f"  报告: {report_path}")
    print(f"  {'=' * 60}\n")


if __name__ == "__main__":
    main()
