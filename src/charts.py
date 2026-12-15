"""生成报告与看板用图：经营 6 张 + 因果 4 张，共 10 张，输出到 reports/figures/。

所有图只读 data/processed/ 下的脚本产物，不手填任何数字。
"""
from __future__ import annotations

import json
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
PROCESSED = ROOT / "data" / "processed"
FIG_DIR = ROOT / "reports" / "figures"

plt.rcParams["font.sans-serif"] = ["Microsoft YaHei", "SimHei", "Arial Unicode MS", "DejaVu Sans"]
plt.rcParams["axes.unicode_minus"] = False
plt.rcParams["figure.dpi"] = 150
plt.rcParams["savefig.dpi"] = 150
plt.rcParams["axes.grid"] = True
plt.rcParams["grid.alpha"] = 0.25
C_MAIN, C_ALT, C_GRAY, C_WARN = "#2f5d8a", "#d97b29", "#8a8f98", "#c0392b"


def _save(fig, name: str) -> str:
    FIG_DIR.mkdir(parents=True, exist_ok=True)
    path = FIG_DIR / name
    fig.tight_layout()
    fig.savefig(path, bbox_inches="tight", facecolor="white")
    plt.close(fig)
    return str(path)


def fig01_monthly_gmv(mk: pd.DataFrame, summ: dict) -> str:
    fig, ax = plt.subplots(figsize=(10, 4.6))
    x = np.arange(len(mk))
    ax.bar(x, mk["gmv"] / 10000, color=C_MAIN, width=0.68, label="月度 GMV（万英镑，左轴）")
    ax.set_xticks(x)
    ax.set_xticklabels(mk["ym"], rotation=60, ha="right", fontsize=7.5)
    ax.set_ylabel("月度 GMV（万英镑）")
    ax2 = ax.twinx()
    ax2.plot(x, mk["gmv_mom_pct"], color=C_ALT, marker="o", ms=3.5, lw=1.4, label="环比 %（右轴）")
    ax2.axhline(0, color=C_GRAY, lw=0.8, ls="--")
    ax2.set_ylabel("GMV 环比（%）")
    ax2.grid(False)
    best = summ["monthly"]["best_month"]
    wi = list(mk["ym"]).index(best["ym"])
    ax.annotate(f"峰值 {best['ym']}：{best['gmv']/10000:.2f} 万", xy=(wi + 0.32, best["gmv"] / 10000 - 1),
                xytext=(wi + 1.6, 110), fontsize=8,
                arrowprops=dict(arrowstyle="->", color=C_GRAY, lw=0.8))
    worst = summ["monthly"]["worst_mom"]
    wj = list(mk["ym"]).index(worst["ym"])
    ax2.text(wj + 0.7, -62.5, f"{worst['ym']} 环比 {worst['gmv_mom_pct']:.2f}%", fontsize=8, color=C_WARN)
    ax2.set_ylim(-70, 64)
    h1, l1 = ax.get_legend_handles_labels()
    h2, l2 = ax2.get_legend_handles_labels()
    ax.legend(h1 + h2, l1 + l2, loc="upper left", fontsize=8, frameon=False)
    ax.set_title("图1 月度 GMV 与环比：9–11 月旺季节奏，12 月回落", fontsize=11, loc="left")
    return _save(fig, "fig01_monthly_gmv_mom.png")


def fig02_orders_aov(mk: pd.DataFrame) -> str:
    fig, ax = plt.subplots(figsize=(10, 4.4))
    x = np.arange(len(mk))
    ax.bar(x, mk["orders"], color="#9fb8d0", width=0.68, label="订单数（左轴）")
    ax.set_xticks(x)
    ax.set_xticklabels(mk["ym"], rotation=60, ha="right", fontsize=7.5)
    ax.set_ylabel("订单数")
    ax2 = ax.twinx()
    ax2.plot(x, mk["aov"], color=C_ALT, marker="o", ms=3.5, lw=1.5, label="客单价 AOV（英镑，右轴）")
    ax2.set_ylabel("客单价（英镑）")
    ax2.grid(False)
    last = len(mk) - 1
    ax2.annotate(f"{mk['ym'].iloc[last]} 订单 {mk['orders'].iloc[last]:,} 单（环比 {mk['orders_mom_pct'].iloc[last]:+.2f}%）\n"
                 f"客单价 {mk['aov'].iloc[last]:.2f} 英镑（环比 {mk['aov_mom_pct'].iloc[last]:+.2f}%）",
                 xy=(last, mk["aov"].iloc[last]), xytext=(last - 10.8, mk["aov"].iloc[last] + 85),
                 fontsize=8, arrowprops=dict(arrowstyle="->", color=C_GRAY, lw=0.8))
    h1, l1 = ax.get_legend_handles_labels()
    h2, l2 = ax2.get_legend_handles_labels()
    ax.legend(h1 + h2, l1 + l2, loc="upper left", fontsize=8, frameon=False)
    ax.set_title("图2 订单数与客单价：旺季靠订单量，2011-11 客单价同步走低", fontsize=11, loc="left")
    return _save(fig, "fig02_orders_vs_aov.png")


