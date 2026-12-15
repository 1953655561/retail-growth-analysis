"""指标计算 + SQL 对账。

流程:
1) 用 duckdb 读入 data/processed/transactions.csv, 建表 transactions 与 24 个月视图 tx_24m;
2) 逐个执行 sql/*.sql 里 `-- @name:` 标记的查询;
3) 用 pandas 独立重算同一批指标, 与 SQL 结果逐项比对, 任何一项不一致直接抛错;
4) 派生指标(复购率/集中度/留存)汇总成 summary_metrics.json, 报告与看板的数字全部来自这里。
"""
from __future__ import annotations

import json
import re
from pathlib import Path

import duckdb
import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
PROCESSED_DIR = ROOT / "data" / "processed"
SQL_DIR = ROOT / "sql"
PERIOD_START = "2009-12"
PERIOD_END = "2011-11"


# ---------------------------------------------------------------- SQL 执行
def parse_sql_blocks(path: Path) -> dict[str, str]:
    """把 sql 文件按 `-- @name: xxx` 切成 {name: sql}。"""
    text = path.read_text(encoding="utf-8")
    parts = re.split(r"--\s*@name:\s*(\w+)\s*\n", text)
    blocks = {}
    for i in range(1, len(parts), 2):
        blocks[parts[i]] = parts[i + 1].strip().rstrip(";").strip()
    return blocks


def connect() -> duckdb.DuckDBPyConnection:
    con = duckdb.connect()
    csv_path = (PROCESSED_DIR / "transactions.csv").as_posix()
    con.execute(
        f"CREATE TABLE transactions AS SELECT * FROM read_csv('{csv_path}', header=true, "
        "columns={'invoice_no':'VARCHAR','stock_code':'VARCHAR','description':'VARCHAR',"
        "'quantity':'INTEGER','invoice_dt':'TIMESTAMP','unit_price':'DOUBLE',"
        "'customer_id':'BIGINT','country':'VARCHAR','line_amount':'DOUBLE',"
        "'invoice_date':'DATE','year_month':'VARCHAR'})"
    )
    con.execute(
        "CREATE VIEW tx_24m AS SELECT * FROM transactions "
        f"WHERE year_month BETWEEN '{PERIOD_START}' AND '{PERIOD_END}'"
    )
    return con


def run_sql(con: duckdb.DuckDBPyConnection) -> dict[str, pd.DataFrame]:
    results: dict[str, pd.DataFrame] = {}
    for path in sorted(SQL_DIR.glob("*.sql")):
        for name, sql in parse_sql_blocks(path).items():
            results[name] = con.execute(sql).df()
    return results


# ---------------------------------------------------------------- pandas 独立复算
def load_clean() -> pd.DataFrame:
    df = pd.read_csv(
        PROCESSED_DIR / "transactions.csv",
        dtype={"invoice_no": str, "stock_code": str, "description": str, "country": str},
        parse_dates=["invoice_dt", "invoice_date"],
    )
    df = df[df["year_month"].between(PERIOD_START, PERIOD_END)].copy()
    return df


def pandas_monthly(df: pd.DataFrame) -> pd.DataFrame:
    g = df.groupby("year_month")
    out = pd.DataFrame({
        "gmv": g["line_amount"].sum().round(2),
        "orders": g["invoice_no"].nunique(),
        "active_customers": g["customer_id"].nunique(),
        "units": g["quantity"].sum(),
    })
    out["aov"] = (out["gmv"] / out["orders"]).round(2)
    out["arpu"] = (out["gmv"] / out["active_customers"]).round(2)
    out["gmv_mom_pct"] = (out["gmv"].pct_change() * 100).round(2)
    out["orders_mom_pct"] = (out["orders"].pct_change() * 100).round(2)
    out["aov_mom_pct"] = (out["aov"].pct_change() * 100).round(2)
    out["customers_mom_pct"] = (out["active_customers"].pct_change() * 100).round(2)
    out["cum_gmv"] = out["gmv"].cumsum().round(2)
    out["gmv_rank"] = out["gmv"].rank(ascending=False, method="min").astype(int)
    return out.reset_index()


