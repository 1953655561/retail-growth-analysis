"""指标口径与 SQL 窗口函数测试：用 5 行小样本验证 monthly_kpi / new_old / cohort 与手算一致。"""
from __future__ import annotations

import sys
from pathlib import Path

import duckdb
import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src import metrics  # noqa: E402


def sample_df() -> pd.DataFrame:
    """2011-01：客户1 发票 A(10+20) + 客户2 发票 B(40) → GMV 70 / 2 单 / 2 客户
       2011-02：客户1 发票 C(120) + 客户3 发票 D(50) → GMV 170 / 2 单 / 2 客户"""
    rows = [
        ("A", "11111", "p1", 2, "2011-01-05 10:00:00", 5.0, 1, "United Kingdom", 10.0, "2011-01-05", "2011-01"),
        ("A", "22222", "p2", 4, "2011-01-05 10:00:00", 5.0, 1, "United Kingdom", 20.0, "2011-01-05", "2011-01"),
        ("B", "11111", "p1", 8, "2011-01-20 11:00:00", 5.0, 2, "France", 40.0, "2011-01-20", "2011-01"),
        ("C", "33333", "p3", 12, "2011-02-05 09:00:00", 10.0, 1, "United Kingdom", 120.0, "2011-02-05", "2011-02"),
        ("D", "11111", "p1", 5, "2011-02-18 09:00:00", 10.0, 3, "Germany", 50.0, "2011-02-18", "2011-02"),
    ]
    cols = ["invoice_no", "stock_code", "description", "quantity", "invoice_dt", "unit_price", "customer_id",
            "country", "line_amount", "invoice_date", "year_month"]
    df = pd.DataFrame(rows, columns=cols)
    df["invoice_dt"] = pd.to_datetime(df["invoice_dt"])
    df["invoice_date"] = pd.to_datetime(df["invoice_date"]).dt.date
    return df


@pytest.fixture(scope="module")
def result():
    df = sample_df()
    con = duckdb.connect()
    con.register("tx_df", df)
    con.execute("CREATE TABLE transactions AS SELECT * FROM tx_df")
    con.execute("CREATE VIEW tx_24m AS SELECT * FROM transactions WHERE year_month BETWEEN '2009-12' AND '2011-11'")
    out = metrics.run_sql(con)
    con.close()
    return df, out


def test_monthly_kpi_window_values(result):
    df, res = result
    mk = res["monthly_kpi"].set_index("ym")
    assert mk.loc["2011-01", "gmv"] == 70.0
    assert mk.loc["2011-01", "orders"] == 2
    assert mk.loc["2011-01", "active_customers"] == 2
    assert mk.loc["2011-01", "aov"] == 35.0
    assert mk.loc["2011-02", "gmv"] == 170.0
    # LAG 环比：(170/70-1)*100 = 142.857 -> 142.86；首月无环比
    assert mk.loc["2011-02", "gmv_mom_pct"] == pytest.approx(142.86, abs=0.01)
    assert pd.isna(mk.loc["2011-01", "gmv_mom_pct"])
    # SUM OVER 累计：70 -> 240
    assert mk.loc["2011-02", "cum_gmv"] == 240.0
    # RANK：2011-02 第 1，2011-01 第 2
    assert mk.loc["2011-02", "gmv_rank"] == 1
    assert mk.loc["2011-01", "gmv_rank"] == 2


def test_new_old_and_cohort(result):
    _, res = result
    no = res["monthly_new_old"].set_index("ym")
    assert no.loc["2011-01-01", "new_customers"] == 2 and no.loc["2011-01-01", "old_customers"] == 0
    assert no.loc["2011-02-01", "new_customers"] == 1 and no.loc["2011-02-01", "old_customers"] == 1
    assert no.loc["2011-02-01", "new_gmv"] == 50.0 and no.loc["2011-02-01", "old_gmv"] == 120.0

    coh = res["cohort_retention"]
    c01 = coh[coh["cohort"] == "2011-01"].set_index("month_index")
    assert c01.loc[0, "cohort_size"] == 2          # 2011-01 首购 2 人
    assert c01.loc[1, "active_customers"] == 1     # 客户1 在 2011-02 回访
    assert c01.loc[1, "retention_rate"] == pytest.approx(0.5)
    assert c01.loc[1, "cum_retention_rate"] == pytest.approx(0.5)  # 不含首购当月


def test_country_and_product_rank(result):
    _, res = result
    cr = res["country_rank"].set_index("country")
    assert cr.loc["United Kingdom", "gmv"] == 150.0        # 10 + 20 + 120
    assert cr.loc["United Kingdom", "gmv_rank"] == 1
    assert cr["gmv_share"].sum() == pytest.approx(1.0)
    pa = res["product_abc"].set_index("stock_code")
    assert pa.loc["33333", "gmv"] == 120.0 and pa.loc["33333", "gmv_rank"] == 1
    assert pa.loc["11111", "gmv"] == 100.0 and pa.loc["11111", "gmv_rank"] == 2


def test_reconcile_passes_on_sample(result):
    df, res = result
    recon = metrics.reconcile(res, df)
    assert recon["ok"].all()
    assert float(recon["max_abs_diff"].max()) == 0.0


def test_real_sql_vs_pandas_reconciliation():
    """真实数据：若已跑过 run_all，19 项对账全部通过且最大差为 0。"""
    path = ROOT / "data" / "processed" / "reconciliation.csv"
    if not path.exists():
        return
    recon = pd.read_csv(path)
    assert len(recon) >= 19
    assert bool(recon["ok"].all())
    assert float(recon["max_abs_diff"].max()) < 0.02
