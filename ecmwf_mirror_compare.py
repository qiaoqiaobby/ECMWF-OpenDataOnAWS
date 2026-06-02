"""
ecmwf_mirror_compare.py
=======================
对比 ECMWF 开放数据四家镜像源的数据可用性与响应速度，
输出 Markdown 对比报告，帮助决策"优先取哪家"。

四家数据源:
  - AWS          https://ecmwf-forecasts.s3.eu-central-1.amazonaws.com
  - ECMWF 官方   https://data.ecmwf.int/forecasts
  - Azure        https://ai4edataeuwest.blob.core.windows.net/ecmwf
  - Google Cloud https://storage.googleapis.com/ecmwf-opendata

运行环境: Python 3.10+
安装依赖: pip install requests

用法:
    python ecmwf_mirror_compare.py                        # 自动探测最新时次
    python ecmwf_mirror_compare.py --date 20260602 --cycle 00
    python ecmwf_mirror_compare.py -o compare.md
"""

import requests
import sys
import argparse
import time
from datetime import datetime, timedelta, timezone
from concurrent.futures import ThreadPoolExecutor, as_completed

# ─── 四家数据源 ───────────────────────────────────────────────────────────────

SOURCES = {
    "AWS":    "https://ecmwf-forecasts.s3.eu-central-1.amazonaws.com",
    "ECMWF":  "https://data.ecmwf.int/forecasts",
    "Azure":  "https://ai4edataeuwest.blob.core.windows.net/ecmwf",
    "Google": "https://storage.googleapis.com/ecmwf-opendata",
}

SOURCE_LABELS = {
    "AWS":    "AWS S3（法兰克福）",
    "ECMWF":  "ECMWF 官方",
    "Azure":  "Azure Blob（西欧）",
    "Google": "Google Cloud Storage",
}

# ─── 探测文件模板 ─────────────────────────────────────────────────────────────

STREAMS = {
    "oper": {"type": "fc", "desc": "HRES 确定性预报"},
    "enfo": {"type": "ef", "desc": "ENS 集合预报"},
    "wave": {"type": "fc", "desc": "Wave 海浪预报"},
}

AIFS_MODELS = {
    "aifs-single": {"path_prefix": "aifs-single", "desc": "AIFS 单模型 AI 预报"},
    "aifs-ens":    {"path_prefix": "aifs-ens",    "desc": "AIFS 集合 AI 预报"},
}

PROBE_STEPS_IFS = [0, 3, 6, 12, 24, 48, 72, 96, 120, 144, 168, 240, 360]
PROBE_STEPS_AIFS = [0, 24, 120, 240, 360]


# ─── 工具函数 ──────────────────────────────────────────────────────────────────

def head_file(url: str, timeout: int = 15) -> dict:
    """HEAD 请求，返回可用性 + 文件大小 + 响应延迟。"""
    try:
        t0 = time.monotonic()
        r = requests.head(url, timeout=timeout, allow_redirects=True)
        latency_ms = int((time.monotonic() - t0) * 1000)
        size_bytes = int(r.headers.get("Content-Length", 0))
        return {
            "ok": r.status_code == 200,
            "status": r.status_code,
            "size_mb": size_bytes / 1024 / 1024,
            "latency_ms": latency_ms,
            "last_modified": r.headers.get("Last-Modified", ""),
        }
    except Exception as e:
        latency_ms = int((time.monotonic() - t0) * 1000)
        return {"ok": False, "status": 0, "error": str(e),
                "size_mb": 0, "latency_ms": latency_ms}


def build_url(base: str, date_str: str, cycle_str: str,
              model: str, stream: str, step: int, type_str: str) -> str:
    fname = f"{date_str}{cycle_str}0000-{step}h-{stream}-{type_str}.grib2"
    return f"{base}/{date_str}/{cycle_str}z/{model}/0p25/{stream}/{fname}"


def fmt_size(size_mb: float) -> str:
    if size_mb >= 1024:
        return f"{size_mb / 1024:.1f} GB"
    if size_mb >= 1:
        return f"{size_mb:.1f} MB"
    if size_mb > 0:
        return f"{size_mb * 1024:.0f} KB"
    return "—"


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


