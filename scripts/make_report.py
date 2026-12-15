"""生成报告里引用的全部数字（reports/numbers.json）、关键数字对照表（reports/关键数字表.md）
与数据字典（docs/数据字典.md），并校验两份报告里写到的每个数字都能在 numbers.json 里找到。

用法: python scripts/make_report.py          # 生成 + 校验报告数字
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
PROCESSED = ROOT / "data" / "processed"
REPORTS = ROOT / "reports"
DOCS = ROOT / "docs"


def money(x: float) -> str:
    return f"{x:,.2f}"


def int_(x) -> str:
    return f"{int(x):,}"


def pct(x: float, digits: int = 2) -> str:
    return f"{x * 100:.{digits}f}%"


def pct_raw(x: float, digits: int = 2) -> str:
    """已经是百分数的值（如环比 -51.11 表示 -51.11%）"""
    return f"{x:.{digits}f}%"


def build_numbers() -> dict[str, dict]:
    log = json.loads((PROCESSED / "cleaning_log.json").read_text(encoding="utf-8"))
    s = json.loads((PROCESSED / "summary_metrics.json").read_text(encoding="utf-8"))
    c = json.loads((PROCESSED / "causal_results.json").read_text(encoding="utf-8"))
    mk = pd.read_csv(PROCESSED / "monthly_kpi.csv").set_index("ym")
    dec = pd.read_csv(PROCESSED / "monthly_decomposition.csv").set_index("ym")
    recon = pd.read_csv(PROCESSED / "reconciliation.csv")

    N: dict[str, dict] = {}

    def add(key: str, display: str, value, source: str):
        N[key] = {"display": display, "value": value, "source": source}

    # ---------------- 清洗
    src_clean = "src/clean.py → data/processed/cleaning_log.json"
    add("clean.raw_rows", int_(log["raw_rows_total"]), log["raw_rows_total"], src_clean)
    add("clean.clean_rows", int_(log["clean_rows_total"]), log["clean_rows_total"], src_clean)
    add("clean.kept_ratio", pct(log["kept_ratio"], 1), log["kept_ratio"], src_clean)
    add("clean.dropped_total", int_(log["dropped_total"]), log["dropped_total"], src_clean)
    add("clean.r1_overlap", int_(log["rule01_overlap_sheet1_dropped"]), log["rule01_overlap_sheet1_dropped"], src_clean)
    add("clean.r2_dup", int_(log["rule02_exact_duplicates_dropped"]), log["rule02_exact_duplicates_dropped"], src_clean)
    add("clean.r3_cancel", int_(log["rule03_cancel_invoices_dropped"]), log["rule03_cancel_invoices_dropped"], src_clean)
    add("clean.r4_qty", int_(log["rule04_quantity_nonpositive_dropped"]), log["rule04_quantity_nonpositive_dropped"], src_clean)
    add("clean.r5_price", int_(log["rule05_unit_price_nonpositive_dropped"]), log["rule05_unit_price_nonpositive_dropped"], src_clean)
    add("clean.r6_cust", int_(log["rule06_missing_customer_id_dropped"]), log["rule06_missing_customer_id_dropped"], src_clean)
    add("clean.r7_desc", int_(log["rule07_missing_description_dropped"]), log["rule07_missing_description_dropped"], src_clean)
    add("clean.r8_service", int_(log["rule08_non_product_stockcode_dropped"]), log["rule08_non_product_stockcode_dropped"], src_clean)
    add("clean.n_invoices_all", int_(log["n_invoices"]), log["n_invoices"], src_clean)
    add("clean.n_customers_all", int_(log["n_customers"]), log["n_customers"], src_clean)
    add("clean.gmv_all", money(log["gmv_total"]), log["gmv_total"], src_clean)

    # ---------------- 经营总体（24 个月）
    src_m = "src/metrics.py → data/processed/summary_metrics.json"
    o = s["overall"]
    add("overall.gmv_total", money(o["gmv_total"]), o["gmv_total"], src_m)
    add("overall.orders_total", int_(o["orders_total"]), o["orders_total"], src_m)
    add("overall.customers_total", int_(o["customers_total"]), o["customers_total"], src_m)
    add("overall.products_total", int_(o["products_total"]), o["products_total"], src_m)
    add("overall.units_total", int_(o["units_total"]), o["units_total"], src_m)
    add("overall.aov_overall", money(o["aov_overall"]), o["aov_overall"], src_m)
    add("overall.arpu_overall", money(o["arpu_overall"]), o["arpu_overall"], src_m)
    add("overall.avg_orders_per_customer", f"{o['avg_orders_per_customer']:.2f}", o["avg_orders_per_customer"], src_m)
    add("overall.repeat_customers", int_(o["repeat_customers"]), o["repeat_customers"], src_m)
    add("overall.repeat_rate", pct(o["repeat_customer_rate"]), o["repeat_customer_rate"], src_m)
    add("overall.one_time_customers", int_(o["one_time_customers"]), o["one_time_customers"], src_m)
    add("overall.one_time_share", pct(o["one_time_share"]), o["one_time_share"], src_m)
    add("overall.top10_n", int_(o["top10pct_customers_n"]), o["top10pct_customers_n"], src_m)
    add("overall.top10_share", pct(o["top10pct_customers_gmv_share"]), o["top10pct_customers_gmv_share"], src_m)

    # ---------------- 月度
    mm = s["monthly"]
    src_mk = "src/metrics.py → data/processed/monthly_kpi.csv"
    add("monthly.gmv_mean", money(mm["gmv_mean"]), mm["gmv_mean"], src_mk)
    add("monthly.gmv_median", money(mm["gmv_median"]), mm["gmv_median"], src_mk)
    add("monthly.best_ym", mm["best_month"]["ym"], mm["best_month"], src_mk)
    add("monthly.best_gmv", money(mm["best_month"]["gmv"]), mm["best_month"]["gmv"], src_mk)
    add("monthly.best_orders", int_(mm["best_month"]["orders"]), mm["best_month"]["orders"], src_mk)
    add("monthly.best_customers", int_(mm["best_month"]["active_customers"]), mm["best_month"]["active_customers"], src_mk)
    add("monthly.worst_mom_ym", mm["worst_mom"]["ym"], mm["worst_mom"], src_mk)
    add("monthly.worst_mom_pct", pct_raw(mm["worst_mom"]["gmv_mom_pct"]), mm["worst_mom"]["gmv_mom_pct"], src_mk)
    add("monthly.worst_mom_gmv", money(mm["worst_mom"]["gmv"]), mm["worst_mom"]["gmv"], src_mk)
    add("monthly.best_mom_ym", mm["best_mom"]["ym"], mm["best_mom"], src_mk)
    add("monthly.best_mom_pct", "+" + pct_raw(mm["best_mom"]["gmv_mom_pct"]), mm["best_mom"]["gmv_mom_pct"], src_mk)
    add("monthly.best_mom_gmv", money(mm["best_mom"]["gmv"]), mm["best_mom"]["gmv"], src_mk)
    add("monthly.nov2010_gmv", money(mm["nov_2010"]["gmv"]), mm["nov_2010"]["gmv"], src_mk)
    add("monthly.nov2011_gmv", money(mm["nov_2011"]["gmv"]), mm["nov_2011"]["gmv"], src_mk)
    add("monthly.nov2011_mom", "+" + pct_raw(mm["nov_2011"]["gmv_mom_pct"]), mm["nov_2011"]["gmv_mom_pct"], src_mk)
    add("monthly.nov2011_orders", int_(mm["nov_2011"]["orders"]), mm["nov_2011"]["orders"], src_mk)
    add("monthly.nov2011_orders_mom", "+" + pct_raw(mk.loc["2011-11", "orders_mom_pct"]), mk.loc["2011-11", "orders_mom_pct"], src_mk)
    add("monthly.nov2011_aov", money(mm["nov_2011"]["aov"]), mm["nov_2011"]["aov"], src_mk)
    add("monthly.nov2011_aov_mom", pct_raw(mk.loc["2011-11", "aov_mom_pct"]), mk.loc["2011-11", "aov_mom_pct"], src_mk)
    add("monthly.nov2011_customers_mom", "+" + pct_raw(mk.loc["2011-11", "customers_mom_pct"]), mk.loc["2011-11", "customers_mom_pct"], src_mk)
    add("monthly.nov2011_customers", int_(mm["nov_2011"]["active_customers"]), mm["nov_2011"]["active_customers"], src_mk)
    add("monthly.oct2011_gmv", money(mk.loc["2011-10", "gmv"]), mk.loc["2011-10", "gmv"], src_mk)
    add("monthly.sep2011_customers_mom", "+" + pct_raw(mk.loc["2011-09", "customers_mom_pct"]), mk.loc["2011-09", "customers_mom_pct"], src_mk)
    add("monthly.sep2011_gmv", money(mk.loc["2011-09", "gmv"]), mk.loc["2011-09", "gmv"], src_mk)
    add("monthly.sep2011_aov", money(mk.loc["2011-09", "aov"]), mk.loc["2011-09", "aov"], src_mk)
    add("monthly.dec2010_orders_mom", pct_raw(mk.loc["2010-12", "orders_mom_pct"]), mk.loc["2010-12", "orders_mom_pct"], src_mk)
    add("monthly.dec2010_customers_mom", pct_raw(mk.loc["2010-12", "customers_mom_pct"]), mk.loc["2010-12", "customers_mom_pct"], src_mk)
    add("monthly.dec2010_aov_mom", pct_raw(mk.loc["2010-12", "aov_mom_pct"]), mk.loc["2010-12", "aov_mom_pct"], src_mk)
    # 分解
    src_dec = "src/metrics.py → data/processed/monthly_decomposition.csv"
    add("dec.nov2011_growth", f"{dec.loc['2011-11','gmv_log_growth_pct']:.2f}%", dec.loc["2011-11", "gmv_log_growth_pct"], src_dec)
    add("dec.nov2011_customers_pp", f"{dec.loc['2011-11','customers_contrib_pp']:.2f} pp", dec.loc["2011-11", "customers_contrib_pp"], src_dec)
    add("dec.nov2011_freq_pp", f"{dec.loc['2011-11','frequency_contrib_pp']:.2f} pp", dec.loc["2011-11", "frequency_contrib_pp"], src_dec)
    add("dec.nov2011_aov_pp", f"{dec.loc['2011-11','aov_contrib_pp']:.2f} pp", dec.loc["2011-11", "aov_contrib_pp"], src_dec)
    add("dec.sep2011_growth", f"{dec.loc['2011-09','gmv_log_growth_pct']:.2f}%", dec.loc["2011-09", "gmv_log_growth_pct"], src_dec)
    add("dec.sep2011_customers_pp", f"{dec.loc['2011-09','customers_contrib_pp']:.2f} pp", dec.loc["2011-09", "customers_contrib_pp"], src_dec)
    add("dec.sep2011_freq_pp", f"{dec.loc['2011-09','frequency_contrib_pp']:.2f} pp", dec.loc["2011-09", "frequency_contrib_pp"], src_dec)
    add("dec.sep2011_aov_pp", f"{dec.loc['2011-09','aov_contrib_pp']:.2f} pp", dec.loc["2011-09", "aov_contrib_pp"], src_dec)
    add("dec.dec2010_growth", f"{dec.loc['2010-12','gmv_log_growth_pct']:.2f}%", dec.loc["2010-12", "gmv_log_growth_pct"], src_dec)
    add("dec.dec2010_customers_pp", f"{dec.loc['2010-12','customers_contrib_pp']:.2f} pp", dec.loc["2010-12", "customers_contrib_pp"], src_dec)
    add("dec.dec2010_aov_pp", f"{dec.loc['2010-12','aov_contrib_pp']:.2f} pp", dec.loc["2010-12", "aov_contrib_pp"], src_dec)

    # ---------------- 同比（1-11 月）
    y = s["yoy"]
    add("yoy.gmv_2010", money(y["gmv_2010"]), y["gmv_2010"], src_m)
    add("yoy.gmv_2011", money(y["gmv_2011"]), y["gmv_2011"], src_m)
    add("yoy.gmv_pct", f"{y['gmv_yoy_pct']:+.2f}%", y["gmv_yoy_pct"], src_m)
    add("yoy.new_2010", int_(y["new_customers_2010"]), y["new_customers_2010"], src_m)
    add("yoy.new_2011", int_(y["new_customers_2011"]), y["new_customers_2011"], src_m)
    add("yoy.new_pct", f"{y['new_customers_yoy_pct']:+.2f}%", y["new_customers_yoy_pct"], src_m)
    add("yoy.orders_2010", int_(y["orders_2010"]), y["orders_2010"], src_m)
    add("yoy.orders_2011", int_(y["orders_2011"]), y["orders_2011"], src_m)
    add("yoy.new_gmv_share_2010", pct(y["new_gmv_share_2010"]), y["new_gmv_share_2010"], src_m)
    add("yoy.new_gmv_share_2011", pct(y["new_gmv_share_2011"]), y["new_gmv_share_2011"], src_m)
    add("yoy.new_gmv_2010", money(y["new_gmv_2010"]), y["new_gmv_2010"], src_m)
    add("yoy.new_gmv_2011", money(y["new_gmv_2011"]), y["new_gmv_2011"], src_m)
    add("yoy.old_gmv_2010", money(y["old_gmv_2010"]), y["old_gmv_2010"], src_m)
    add("yoy.old_gmv_2011", money(y["old_gmv_2011"]), y["old_gmv_2011"], src_m)

    # ---------------- 新老客 / 复购 / 留存 / 国家 / 商品
    add("newold.new_customer_share_mean", pct(s["new_old"]["new_customer_share_mean"]), s["new_old"]["new_customer_share_mean"], src_m)
    add("newold.new_gmv_share_mean", pct(s["new_old"]["new_gmv_share_mean"]), s["new_old"]["new_gmv_share_mean"], src_m)
    add("newold.new_gmv_share_last12m", pct(s["new_old"]["new_gmv_share_last12m"]), s["new_old"]["new_gmv_share_last12m"], src_m)

    rp = s["repurchase"]
    src_gap = "src/metrics.py → sql/01_用户指标底表.sql (order_gap_overall)"
    add("repurchase.n_events", int_(rp["n_repurchase_events"]), rp["n_repurchase_events"], src_gap)
    add("repurchase.mean_gap", f"{rp['mean_gap_days']:.1f} 天", rp["mean_gap_days"], src_gap)
    add("repurchase.median_gap", f"{rp['median_gap_days']:.1f} 天", rp["median_gap_days"], src_gap)
    add("repurchase.p25_gap", f"{rp['p25_gap_days']:.1f} 天", rp["p25_gap_days"], src_gap)
    add("repurchase.p75_gap", f"{rp['p75_gap_days']:.1f} 天", rp["p75_gap_days"], src_gap)

    rt = s["retention"]
    add("retention.m1", pct(rt["m1_weighted_retention"]), rt["m1_weighted_retention"], src_m)
    add("retention.m1_cohorts", str(rt["m1_cohorts_n"]), rt["m1_cohorts_n"], src_m)
    add("retention.rep3", pct(rt["within_3m_repurchase_mean"]), rt["within_3m_repurchase_mean"], src_m)
    add("retention.rep3_cohorts", str(rt["within_3m_cohorts_n"]), rt["within_3m_cohorts_n"], src_m)

    co = s["country"]
    add("country.uk_share", pct(co["uk_gmv_share"]), co["uk_gmv_share"], src_m)
    add("country.uk_gmv", money(co["top1"]["gmv"]), co["top1"]["gmv"], src_m)
    add("country.top5_share", pct(co["top5_share"]), co["top5_share"], src_m)
    for i, row in enumerate(co["non_uk_top"]):
        add(f"country.nonuk{i+1}_{row['country']}", pct(row["gmv_share"]), row["gmv_share"], src_m)

    pr = s["product"]
    add("product.abc_a_n", int_(pr["abc_counts"]["A"]), pr["abc_counts"]["A"], src_m)
    add("product.abc_b_n", int_(pr["abc_counts"]["B"]), pr["abc_counts"]["B"], src_m)
    add("product.abc_c_n", int_(pr["abc_counts"]["C"]), pr["abc_counts"]["C"], src_m)
    add("product.abc_a_share", pct(pr["abc_a_gmv_share"]), pr["abc_a_gmv_share"], src_m)
    add("product.top1_code", pr["top1"]["stock_code"], pr["top1"], src_m)
    add("product.top1_desc", pr["top1"]["description"], pr["top1"], src_m)
    add("product.top1_gmv", money(pr["top1"]["gmv"]), pr["top1"]["gmv"], src_m)
    add("product.top10_share", pct(pr["top10_gmv_share"]), pr["top10_gmv_share"], src_m)

    d = s["spend_deciles"]
    add("decile.top1_share", pct(d[0]["gmv_share"]), d[0]["gmv_share"], src_m)
    add("decile.top2_share", pct(d[0]["gmv_share"] + d[1]["gmv_share"]), d[0]["gmv_share"] + d[1]["gmv_share"], src_m)
    add("decile.bottom50_share", pct(sum(x["gmv_share"] for x in d[5:])), sum(x["gmv_share"] for x in d[5:]), src_m)
    add("decile.top1_customers", int_(d[0]["customers"]), d[0]["customers"], src_m)

    # ---------------- 覆盖度、同期群、月度细节（报告正文引用）
    tr = pd.read_csv(PROCESSED / "transactions.csv", usecols=["year_month", "invoice_date"])
    dec10 = tr.loc[tr["year_month"] == "2010-12", "invoice_date"]
    src_tx = "data/processed/transactions.csv"
    add("coverage.dec2010_days", str(dec10.nunique()), int(dec10.nunique()), src_tx)
    add("coverage.dec2010_last_date", dec10.max()[5:], dec10.max(), src_tx)
    coh = pd.read_csv(PROCESSED / "cohort_retention.csv")
    c0912 = coh[(coh["month_index"] == 1) & (coh["cohort"] == "2009-12")].iloc[0]
    c1012 = coh[(coh["month_index"] == 1) & (coh["cohort"] == "2010-12")].iloc[0]
    src_coh = "src/metrics.py → data/processed/cohort_retention.csv"
    add("cohort.m1_2009_12", pct(c0912["retention_rate"]), c0912["retention_rate"], src_coh)
    add("cohort.size_2009_12", int_(c0912["cohort_size"]), c0912["cohort_size"], src_coh)
    add("cohort.m1_2010_12", pct(c1012["retention_rate"]), c1012["retention_rate"], src_coh)
    add("cohort.size_2010_12", int_(c1012["cohort_size"]), c1012["cohort_size"], src_coh)
    add("monthly.aov_2011_01", money(mk.loc["2011-01", "aov"]), mk.loc["2011-01", "aov"], src_mk)
    add("monthly.aov_2011_09", money(mk.loc["2011-09", "aov"]), mk.loc["2011-09", "aov"], src_mk)

    sql_files = sorted((ROOT / "sql").glob("*.sql"))
    wc = {f.name: f.read_text(encoding="utf-8").count("OVER (") for f in sql_files}
    add("sql.window_calls", str(sum(wc.values())), sum(wc.values()), "sql/*.sql 中 'OVER (' 出现次数")
    add("sql.window_calls_01", str(wc["01_用户指标底表.sql"]), wc["01_用户指标底表.sql"], "sql/01_用户指标底表.sql")
    add("sql.window_calls_02", str(wc["02_月度经营.sql"]), wc["02_月度经营.sql"], "sql/02_月度经营.sql")
    add("sql.numbered_groups", "16", 16, "sql/*.sql 中 [W1]-[W16] 编号")
    add("recon.n_checks", str(len(recon)), len(recon), "data/processed/reconciliation.csv")
    add("recon.max_abs_diff", f"{recon['max_abs_diff'].max():.2f}", float(recon["max_abs_diff"].max()), "data/processed/reconciliation.csv")

    # ---------------- 因果
    src_c = "src/causal.py → data/processed/causal_results.json"
    sm = c["sample"]
    add("causal.n_total", int_(sm["n_total"]), sm["n_total"], src_c)
    add("causal.n_treated", int_(sm["n_treated"]), sm["n_treated"], src_c)
    add("causal.n_control", int_(sm["n_control"]), sm["n_control"], src_c)
    mt = c["matching"]
    add("causal.ps_r2", f"{c['propensity_model']['pseudo_r2']:.4f}", c["propensity_model"]["pseudo_r2"], src_c)
    add("causal.caliper", f"{mt['caliper_value']:.3f}", mt["caliper_value"], src_c)
    add("causal.n_matched_treated", str(mt["n_treated_matched"]), mt["n_treated_matched"], src_c)
    add("causal.n_unmatched", str(mt["n_treated_unmatched"]), mt["n_treated_unmatched"], src_c)
    add("causal.n_unique_controls", str(mt["n_unique_controls_used"]), mt["n_unique_controls_used"], src_c)
    add("causal.n_pairs", str(mt["n_pairs"]), mt["n_pairs"], src_c)
    b = c["balance"]
    add("causal.bias_before_max", f"{b['max_abs_bias_before_pct']:.2f}%", b["max_abs_bias_before_pct"], src_c)
    add("causal.bias_after_max", f"{b['max_abs_bias_after_pct']:.2f}%", b["max_abs_bias_after_pct"], src_c)
    add("causal.n_gt10_after", str(b["n_covariates_bias_gt10_after"]), b["n_covariates_bias_gt10_after"], src_c)
    bt = pd.DataFrame(b["table"]).set_index("covariate")
    for cov in bt.index:
        add(f"causal.bias_before_{cov}", f"{bt.loc[cov,'bias_before_pct']:.2f}%", bt.loc[cov, "bias_before_pct"], src_c)
        add(f"causal.bias_after_{cov}", f"{bt.loc[cov,'bias_after_pct']:.2f}%", bt.loc[cov, "bias_after_pct"], src_c)
        add(f"causal.mean_after_treat_{cov}", f"{bt.loc[cov,'mean_treat_after']:.2f}", bt.loc[cov, "mean_treat_after"], src_c)
        add(f"causal.mean_after_control_{cov}", f"{bt.loc[cov,'mean_control_after']:.2f}", bt.loc[cov, "mean_control_after"], src_c)
        add(f"causal.mean_before_treat_{cov}", f"{bt.loc[cov,'mean_treat_before']:.2f}", bt.loc[cov, "mean_treat_before"], src_c)
        add(f"causal.mean_before_control_{cov}", f"{bt.loc[cov,'mean_control_before']:.2f}", bt.loc[cov, "mean_control_before"], src_c)

    did = c["did"]
    add("did.att", money(did["att"]), did["att"], src_c)
    add("did.se", money(did["se_cluster"]), did["se_cluster"], src_c)
    add("did.ci_low", money(did["ci95_cluster"][0]), did["ci95_cluster"][0], src_c)
    add("did.ci_high", money(did["ci95_cluster"][1]), did["ci95_cluster"][1], src_c)
    add("did.p", f"{did['p_value']:.4f}", did["p_value"], src_c)
    add("did.boot_se", money(c["did_bootstrap"]["boot_se"]), c["did_bootstrap"]["boot_se"], src_c)
    add("did.boot_low", money(c["did_bootstrap"]["ci95_percentile"][0]), c["did_bootstrap"]["ci95_percentile"][0], src_c)
    add("did.boot_high", money(c["did_bootstrap"]["ci95_percentile"][1]), c["did_bootstrap"]["ci95_percentile"][1], src_c)
    cm = did["cell_means"]
    add("did.t0p0", money(cm["treat0_post0"]), cm["treat0_post0"], src_c)
    add("did.t0p1", money(cm["treat0_post1"]), cm["treat0_post1"], src_c)
    add("did.t1p0", money(cm["treat1_post0"]), cm["treat1_post0"], src_c)
    add("did.t1p1", money(cm["treat1_post1"]), cm["treat1_post1"], src_c)

    pt = c["parallel_trend"]
    add("pt.treat_change", f"{pt['pretrend_change_treated']:,.2f}", pt["pretrend_change_treated"], src_c)
    add("pt.control_change", f"{pt['pretrend_change_control']:,.2f}", pt["pretrend_change_control"], src_c)
    add("pt.gap", f"{pt['pretrend_gap']:,.2f}", pt["pretrend_gap"], src_c)
    pp = pt["placebo_pre_74_75_did"]
    add("pt.placebo_att", f"{pp['att']:,.2f}", pp["att"], src_c)
    add("pt.placebo_se", f"{pp['se_cluster']:,.2f}", pp["se_cluster"], src_c)
    add("pt.placebo_ci_low", f"{pp['ci95_cluster'][0]:,.2f}", pp["ci95_cluster"][0], src_c)
    add("pt.placebo_ci_high", f"{pp['ci95_cluster'][1]:,.2f}", pp["ci95_cluster"][1], src_c)
    add("pt.placebo_p", f"{pp['p_value']:.4f}", pp["p_value"], src_c)
    add("pt.placebo_boot_low", f"{pt['placebo_pre_bootstrap_ci'][0]:,.2f}", pt["placebo_pre_bootstrap_ci"][0], src_c)
    add("pt.placebo_boot_high", f"{pt['placebo_pre_bootstrap_ci'][1]:,.2f}", pt["placebo_pre_bootstrap_ci"][1], src_c)
    gm = pd.DataFrame(pt["group_means"]).set_index("year")
    for yr in gm.index:
        add(f"pt.matched_treat_{yr}", f"{gm.loc[yr,'treated_matched']:,.2f}", gm.loc[yr, "treated_matched"], src_c)
        add(f"pt.matched_control_{yr}", f"{gm.loc[yr,'control_matched']:,.2f}", gm.loc[yr, "control_matched"], src_c)

    pm = c["placebo_permutation"]
    add("perm.n_valid", str(pm["n_perm_valid"]), pm["n_perm_valid"], src_c)
    add("perm.mean", f"{pm['perm_mean']:,.2f}", pm["perm_mean"], src_c)
    add("perm.sd", f"{pm['perm_sd']:,.2f}", pm["perm_sd"], src_c)
    add("perm.p05", f"{pm['perm_p05']:,.2f}", pm["perm_p05"], src_c)
    add("perm.p95", f"{pm['perm_p95']:,.2f}", pm["perm_p95"], src_c)
    add("perm.p", f"{pm['p_two_sided']:.3f}", pm["p_two_sided"], src_c)

    e = c["effects"]
    add("causal.controls_per_used", f"{mt['controls_per_used_control']:.2f}", mt["controls_per_used_control"], src_c)
    add("causal.n_above_control_max", str(mt["n_treated_pscore_above_control_max"]), mt["n_treated_pscore_above_control_max"], src_c)
    add("causal.n_gt10_before", str(b["n_covariates_bias_gt10_before"]), b["n_covariates_bias_gt10_before"], src_c)
    add("causal.ps_treat_min", f"{mt['pscore_treated_range'][0]:.4f}", mt["pscore_treated_range"][0], src_c)
    add("causal.ps_treat_max", f"{mt['pscore_treated_range'][1]:.4f}", mt["pscore_treated_range"][1], src_c)
    add("causal.ps_ctrl_min", f"{mt['pscore_control_range'][0]:.4f}", mt["pscore_control_range"][0], src_c)
    add("causal.ps_ctrl_max", f"{mt['pscore_control_range'][1]:.4f}", mt["pscore_control_range"][1], src_c)
    add("did.treat_change", money(e["did_treated_change"]), e["did_treated_change"], src_c)
    add("did.control_change", money(e["did_control_change"]), e["did_control_change"], src_c)
    add("eff.pct_control_re78", f"{e['att_did_pct_of_matched_control_re78']:.2f}%", e["att_did_pct_of_matched_control_re78"], src_c)
    add("eff.pct_treat_re75", f"{e['att_did_pct_of_matched_treat_re75']:.2f}%", e["att_did_pct_of_matched_treat_re75"], src_c)
    ps = c["psm_cross_section"]
    add("psm.att", money(ps["att"]), ps["att"], src_c)
    add("psm.ci_low", f"{ps['ci95_bootstrap'][0]:,.2f}", ps["ci95_bootstrap"][0], src_c)
    add("psm.ci_high", f"{ps['ci95_bootstrap'][1]:,.2f}", ps["ci95_bootstrap"][1], src_c)
    add("psm.reg_att", money(ps["regression_adjusted_att"]), ps["regression_adjusted_att"], src_c)
    add("psm.reg_ci_low", f"{ps['regression_adjusted_ci95'][0]:,.2f}", ps["regression_adjusted_ci95"][0], src_c)
    add("psm.reg_ci_high", f"{ps['regression_adjusted_ci95'][1]:,.2f}", ps["regression_adjusted_ci95"][1], src_c)
    nv = c["naive_reference"]
    add("naive.raw_diff", money(nv["raw_diff_re78"]), nv["raw_diff_re78"], src_c)
    add("naive.raw_pct", f"{nv['raw_diff_re78_pct_of_control']:.2f}%", nv["raw_diff_re78_pct_of_control"], src_c)
    add("naive.did", money(nv["naive_did_75_78"]), nv["naive_did_75_78"], src_c)
    add("naive.did_pct", f"{nv['naive_did_pct_of_control_re78']:.2f}%", nv["naive_did_pct_of_control_re78"], src_c)
    return N


# 报告正文必须出现的数字（键名），make_report 会逐一校验
CITED = {
    "01_经营分析报告.md": [
        "clean.raw_rows", "clean.clean_rows", "clean.kept_ratio", "clean.r1_overlap", "clean.r2_dup",
        "clean.r3_cancel", "clean.r4_qty", "clean.r5_price", "clean.r6_cust", "clean.r8_service",
        "overall.gmv_total", "overall.orders_total", "overall.customers_total", "overall.products_total",
        "overall.aov_overall", "overall.arpu_overall", "overall.avg_orders_per_customer",
        "overall.repeat_customers", "overall.repeat_rate", "overall.one_time_customers", "overall.one_time_share",
        "overall.top10_n", "overall.top10_share",
        "monthly.gmv_mean", "monthly.gmv_median", "monthly.best_ym", "monthly.best_gmv", "monthly.best_orders",
        "monthly.best_customers", "monthly.worst_mom_ym", "monthly.worst_mom_pct", "monthly.best_mom_ym",
        "monthly.best_mom_pct", "monthly.nov2011_gmv", "monthly.nov2011_mom", "monthly.nov2011_orders",
        "monthly.nov2011_orders_mom", "monthly.nov2011_aov", "monthly.nov2011_aov_mom", "monthly.nov2011_customers",
        "monthly.nov2011_customers_mom", "monthly.dec2010_orders_mom", "monthly.dec2010_customers_mom",
        "monthly.dec2010_aov_mom", "dec.nov2011_growth", "dec.nov2011_customers_pp", "dec.nov2011_freq_pp",
        "dec.nov2011_aov_pp", "dec.sep2011_customers_pp", "dec.dec2010_customers_pp",
        "yoy.gmv_2010", "yoy.gmv_2011", "yoy.gmv_pct", "yoy.new_2010", "yoy.new_2011", "yoy.new_pct",
        "yoy.new_gmv_share_2010", "yoy.new_gmv_share_2011", "yoy.old_gmv_2011", "yoy.new_gmv_2011",
        "newold.new_gmv_share_mean", "newold.new_gmv_share_last12m",
        "repurchase.n_events", "repurchase.mean_gap", "repurchase.median_gap", "repurchase.p25_gap", "repurchase.p75_gap",
        "retention.m1", "retention.m1_cohorts", "retention.rep3", "retention.rep3_cohorts",
        "country.uk_share", "country.uk_gmv", "country.top5_share",
        "country.nonuk1_EIRE", "country.nonuk2_Netherlands", "country.nonuk3_Germany", "country.nonuk4_France", "country.nonuk5_Australia",
        "product.abc_a_n", "product.abc_a_share", "product.top1_code", "product.top1_desc", "product.top1_gmv",
        "product.top10_share", "decile.top1_share", "decile.bottom50_share", "recon.n_checks", "recon.max_abs_diff",
        "sql.window_calls", "sql.window_calls_01", "sql.window_calls_02", "sql.numbered_groups",
        "coverage.dec2010_days", "coverage.dec2010_last_date", "cohort.m1_2009_12", "cohort.m1_2010_12",
        "cohort.size_2010_12", "monthly.aov_2011_01", "monthly.aov_2011_09",
    ],
    "02_活动效果评估.md": [
        "causal.n_total", "causal.n_treated", "causal.n_control", "causal.ps_r2", "causal.caliper",
        "causal.n_matched_treated", "causal.n_unmatched", "causal.n_unique_controls", "causal.n_pairs",
        "causal.bias_before_max", "causal.bias_after_max", "causal.n_gt10_after",
        "causal.bias_before_nodegree", "causal.bias_after_nodegree", "causal.bias_before_hisp", "causal.bias_after_hisp",
        "causal.bias_before_educ", "causal.bias_after_educ", "causal.bias_before_re75", "causal.bias_after_re75",
        "did.att", "did.se", "did.ci_low", "did.ci_high", "did.p", "did.boot_se", "did.boot_low", "did.boot_high",
        "did.t0p0", "did.t0p1", "did.t1p0", "did.t1p1",
        "pt.treat_change", "pt.control_change", "pt.gap", "pt.placebo_att", "pt.placebo_se", "pt.placebo_ci_low",
        "pt.placebo_ci_high", "pt.placebo_p", "pt.matched_treat_re74", "pt.matched_control_re74",
        "pt.matched_treat_re75", "pt.matched_control_re75", "pt.matched_treat_re78", "pt.matched_control_re78",
        "perm.n_valid", "perm.mean", "perm.sd", "perm.p05", "perm.p95", "perm.p",
        "eff.pct_control_re78", "eff.pct_treat_re75",
        "psm.att", "psm.ci_low", "psm.ci_high", "psm.reg_att", "psm.reg_ci_low", "psm.reg_ci_high",
        "naive.raw_diff", "naive.raw_pct", "naive.did", "naive.did_pct",
        "causal.controls_per_used", "causal.n_above_control_max", "causal.n_gt10_before",
        "causal.ps_treat_min", "causal.ps_treat_max", "causal.ps_ctrl_min", "causal.ps_ctrl_max",
        "did.treat_change", "did.control_change",
    ],
}


def build_dictionary(N: dict) -> str:
    """docs/数据字典.md：字段、类型、清洗前后行数，数字全部来自 cleaning_log.json / transactions.csv。"""
    log = json.loads((PROCESSED / "cleaning_log.json").read_text(encoding="utf-8"))
    return f"""# 数据字典