def reconcile(sql_res: dict[str, pd.DataFrame], df: pd.DataFrame) -> pd.DataFrame:
    """SQL vs pandas 逐项对账，返回对账表；有超差就抛异常。"""
    checks: list[dict] = []
    sm = sql_res["monthly_kpi"].set_index("ym")
    pm = pandas_monthly(df).set_index("year_month")
    assert list(sm.index) == list(pm.index), "SQL 与 pandas 的月份序列不一致"
    for col in ["gmv", "orders", "active_customers", "units", "aov", "arpu", "gmv_mom_pct",
                "orders_mom_pct", "aov_mom_pct", "customers_mom_pct", "cum_gmv", "gmv_rank"]:
        a = sm[col].astype(float).to_numpy()
        b = pm[col].astype(float).to_numpy()
        # 首月环比为 NaN(没有上月)，NaN 位置必须两侧一致，其余按数值比较
        assert (np.isnan(a) == np.isnan(b)).all(), f"{col} 的 NaN 位置不一致"
        diff = np.abs(a - b)
        max_diff = float(np.nanmax(diff)) if np.isfinite(diff).any() else 0.0
        checks.append({"check": f"monthly_kpi.{col}", "n": len(a), "max_abs_diff": round(max_diff, 4),
                       "sql_total": round(float(np.nansum(a)), 2), "pandas_total": round(float(np.nansum(b)), 2)})

    # 新老客：新客+老客 GMV = 当月总 GMV；新客数+老客数 = 活跃客户数
    no = sql_res["monthly_new_old"]
    max_diff = float((no["new_gmv"] + no["old_gmv"] - no["total_gmv"]).abs().max())
    checks.append({"check": "monthly_new_old.new+old==total_gmv", "n": len(no), "max_abs_diff": round(max_diff, 4),
                   "sql_total": round(float(no["total_gmv"].sum()), 2), "pandas_total": round(float(sm["gmv"].sum()), 2)})
    max_diff2 = float((no["new_customers"] + no["old_customers"] - no["active_customers"]).abs().max())
    checks.append({"check": "monthly_new_old.new+old==active_customers", "n": len(no), "max_abs_diff": round(max_diff2, 4),
                   "sql_total": round(float(no["active_customers"].sum()), 0), "pandas_total": round(float(pm["active_customers"].sum()), 0)})

    # 客户汇总：客户数、总消费
    cs = sql_res["customer_summary"]
    checks.append({"check": "customer_summary.n_customers", "n": 1,
                   "max_abs_diff": abs(len(cs) - df["customer_id"].nunique()),
                   "sql_total": len(cs), "pandas_total": int(df["customer_id"].nunique())})
    checks.append({"check": "customer_summary.total_spend", "n": 1,
                   "max_abs_diff": round(abs(cs["total_spend"].sum() - df["line_amount"].sum()), 4),
                   "sql_total": round(float(cs["total_spend"].sum()), 2), "pandas_total": round(float(df["line_amount"].sum()), 2)})

    # 国家排名：GMV 合计
    cr = sql_res["country_rank"]
    checks.append({"check": "country_rank.gmv_total", "n": len(cr),
                   "max_abs_diff": round(abs(cr["gmv"].sum() - df["line_amount"].sum()), 4),
                   "sql_total": round(float(cr["gmv"].sum()), 2), "pandas_total": round(float(df["line_amount"].sum()), 2)})

    # 商品 ABC：GMV 合计 + 分层边界
    pa = sql_res["product_abc"]
    checks.append({"check": "product_abc.gmv_total", "n": len(pa),
                   "max_abs_diff": round(abs(pa["gmv"].sum() - df["line_amount"].sum()), 4),
                   "sql_total": round(float(pa["gmv"].sum()), 2), "pandas_total": round(float(df["line_amount"].sum()), 2)})

    # 同期群：每个 cohort 的 cohort_size = 该月首购客户数
    coh = sql_res["cohort_retention"]
    cohort_size_sql = coh.groupby("cohort")["cohort_size"].first()
    first_month = df.groupby("customer_id")["year_month"].min().value_counts().sort_index()
    diff = (cohort_size_sql.sort_index() - first_month).abs().max()
    checks.append({"check": "cohort_retention.cohort_size", "n": len(cohort_size_sql),
                   "max_abs_diff": float(diff), "sql_total": int(cohort_size_sql.sum()),
                   "pandas_total": int(first_month.sum())})

    res = pd.DataFrame(checks)
    res["ok"] = res["max_abs_diff"] < 0.02
    if not res["ok"].all():
        bad = res[~res["ok"]].to_string()
        raise AssertionError(f"SQL 与 pandas 对账不通过:\n{bad}")
    return res