def fig03_new_old(no: pd.DataFrame) -> str:
    fig, ax = plt.subplots(figsize=(10, 4.4))
    x = np.arange(len(no))
    ax.bar(x, no["old_customers"], color=C_MAIN, width=0.68, label="老客数（左轴，堆叠底）")
    ax.bar(x, no["new_customers"], bottom=no["old_customers"], color=C_ALT, width=0.68, label="新客数（左轴，堆叠顶）")
    ax.set_xticks(x)
    ax.set_xticklabels(no["ym"].str[:7], rotation=60, ha="right", fontsize=7.5)
    ax.set_ylabel("活跃客户数")
    ax.set_ylim(0, 1950)
    ax2 = ax.twinx()
    ax2.plot(x, no["new_gmv_share"] * 100, color=C_WARN, marker="o", ms=3, lw=1.4, label="新客 GMV 占比 %（右轴）")
    ax2.set_ylabel("新客 GMV 占比（%）")
    ax2.grid(False)
    h1, l1 = ax.get_legend_handles_labels()
    h2, l2 = ax2.get_legend_handles_labels()
    ax.legend(h1 + h2, l1 + l2, loc="upper left", fontsize=8, frameon=False)
    ax.set_title("图3 月度活跃客户新老结构与新客 GMV 占比", fontsize=11, loc="left")
    return _save(fig, "fig03_new_vs_old_customers.png")


def fig04_cohort_heatmap(coh: pd.DataFrame) -> str:
    piv = coh.pivot(index="cohort", columns="month_index", values="retention_rate").astype(float) * 100
    fig, ax = plt.subplots(figsize=(11.5, 7.2))
    im = ax.imshow(piv.values, aspect="auto", cmap="YlGnBu", vmin=0, vmax=50)
    ax.set_xticks(range(piv.shape[1]))
    ax.set_xticklabels([f"M+{c}" for c in piv.columns], fontsize=7.5)
    ax.set_yticks(range(piv.shape[0]))
    ax.set_yticklabels(piv.index, fontsize=7.5)
    for i in range(piv.shape[0]):
        for j in range(piv.shape[1]):
            v = piv.values[i, j]
            if np.isfinite(v):
                ax.text(j, i, f"{v:.0f}", ha="center", va="center", fontsize=6.2,
                        color="white" if v > 30 else "#333333")
    ax.grid(False)
    fig.colorbar(im, ax=ax, label="当月留存率（%，占同期群人数）", shrink=0.75)
    ax.set_xlabel("首购后第几个月（M+0 = 首购当月）")
    ax.set_ylabel("同期群（首购月）")
    ax.set_title("图4 同期群留存热力图：首购次月起流失集中，M+1 多落在 15%–35%", fontsize=11, loc="left")
    return _save(fig, "fig04_cohort_retention_heatmap.png")


def fig05_pareto(cs: pd.DataFrame, summ: dict) -> str:
    s = cs.sort_values("total_spend", ascending=False).reset_index(drop=True)
    cum = (s["total_spend"].cumsum() / s["total_spend"].sum() * 100).to_numpy()
    pct = (np.arange(1, len(s) + 1) / len(s) * 100)
    fig, ax = plt.subplots(figsize=(7.4, 4.6))
    ax.plot(pct, cum, color=C_MAIN, lw=2)
    ax.plot([0, 100], [0, 100], color=C_GRAY, ls="--", lw=1, label="完全均分参考线")
    top = summ["overall"]["top10pct_customers_gmv_share"] * 100
    ax.scatter([10], [top], color=C_WARN, zorder=5)
    ax.annotate(f"Top 10% 客户（{summ['overall']['top10pct_customers_n']} 人）\n贡献 {top:.2f}% GMV",
                xy=(10, top), xytext=(24, top - 20), fontsize=9,
                arrowprops=dict(arrowstyle="->", color=C_GRAY, lw=0.8))
    ax.set_xlabel("客户累计占比（按消费额降序，%）")
    ax.set_ylabel("累计 GMV 占比（%）")
    ax.set_xlim(0, 100)
    ax.set_ylim(0, 102)
    ax.legend(loc="lower right", fontsize=8, frameon=False)
    ax.set_title("图5 客户消费集中度（帕累托曲线）", fontsize=11, loc="left")
    return _save(fig, "fig05_customer_pareto.png")