# ─── Step 1: 找最新运行（用 AWS 探测）────────────────────────────────────────

def find_latest_run() -> tuple[str, str] | None:
    print("  探测最新 ECMWF 运行时次（via AWS）...")
    now = datetime.now(timezone.utc)
    base = SOURCES["AWS"]

    for offset_h in range(0, 72, 6):
        candidate = now - timedelta(hours=offset_h)
        cycle_h = (candidate.hour // 6) * 6
        run = candidate.replace(hour=cycle_h, minute=0, second=0, microsecond=0)
        date_str = run.strftime("%Y%m%d")
        cycle_str = f"{cycle_h:02d}"

        url = build_url(base, date_str, cycle_str, "ifs", "oper", 24, "fc")
        result = head_file(url)

        if result["ok"]:
            print(f"  -> 最新运行: {date_str} {cycle_str}z")
            return date_str, cycle_str
        else:
            print(f"  -> {date_str} {cycle_str}z: HTTP {result['status']}")

    return None


# ─── Step 2: 生成探测任务列表 ─────────────────────────────────────────────────

def build_probe_tasks(date_str: str, cycle_str: str) -> list[dict]:
    """生成所有需要探测的 (文件标识, 各源URL) 列表。"""
    cycle_int = int(cycle_str)
    tasks = []

    for stream_name, cfg in STREAMS.items():
        steps = PROBE_STEPS_IFS
        if cycle_int not in (0, 12):
            steps = [s for s in steps if s <= 144]

        for step in steps:
            file_id = f"ifs/0p25/{stream_name}/f{step:03d}"
            urls = {}
            for src_name, src_base in SOURCES.items():
                urls[src_name] = build_url(
                    src_base, date_str, cycle_str,
                    "ifs", stream_name, step, cfg["type"])
            tasks.append({
                "file_id": file_id,
                "stream": stream_name,
                "step": step,
                "desc": cfg["desc"],
                "urls": urls,
            })

    for aifs_name, aifs_cfg in AIFS_MODELS.items():
        for step in PROBE_STEPS_AIFS:
            file_id = f"{aifs_cfg['path_prefix']}/0p25/oper/f{step:03d}"
            urls = {}
            for src_name, src_base in SOURCES.items():
                urls[src_name] = build_url(
                    src_base, date_str, cycle_str,
                    aifs_cfg["path_prefix"], "oper", step, "fc")
            tasks.append({
                "file_id": file_id,
                "stream": aifs_name,
                "step": step,
                "desc": aifs_cfg["desc"],
                "urls": urls,
            })

    return tasks


# ─── Step 3: 并发探测所有源 ──────────────────────────────────────────────────

def probe_all_sources(tasks: list[dict]) -> list[dict]:
    """并发 HEAD 所有任务的所有源，返回带结果的任务列表。"""
    total_requests = sum(len(t["urls"]) for t in tasks)
    print(f"  并发探测 {len(tasks)} 个文件 × {len(SOURCES)} 个源 "
          f"= {total_requests} 个请求...")

    work_items = []
    for task in tasks:
        task["results"] = {}
        for src_name, url in task["urls"].items():
            work_items.append((task, src_name, url))

    with ThreadPoolExecutor(max_workers=32) as pool:
        futures = {
            pool.submit(head_file, url): (task, src_name)
            for task, src_name, url in work_items
        }
        done = 0
        for future in as_completed(futures):
            task, src_name = futures[future]
            task["results"][src_name] = future.result()
            done += 1
            if done % 50 == 0:
                print(f"    ... {done}/{total_requests}")

    print(f"  -> 探测完成")
    return tasks


# ─── Markdown 生成 ───────────────────────────────────────────────────────────

def generate_report(date_str: str, cycle_str: str,
                     tasks: list[dict]) -> str:
    src_names = list(SOURCES.keys())
    freshness = calc_freshness(date_str, cycle_str)
    now_utc = datetime.now(timezone.utc)
    now_str = (f"{now_utc.strftime('%Y-%m-%d %H:%M UTC')} / "
               f"{utc_to_bjt(now_utc)}")
    run_display = run_time_display(date_str, cycle_str)

    # ── 统计汇总 ──
    stats = {}
    for src in src_names:
        available = [t for t in tasks if t["results"][src]["ok"]]
        latencies = [t["results"][src]["latency_ms"]
                     for t in tasks if t["results"][src]["ok"]]
        total_size = sum(t["results"][src]["size_mb"] for t in available)
        stats[src] = {
            "count": len(available),
            "total": len(tasks),
            "size_mb": total_size,
            "avg_latency": int(sum(latencies) / len(latencies)) if latencies else 0,
            "min_latency": min(latencies) if latencies else 0,
            "max_latency": max(latencies) if latencies else 0,
            "pct": len(available) / len(tasks) * 100 if tasks else 0,
        }

    all_available_count = sum(
        1 for t in tasks
        if all(t["results"][s]["ok"] for s in src_names)
    )
    any_missing_count = sum(
        1 for t in tasks
        if any(not t["results"][s]["ok"] for s in src_names)
    )

    active_sources = [s for s in src_names if stats[s]["count"] > 0]
    if not active_sources:
        active_sources = src_names
    fastest_src = min(active_sources, key=lambda s: stats[s]["avg_latency"])
    most_complete = max(active_sources, key=lambda s: stats[s]["count"])

    md = []

    # ── 标题 ──
    md.append("# ECMWF 数据镜像对比报告")
    md.append("")
    md.append(f"> **运行时次**: {run_display} &nbsp;|&nbsp; "
              f"**数据新鲜度**: {freshness}")
    md.append(f">")
    md.append(f"> **报告生成**: {now_str}")
    md.append("")

    # ── 总览 ──
    md.append("---")
    md.append("")
    md.append("## 总览")
    md.append("")

    sync_verdict = ("四家完全同步" if any_missing_count == 0
                    else f"存在差异（{any_missing_count} 个文件不一致）")

    md.append(f"| 指标 | 值 |")
    md.append(f"|------|------|")
    md.append(f"| 运行时次 | **{run_display}** ({freshness}) |")
    md.append(f"| 探测文件数 | {len(tasks)} |")
    md.append(f"| 四家全部可用 | {all_available_count} / {len(tasks)} |")
    md.append(f"| 同步状态 | **{sync_verdict}** |")
    md.append(f"| 响应最快 | **{fastest_src}**"
              f"（平均 {stats[fastest_src]['avg_latency']} ms）|")
    md.append(f"| 数据最全 | **{most_complete}**"
              f"（{stats[most_complete]['count']} / {len(tasks)}）|")
    md.append("")

    # ── 各源对比表 ──
    md.append("### 各源汇总对比")
    md.append("")
    md.append("| 数据源 | 可用文件 | 可用率 | 数据总量 "
              "| 平均延迟 | 最快 | 最慢 |")
    md.append("|--------|----------|--------|----------"
              "|----------|------|------|")
    for src in src_names:
        s = stats[src]
        flag = " **推荐**" if src == fastest_src and src == most_complete else ""
        md.append(
            f"| **{src}** {SOURCE_LABELS[src]} | "
            f"{s['count']}/{s['total']} | "
            f"{s['pct']:.0f}% | "
            f"{fmt_size(s['size_mb'])} | "
            f"{s['avg_latency']} ms | "
            f"{s['min_latency']} ms | "
            f"{s['max_latency']} ms |"
        )
    md.append("")

    # ── 推荐结论 ──
    md.append("### 选源建议")
    md.append("")
    if fastest_src == most_complete:
        md.append(f"> **推荐 {fastest_src}** 作为主数据源 —— "
                  f"数据最全（{stats[fastest_src]['count']}/{len(tasks)}），"
                  f"响应最快（平均 {stats[fastest_src]['avg_latency']} ms）。"
                  f"其余三家作为备用。")
    else:
        md.append(f"> **数据最全**: {most_complete}"
                  f"（{stats[most_complete]['count']}/{len(tasks)}）；"
                  f"**响应最快**: {fastest_src}"
                  f"（平均 {stats[fastest_src]['avg_latency']} ms）。"
                  f"若数据一致，优先用 {fastest_src}；"
                  f"若需完整性，优先用 {most_complete}。")
    md.append("")

    # ── 按产品分组的逐文件对比 ──
    md.append("---")
    md.append("")
    md.append("## 逐文件对比明细")
    md.append("")

    streams_seen = []
    for t in tasks:
        if t["stream"] not in streams_seen:
            streams_seen.append(t["stream"])

    for stream in streams_seen:
        stream_tasks = [t for t in tasks if t["stream"] == stream]
        desc = stream_tasks[0]["desc"]
        md.append(f"### {stream} — {desc}")
        md.append("")

        header = "| 步长 |"
        separator = "|------|"
        for src in src_names:
            header += f" {src} |"
            separator += "------|"
        md.append(header)
        md.append(separator)

        for t in stream_tasks:
            row = f"| f{t['step']:03d} |"
            for src in src_names:
                r = t["results"][src]
                if r["ok"]:
                    row += f" ✓ {fmt_size(r['size_mb'])} / {r['latency_ms']}ms |"
                else:
                    row += f" ✗ ({r['status']}) |"
            md.append(row)
        md.append("")

    # ── 差异文件列表 ──
    diff_tasks = [t for t in tasks
                  if any(not t["results"][s]["ok"] for s in src_names)]
    if diff_tasks:
        md.append("---")
        md.append("")
        md.append("## 差异分析")
        md.append("")
        md.append(f"以下 **{len(diff_tasks)}** 个文件在部分镜像上不可用：")
        md.append("")
        md.append("| 文件 | " + " | ".join(src_names) + " |")
        md.append("|------|" + "------|" * len(src_names))
        for t in diff_tasks:
            row = f"| `{t['file_id']}` |"
            for src in src_names:
                r = t["results"][src]
                row += " ✓ |" if r["ok"] else " ✗ |"
            md.append(row)
        md.append("")
        md.append("> 差异通常由镜像同步延迟造成 —— "
                  "新数据上线后，各镜像并非同时可用。"
                  "长步长文件（f168+）可能需要更长时间才同步到所有镜像。")
        md.append("")
    else:
        md.append("---")
        md.append("")
        md.append("## 差异分析")
        md.append("")
        md.append("> 所有探测文件在四家镜像上**完全一致**，无差异。")
        md.append("")

    # ── 尾注 ──
    md.append("---")
    md.append("")
    md.append(f"*本报告由 `ecmwf_mirror_compare.py` 自动生成 · "
              f"探测时间 {now_str} · "
              f"延迟数据受本机网络环境影响*")
    md.append("")

    return "\n".join(md)


# ─── 主流程 ───────────────────────────────────────────────────────────────────

def main():
    parser = argparse.ArgumentParser(
        description="对比 ECMWF 四家数据镜像的可用性与响应速度"
    )
    parser.add_argument("--date",   help="指定日期 YYYYMMDD（默认自动找最新）")
    parser.add_argument("--cycle",  help="指定运行时次 00/06/12/18（默认自动）")
    parser.add_argument("-o", "--output", default=None,
                        help="输出文件名（默认自动命名）")
    args = parser.parse_args()

    print("ECMWF 数据镜像对比")
    print(f"  对比源: {' | '.join(SOURCES.keys())}")

    if args.date and args.cycle:
        date_str, cycle_str = args.date, args.cycle
        print(f"  使用指定时次: {date_str} {cycle_str}z")
    else:
        run = find_latest_run()
        if not run:
            print("无法找到可用运行，请检查网络或指定 --date --cycle")
            sys.exit(1)
        date_str, cycle_str = run

    tasks = build_probe_tasks(date_str, cycle_str)
    tasks = probe_all_sources(tasks)

    report = generate_report(date_str, cycle_str, tasks)

    fname = args.output or f"ecmwf_mirror_compare_{date_str}_{cycle_str}z.md"
    with open(fname, "w", encoding="utf-8") as f:
        f.write(report)

    print(f"\n  对比报告已生成: {fname}")


if __name__ == "__main__":
    main()