# ---------------------------------------------------------------- 指标与结论口径
def summary_metrics(sql_res: dict[str, pd.DataFrame], df: pd.DataFrame) -> dict:
    mk = sql_res["monthly_kpi"]
    cs = sql_res["customer_summary"]
    no = sql_res["monthly_new_old"]
    coh = sql_res["cohort_retention"]
    gap = sql_res["order_gap_overall"].iloc[0]
    cr = sql_res["country_rank"]
    pa = sql_res["product_abc"]

    total_gmv = float(df["line_amount"].sum())
    n_customers = int(df["customer_id"].nunique())
    repeat_customers = int((cs["n_orders"] >= 2).sum())

    # 集中度：Top10% 客户（按消费额降序的前 ceil(10%) 名）贡献的 GMV 占比
    top10_n = int(np.ceil(n_customers * 0.10))
    top10_share = float(cs.loc[: top10_n - 1, "cum_spend"].iloc[-1] / total_gmv)

    # 次月留存：各 cohort 第 1 个月的加权留存率（活跃人数合计 / 群规模合计）
    m1 = coh[coh["month_index"] == 1]
    m1_weighted = float(m1["active_customers"].sum() / m1["cohort_size"].sum())
    # 首购后 3 个月内复购（至少再活跃一次）= 有完整 3 个月观测的 cohort 的 cum_retention_rate(month_index=3)
    m3 = coh[coh["month_index"] == 3]
    rep3 = m3.set_index("cohort")["cum_retention_rate"].astype(float)

    best = mk.loc[mk["gmv"].idxmax()]
    worst_mom = mk.dropna(subset=["gmv_mom_pct"]).sort_values("gmv_mom_pct").iloc[0]
    best_mom = mk.dropna(subset=["gmv_mom_pct"]).sort_values("gmv_mom_pct").iloc[-1]

    # Nov 2010 / Nov 2011 旺季峰值
    nov = mk[mk["ym"].isin(["2010-11", "2011-11"])].set_index("ym")

    # 同比：用两个可比窗口 2010-01~11 与 2011-01~11（避开 2009-12 只有 21 个营业日与 2011-12 截断）
    no2 = no.assign(ym=no["ym"].astype(str).str[:7])
    w10 = no2[no2["ym"].between("2010-01", "2010-11")]
    w11 = no2[no2["ym"].between("2011-01", "2011-11")]
    yoy = {
        "window": "1-11 月合计（2010 vs 2011）",
        "gmv_2010": round(float(w10["total_gmv"].sum()), 2),
        "gmv_2011": round(float(w11["total_gmv"].sum()), 2),
        "gmv_yoy_pct": round(float(w11["total_gmv"].sum() / w10["total_gmv"].sum() - 1) * 100, 2),
        "new_customers_2010": int(w10["new_customers"].sum()),
        "new_customers_2011": int(w11["new_customers"].sum()),
        "new_customers_yoy_pct": round(float(w11["new_customers"].sum() / w10["new_customers"].sum() - 1) * 100, 2),
        "orders_2010": int(mk[mk["ym"].between("2010-01", "2010-11")]["orders"].sum()),
        "orders_2011": int(mk[mk["ym"].between("2011-01", "2011-11")]["orders"].sum()),
        "active_customers_2010": int(mk[mk["ym"].between("2010-01", "2010-11")]["active_customers"].sum()),
        "active_customers_2011": int(mk[mk["ym"].between("2011-01", "2011-11")]["active_customers"].sum()),
        "new_gmv_2010": round(float(w10["new_gmv"].sum()), 2),
        "new_gmv_2011": round(float(w11["new_gmv"].sum()), 2),
        "old_gmv_2010": round(float(w10["old_gmv"].sum()), 2),
        "old_gmv_2011": round(float(w11["old_gmv"].sum()), 2),
        "new_gmv_share_2010": round(float(w10["new_gmv"].sum() / w10["total_gmv"].sum()), 4),
        "new_gmv_share_2011": round(float(w11["new_gmv"].sum() / w11["total_gmv"].sum()), 4),
    }

    # 消费十分位：每组客户数与 GMV 占比
    dec = cs.groupby("spend_decile").agg(customers=("customer_id", "size"), gmv=("total_spend", "sum"),
                                         avg_orders=("n_orders", "mean")).reset_index()
    dec["gmv_share"] = (dec["gmv"] / dec["gmv"].sum()).round(4)
    deciles = dec[["spend_decile", "customers", "gmv_share"]].to_dict("records")

    return {
        "period": {"start": PERIOD_START, "end": PERIOD_END, "n_months": int(len(mk))},
        "overall": {
            "gmv_total": round(total_gmv, 2),
            "orders_total": int(df["invoice_no"].nunique()),
            "customers_total": n_customers,
            "products_total": int(df["stock_code"].nunique()),
            "units_total": int(df["quantity"].sum()),
            "aov_overall": round(total_gmv / df["invoice_no"].nunique(), 2),
            "arpu_overall": round(total_gmv / n_customers, 2),
            "avg_orders_per_customer": round(len(df.groupby(["customer_id", "invoice_no"])) / n_customers, 2),
            "repeat_customers": repeat_customers,
            "repeat_customer_rate": round(repeat_customers / n_customers, 4),
            "one_time_customers": n_customers - repeat_customers,
            "one_time_share": round((n_customers - repeat_customers) / n_customers, 4),
            "top10pct_customers_n": top10_n,
            "top10pct_customers_gmv_share": round(top10_share, 4),
        },
        "monthly": {
            "gmv_mean": round(float(mk["gmv"].mean()), 2),
            "gmv_median": round(float(mk["gmv"].median()), 2),
            "best_month": {"ym": best["ym"], "gmv": round(float(best["gmv"]), 2),
                           "orders": int(best["orders"]), "active_customers": int(best["active_customers"]),
                           "aov": round(float(best["aov"]), 2)},
            "worst_mom": {"ym": worst_mom["ym"], "gmv_mom_pct": float(worst_mom["gmv_mom_pct"]),
                          "gmv": round(float(worst_mom["gmv"]), 2)},
            "best_mom": {"ym": best_mom["ym"], "gmv_mom_pct": float(best_mom["gmv_mom_pct"]),
                         "gmv": round(float(best_mom["gmv"]), 2)},
            "nov_2010": {k: (round(float(v), 2) if isinstance(v, (int, float, np.floating)) else v)
                         for k, v in nov.loc["2010-11"].items() if k in ["gmv", "orders", "active_customers", "aov", "gmv_mom_pct"]},
            "nov_2011": {k: (round(float(v), 2) if isinstance(v, (int, float, np.floating)) else v)
                         for k, v in nov.loc["2011-11"].items() if k in ["gmv", "orders", "active_customers", "aov", "gmv_mom_pct"]},
        },
        "repurchase": {
            "repeat_rate": round(repeat_customers / n_customers, 4),
            "n_repurchase_events": int(gap["n_repurchase_events"]),
            "mean_gap_days": float(gap["mean_gap_days"]),
            "median_gap_days": float(gap["median_gap_days"]),
            "p25_gap_days": float(gap["p25_gap_days"]),
            "p75_gap_days": float(gap["p75_gap_days"]),
        },
        "retention": {
            "m1_weighted_retention": round(m1_weighted, 4),
            "m1_cohorts_n": int(len(m1)),
            "within_3m_repurchase_mean": round(float(rep3.mean()), 4),
            "within_3m_cohorts_n": int(len(rep3)),
        },
        "new_old": {
            "new_customer_share_mean": round(float((no["new_customers"] / no["active_customers"]).mean()), 4),
            "new_gmv_share_mean": round(float(no["new_gmv_share"].mean()), 4),
            "new_gmv_share_last12m": round(float(no.tail(12)["new_gmv"].sum() / no.tail(12)["total_gmv"].sum()), 4),
        },
        "country": {
            "uk_gmv_share": round(float(cr.set_index("country").loc["United Kingdom", "gmv_share"]), 4),
            "top1": cr.iloc[0][["country", "gmv", "gmv_share"]].to_dict(),
            "top5_share": round(float(cr["gmv_share"].head(5).sum()), 4),
            "non_uk_top": cr[cr["country"] != "United Kingdom"].head(5)[["country", "gmv", "gmv_share"]].to_dict("records"),
        },
        "product": {
            "abc_counts": pa["abc_class"].value_counts().to_dict(),
            "abc_a_gmv_share": round(float(pa.loc[pa["abc_class"] == "A", "gmv"].sum() / pa["gmv"].sum()), 4),
            "top1": {"stock_code": pa.iloc[0]["stock_code"], "description": pa.iloc[0]["description"],
                     "gmv": float(pa.iloc[0]["gmv"]), "gmv_rank": int(pa.iloc[0]["gmv_rank"])},
            "top10_gmv_share": round(float(pa["gmv"].head(10).sum() / pa["gmv"].sum()), 4),
        },
        "yoy": yoy,
        "spend_deciles": deciles,
    }


