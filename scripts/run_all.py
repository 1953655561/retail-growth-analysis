"""一条命令复算全流程：清洗 → SQL 窗口函数与对账 → 因果评估 → 10 张图 → 报告数字校验。

用法: python scripts/run_all.py
"""
from __future__ import annotations

import io
import platform
import sys
import time
from contextlib import redirect_stdout
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src import causal, charts, clean, metrics  # noqa: E402
from scripts import make_report  # noqa: E402


def banner(title: str) -> None:
    print("\n" + "=" * 78)
    print(title)
    print("=" * 78)


def main() -> int:
    t0 = time.time()
    buf = io.StringIO()

    banner("[1/5] 清洗 Online Retail II (src/clean.py)")
    _, log = clean.run()
    clean.print_summary(log)
    buf.write("== [1] 清洗 ==\n")

    banner("[2/5] SQL 窗口函数 + pandas 对账 (src/metrics.py)")
    sql_res, recon, summary = metrics.run()
    metrics.print_summary(sql_res, recon, summary)

    banner("[3/5] 因果评估 NSW/LaLonde (src/causal.py)")
    causal_res = causal.run()
    causal.print_summary(causal_res)

    banner("[4/5] 生成 10 张图 (src/charts.py)")
    for p in charts.run_all_charts():
        print("saved:", Path(p).relative_to(ROOT))

    banner("[5/5] 报告数字表 + 数据字典 + 报告数字校验 (scripts/make_report.py)")
    rc = make_report.main()
    if rc != 0:
        print("报告数字校验未通过，终止。")
        return 1

    elapsed = time.time() - t0
    banner(f"全部完成，用时 {elapsed:.1f}s")
    print("产物:")
    for rel in [
        "data/processed/transactions.csv", "data/processed/cleaning_log.json",
        "data/processed/monthly_kpi.csv", "data/processed/reconciliation.csv",
        "data/processed/summary_metrics.json", "data/processed/causal_results.json",
        "reports/numbers.json", "reports/关键数字表.md", "reports/01_经营分析报告.md",
        "reports/02_活动效果评估.md", "reports/figures/ (10 张图)", "docs/数据字典.md",
    ]:
        print(f"  - {rel}")
    (ROOT / "reports" / "run_info.txt").write_text(
        f"python {platform.python_version()} | elapsed {elapsed:.1f}s | "
        f"clean_rows {log['clean_rows_total']} | gmv {summary['overall']['gmv_total']} | "
        f"did_att {causal_res['did']['att']:.2f}\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