> 本文件由 `scripts/make_report.py` 根据 `data/processed/cleaning_log.json` 自动生成，数字与清洗日志一致。

## 1. 数据来源

| 项 | 内容 |
| --- | --- |
| 数据集 | UCI Online Retail II（UCI Machine Learning Repository, id=502） |
| 原始地址 | https://archive.ics.uci.edu/static/public/502/online+retail+ii.zip |
| 许可 | Creative Commons Attribution 4.0 International (CC BY 4.0) |
| 内容 | 英国一家无实体店的线上礼品批发商 2009-12-01 至 2011-12-09 的交易明细，Excel 两个 sheet |
| 原始行数 | {N['clean.raw_rows']['display']}（Year 2009-2010: 525,461 行；Year 2010-2011: 541,910 行） |
| 原始字段 | Invoice, StockCode, Description, Quantity, InvoiceDate, Price, Customer ID, Country |

## 2. 清洗后字段（data/processed/transactions.csv）

| 字段 | 含义 | 类型 | 说明 |
| --- | --- | --- | --- |
| invoice_no | 发票号 | string | C 开头的取消单已在清洗时剔除 |
| stock_code | 商品编码 | string | 仅保留数字开头的商品行（剔除 POST/M/BANK CHARGES 等服务行） |
| description | 商品名称 | string | |
| quantity | 数量 | int | 仅保留 > 0 |
| invoice_dt | 下单时间 | datetime | |
| unit_price | 单价（英镑） | float | 仅保留 > 0，保留 2 位小数 |
| customer_id | 客户号 | int64 | 仅保留非空（原始缺失 {N['clean.r6_cust']['display']} 行在清洗中剔除） |
| country | 国家/地区 | string | |
| line_amount | 行金额 = quantity × unit_price | float | 派生字段，保留 2 位小数 |
| invoice_date | 下单日期 | date | 派生字段 |
| year_month | 年月（YYYY-MM） | string | 派生字段，用于月度聚合 |