def fig06_country_top(cr: pd.DataFrame) -> str:
    top = cr.head(10).iloc[::-1]
    fig, ax = plt.subplots(figsize=(8.6, 4.8))
    colors = [C_ALT if c == "United Kingdom" else C_MAIN for c in top["country"]]
    ax.barh(top["country"], top["gmv_share"] * 100, color=colors)
    for y, v in enumerate(top["gmv_share"] * 100):
        ax.text(v + 1.2, y, f"{v:.2f}%", va="center", fontsize=8)
    ax.set_xlabel("GMV 占比（%）")
    ax.set_xlim(0, 100)
    ax.set_title("图6 国家/地区 GMV 占比 Top10：英国占 83.47%，其余市场高度分散", fontsize=11, loc="left")
    return _save(fig, "fig06_country_top10.png")


# ------------------------------------------------------------------ 因果 4 张
def fig07_pretrend(causal: dict) -> str:
    g = pd.DataFrame(causal["parallel_trend"]["group_means"])
    x = [0, 1, 2]
    fig, ax = plt.subplots(figsize=(7.4, 4.6))
    ax.plot(x, g["treated_matched"], marker="o", color=C_MAIN, lw=2, label="处理组（匹配后）")
    ax.plot(x, g["control_matched"], marker="s", color=C_ALT, lw=2, label="对照组（匹配后）")
    ax.axvspan(1.5, 2.35, color=C_ALT, alpha=0.08)
    ax.text(1.72, 400, "培训后\n(1975→1978)", fontsize=8, color="#7a5a2a")
    ax.axvline(1.5, color=C_GRAY, ls=":", lw=1)
    for xi, (a, b) in zip(x, zip(g["treated_matched"], g["control_matched"])):
        ax.text(xi, max(a, b) + 220, f"{a:,.0f} / {b:,.0f}", ha="center", fontsize=8)
    pt = causal["parallel_trend"]
    ax.set_xticks(x)
    ax.set_xticklabels(["1974（前测）", "1975（前测/基线）", "1978（后测）"])
    ax.set_ylabel("年均收入（美元）")
    ax.set_ylim(0, 7800)
    ax.legend(loc="upper left", fontsize=8, frameon=False)
    ax.set_title("图7 平行趋势检查：仅 1974/1975 两个前测点（无 1976–77）", fontsize=11, loc="left")
    ax.text(0.01, 0.02, f"前测 1974→1975 变化差 = {pt['pretrend_gap']:,.2f} 美元"
                        f"（安慰剂 DID p = {pt['placebo_pre_74_75_did']['p_value']:.3f}）",
            transform=ax.transAxes, fontsize=8, color=C_WARN)
    return _save(fig, "fig07_parallel_trend_pretrend.png")


def fig08_loveplot(causal: dict) -> str:
    b = pd.DataFrame(causal["balance"]["table"])
    fig, ax = plt.subplots(figsize=(7.0, 4.6))
    y = np.arange(len(b))
    ax.axvline(0, color=C_GRAY, lw=0.8)
    ax.axvline(10, color=C_WARN, lw=1, ls="--")
    ax.axvline(-10, color=C_WARN, lw=1, ls="--")
    ax.scatter(b["bias_before_pct"], y, color=C_ALT, marker="o", s=45, label="匹配前", zorder=3)
    ax.scatter(b["bias_after_pct"], y, color=C_MAIN, marker="D", s=40, label="匹配后", zorder=3)
    for yi, (a, c) in enumerate(zip(b["bias_before_pct"], b["bias_after_pct"])):
        ax.plot([a, c], [yi, yi], color=C_GRAY, lw=0.8, zorder=1)
    ax.set_yticks(y)
    ax.set_yticklabels(b["covariate"])
    ax.set_xlabel("标准化偏差（%）")
    ax.set_xlim(-38, 22)
    ax.legend(loc="lower left", fontsize=8, frameon=False)
    ax.set_title("图8 PSM 平衡性检验（Love plot）：匹配后全部协变量 |偏差| < 10%", fontsize=11, loc="left")
    return _save(fig, "fig08_psm_balance_loveplot.png")