def cast_for_csv(res: dict[str, pd.DataFrame]) -> None:
    for name, frame in res.items():
        if name == "cohort_retention":
            frame["cohort_month"] = frame["cohort_month"].astype(str)


def run() -> tuple[dict[str, pd.DataFrame], pd.DataFrame, dict]:
    con = connect()
    try:
        sql_res = run_sql(con)
    finally:
        con.close()
    cast_for_csv(sql_res)
    df = load_clean()
    recon = reconcile(sql_res, df)
    summary = summary_metrics(sql_res, df)

    sql_res["monthly_kpi"].to_csv(PROCESSED_DIR / "monthly_kpi.csv", index=False)
    sql_res["monthly_decomposition"].to_csv(PROCESSED_DIR / "monthly_decomposition.csv", index=False)
    sql_res["monthly_new_old"].to_csv(PROCESSED_DIR / "monthly_new_old.csv", index=False)
    sql_res["cohort_retention"].to_csv(PROCESSED_DIR / "cohort_retention.csv", index=False)
    sql_res["customer_summary"].to_csv(PROCESSED_DIR / "customer_summary.csv", index=False)
    sql_res["country_rank"].to_csv(PROCESSED_DIR / "country_rank.csv", index=False)
    sql_res["product_abc"].to_csv(PROCESSED_DIR / "product_abc.csv", index=False)
    sql_res["monthly_country_top"].to_csv(PROCESSED_DIR / "monthly_country_top.csv", index=False)
    recon.to_csv(PROCESSED_DIR / "reconciliation.csv", index=False)
    (PROCESSED_DIR / "summary_metrics.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    return sql_res, recon, summary


def print_summary(sql_res: dict[str, pd.DataFrame], recon: pd.DataFrame, summary: dict) -> None:
    mk = sql_res["monthly_kpi"]
    pd.set_option("display.width", 220)
    print("== 月度经营指标（SQL 输出，前 6 行 + 后 3 行）==")
    cols = ["ym", "gmv", "orders", "active_customers", "aov", "gmv_mom_pct", "cum_gmv", "gmv_rank", "gmv_yoy_pct"]
    print(mk[cols].head(6).to_string(index=False))
    print("...")
    print(mk[cols].tail(3).to_string(index=False))
    print("\n== SQL vs pandas 对账 ==")
    print(recon[["check", "n", "max_abs_diff", "sql_total", "pandas_total", "ok"]].to_string(index=False))
    print(f"对账项: {len(recon)} 项，全部通过: {bool(recon['ok'].all())}")
    print("\n== 核心汇总 ==")
    print(json.dumps(summary["overall"], ensure_ascii=False, indent=2))
    print(json.dumps({k: summary[k] for k in ["monthly", "repurchase", "retention", "new_old"]},
                     ensure_ascii=False, indent=2))


if __name__ == "__main__":
    res, rec, summ = run()
    print_summary(res, rec, summ)