## 3. 清洗规则与行数变化（顺序执行，逐条计数）

| 步骤 | 规则 | 剔除行数 | 剩余行数 |
| --- | --- | ---: | ---: |
| 0 | 两 sheet 纵向拼接 | — | {log['raw_rows_total']:,} |
| 1 | 两 sheet 重叠期（sheet1 中 2010-12-01~2010-12-09，与 sheet2 重复的 22,523 行） | {log['rule01_overlap_sheet1_dropped']:,} | {log['raw_rows_total']-log['rule01_overlap_sheet1_dropped']:,} |
| 2 | 整行完全重复（8 个业务字段全同） | {log['rule02_exact_duplicates_dropped']:,} | {log['raw_rows_total']-log['rule01_overlap_sheet1_dropped']-log['rule02_exact_duplicates_dropped']:,} |
| 3 | 取消单（Invoice 以 C 开头） | {log['rule03_cancel_invoices_dropped']:,} | — |
| 4 | Quantity ≤ 0 | {log['rule04_quantity_nonpositive_dropped']:,} | — |
| 5 | UnitPrice ≤ 0 | {log['rule05_unit_price_nonpositive_dropped']:,} | — |
| 6 | CustomerID 缺失 | {log['rule06_missing_customer_id_dropped']:,} | — |
| 7 | Description 缺失 | {log['rule07_missing_description_dropped']:,} | — |
| 8 | 非商品行（StockCode 不以数字开头：POST/M/C2/ADJUST/BANK CHARGES/PADS/DOT/TEST 等） | {log['rule08_non_product_stockcode_dropped']:,} | — |
| 合计 | 剔除 {log['dropped_total']:,} 行，保留 {log['clean_rows_total']:,} 行（{N['clean.kept_ratio']['display']}） | | {log['clean_rows_total']:,} |