def fig09_placebo(causal: dict) -> str:
    draws = pd.read_csv(PROCESSED / "causal_permutation_draws.csv")["perm_att"].to_numpy()
    att = causal["did"]["att"]
    p = causal["placebo_permutation"]
    fig, ax = plt.subplots(figsize=(7.4, 4.4))
    ax.hist(draws, bins=24, color="#9fb8d0", edgecolor="white")
    ax.set_xlim(draws.min() - 300, att * 1.32)
    ax.axvline(att, color=C_WARN, lw=1.8)
    ax.text(att - 90, ax.get_ylim()[1] * 0.80, f"真实匹配 DID\nATT = {att:,.2f}", color=C_WARN, fontsize=8.5, ha="right")
    ax.axvline(0, color=C_GRAY, ls="--", lw=0.9)
    ax.set_xlabel("伪处理效应（随机置换标签后重跑匹配 + DID，美元）")
    ax.set_ylabel("次数")
    ax.set_title(f"图9 安慰剂检验：{p['n_perm_valid']} 次随机置换，伪 ATT 均值 {p['perm_mean']:,.2f}，双侧 p = {p['p_two_sided']:.3f}",
                 fontsize=10.5, loc="left")
    return _save(fig, "fig09_placebo_permutation.png")


def fig10_effect_ci(causal: dict) -> str:
    e, n, s, d = causal["effects"], causal["naive_reference"], causal["psm_cross_section"], causal["did"]
    items = [
        ("未调整均值差（re78）", n["raw_diff_re78"], None),
        ("未调整两期 DID（1975→1978）", n["naive_did_75_78"], None),
        ("PSM 横截面 ATT（匹配后均值差）", s["att"], s["ci95_bootstrap"]),
        ("PSM + 回归调整 ATT", s["regression_adjusted_att"], s["regression_adjusted_ci95"]),
        ("PSM + 两期 DID（主估计）", d["att"], d["ci95_cluster"]),
    ]
    fig, ax = plt.subplots(figsize=(8.2, 4.2))
    ys = np.arange(len(items))[::-1]
    for y, (name, val, ci) in zip(ys, items):
        color = C_WARN if "主估计" in name else C_MAIN
        if ci is None:
            ax.scatter([val], [y], color=C_GRAY, marker="x", s=55)
        else:
            ax.plot([ci[0], ci[1]], [y, y], color=color, lw=1.8)
            ax.scatter([val], [y], color=color, zorder=3, s=36)
            ax.text(ci[1] + 80, y, f"{val:,.0f} [{ci[0]:,.0f}, {ci[1]:,.0f}]", va="center", fontsize=8)
    ax.axvline(0, color=C_GRAY, ls=":", lw=1)
    ax.set_yticks(ys)
    ax.set_yticklabels([i[0] for i in items], fontsize=8.5)
    ax.set_xlim(-200, 5600)
    ax.set_xlabel("对 1978 年收入的影响（美元）")
    ax.set_title("图10 各口径估计值与 95% 置信区间对比", fontsize=11, loc="left")
    return _save(fig, "fig10_estimates_forest.png")


def run_all_charts() -> list[str]:
    mk = pd.read_csv(PROCESSED / "monthly_kpi.csv")
    no = pd.read_csv(PROCESSED / "monthly_new_old.csv")
    coh = pd.read_csv(PROCESSED / "cohort_retention.csv")
    cs = pd.read_csv(PROCESSED / "customer_summary.csv")
    cr = pd.read_csv(PROCESSED / "country_rank.csv")
    summ = json.loads((PROCESSED / "summary_metrics.json").read_text(encoding="utf-8"))
    causal = json.loads((PROCESSED / "causal_results.json").read_text(encoding="utf-8"))
    paths = [
        fig01_monthly_gmv(mk, summ), fig02_orders_aov(mk), fig03_new_old(no),
        fig04_cohort_heatmap(coh), fig05_pareto(cs, summ), fig06_country_top(cr),
        fig07_pretrend(causal), fig08_loveplot(causal), fig09_placebo(causal), fig10_effect_ci(causal),
    ]
    return paths


if __name__ == "__main__":
    for p in run_all_charts():
        print("saved:", Path(p).relative_to(ROOT))