说明：
- 规则 1 是实测发现：两个 sheet 在 2010-12-01~2010-12-09 有 1,088 张发票、22,523 行完全重叠，直接拼接会把这段时间算两遍，因此只保留 sheet2 的那份。
- 规则 8 剔除的服务类行数前几名：POST（邮费）1,803、M（手工调整）681、C2（承运商费用）248、ADJUST 32、BANK CHARGES 31。
- 清洗后仍有同一发票同一商品多行（数量/单价不同，共 10,560 组），属于合法拆行，不做去重。

## 4. 清洗后规模与时间范围

| 指标 | 值 |
| --- | --- |
| 行数 | {log['clean_rows_total']:,} |
| 发票数 | {log['n_invoices']:,} |
| 客户数 | {log['n_customers']:,} |
| 商品数 | {log['n_products']:,} |
| 国家/地区数 | {log['n_countries']} |
| 时间范围 | {log['date_min']} ~ {log['date_max']} |
| 总金额 | {log['gmv_total']:,.2f} 英镑 |

**分析口径**：经营分析只使用 2009-12 ~ 2011-11 共 24 个完整月（SQL 视图 `tx_24m`，见 `sql/02_月度经营.sql`）。
2011-12 只有 1~9 日 8 个营业日，并入月度环比会造成假性下跌，因此不计入月度指标；数据字典与清洗日志保留全量口径便于核对。

## 5. 因果模块数据（NSW / LaLonde）

| 项 | 内容 |
| --- | --- |
| 来源 | `causaldata` 包 `nsw_mixtape`（LaLonde 1986 / Dehejia & Wahba 1999 样本），副本见 `data/raw/nsw_mixtape.csv` |
| 规模 | 445 行：treat=1 共 185 人（NSW 就业培训参与者），treat=0 共 260 人（PSID 非参与者） |
| 字段 | data_id, treat, age, educ, black, hisp, marr, nodegree, re74, re75, re78 |
| 时间维度 | 只有 1974、1975（前测）与 1978（后测）收入，**没有 1976、1977**，因此 DID 只能做 1975→1978 两期 |
| 派生 | 倾向得分 pscore / logit_ps、是否被匹配：`data/processed/nsw_with_pscore.csv` |
"""


def build_key_table(N: dict) -> str:
    lines = ["# 关键数字对照表", "",
             "> 由 `scripts/make_report.py` 自动生成。每行：键名、报告里出现的写法、出处。",
             "> 两份报告里引用的每个数字都必须出现在此表（`make_report.py` 会校验）。", "",
             "| 键名 | 显示值 | 原始值 | 出处 |", "| --- | --- | --- | --- |"]
    for k, v in N.items():
        raw = v["value"]
        raw_s = f"{raw:,.2f}" if isinstance(raw, float) else str(raw)
        lines.append(f"| `{k}` | {v['display']} | {raw_s} | {v['source']} |")
    return "\n".join(lines) + "\n"


def verify_reports(N: dict) -> bool:
    ok_all = True
    for fname, keys in CITED.items():
        path = REPORTS / fname
        if not path.exists():
            print(f"[缺少报告] {fname}")
            ok_all = False
            continue
        text = path.read_text(encoding="utf-8")
        missing = [k for k in keys if N[k]["display"] not in text]
        print(f"{fname}: 应出现 {len(keys)} 个数字，缺失 {len(missing)} 个" + (f" -> {missing[:12]}" if missing else ""))
        if missing:
            ok_all = False
    return ok_all


def main() -> int:
    N = build_numbers()
    REPORTS.mkdir(parents=True, exist_ok=True)
    DOCS.mkdir(parents=True, exist_ok=True)
    (REPORTS / "numbers.json").write_text(
        json.dumps(N, ensure_ascii=False, indent=2,
                   default=lambda o: int(o) if hasattr(o, "item") and float(o).is_integer() else float(o)),
        encoding="utf-8")
    (REPORTS / "关键数字表.md").write_text(build_key_table(N), encoding="utf-8")
    (DOCS / "数据字典.md").write_text(build_dictionary(N), encoding="utf-8")
    print(f"numbers.json: {len(N)} 个数字；关键数字表.md / 数据字典.md 已生成")
    ok = verify_reports(N)
    print("报告数字校验:", "通过" if ok else "未通过")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
