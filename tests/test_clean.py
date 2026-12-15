"""清洗规则测试：用构造的小样本逐条验证规则顺序、计数与派生字段。"""
from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src import clean  # noqa: E402


def _raw_row(**kw):
    base = dict(
        invoice_no="100001", stock_code="85048", description="GLASS BALL", quantity=2,
        invoice_dt=pd.Timestamp("2011-03-01 10:00:00"), unit_price=5.0, customer_id=12345,
        country="United Kingdom", source_sheet=clean.SHEET_2,
    )
    base.update(kw)
    return base


def make_raw() -> pd.DataFrame:
    rows = [
        _raw_row(),                                                         # 有效
        _raw_row(invoice_no="100001", stock_code="85123A", quantity=3),      # 有效（同单）
        _raw_row(invoice_no="100002", stock_code="85048", quantity=1),       # 有效
        _raw_row(invoice_no="100002", stock_code="85048", quantity=1),       # 完全重复 -> 规则2
        _raw_row(invoice_no="C100003", stock_code="85048", quantity=-2),     # 取消单 -> 规则3
        _raw_row(invoice_no="100004", stock_code="85048", quantity=0),       # 数量<=0 -> 规则4
        _raw_row(invoice_no="100005", stock_code="85048", unit_price=0.0),   # 单价<=0 -> 规则5
        _raw_row(invoice_no="100006", stock_code="85048", customer_id=None), # 客户缺失 -> 规则6
        _raw_row(invoice_no="100007", stock_code="85048", description=None), # 描述缺失 -> 规则7
        _raw_row(invoice_no="100008", stock_code="POST", description="POSTAGE"),  # 服务行 -> 规则8
        # 规则1：sheet1 在 2010-12-01 之后的重叠行（与 sheet2 重复）
        _raw_row(invoice_no="900001", stock_code="85048",
                 invoice_dt=pd.Timestamp("2010-12-05 09:00:00"), source_sheet=clean.SHEET_1),
        # sheet1 在重叠期之前（2010-11）应保留
        _raw_row(invoice_no="900002", stock_code="85048",
                 invoice_dt=pd.Timestamp("2010-11-20 09:00:00"), source_sheet=clean.SHEET_1),
    ]
    return pd.DataFrame(rows)


def test_clean_rules_counts_and_output():
    raw = make_raw()
    df, log = clean.clean_transactions(raw)

    assert log["raw_rows_total"] == 12
    assert log["rule01_overlap_sheet1_dropped"] == 1
    assert log["rule02_exact_duplicates_dropped"] == 1
    assert log["rule03_cancel_invoices_dropped"] == 1
    assert log["rule04_quantity_nonpositive_dropped"] == 1
    assert log["rule05_unit_price_nonpositive_dropped"] == 1
    assert log["rule06_missing_customer_id_dropped"] == 1
    assert log["rule07_missing_description_dropped"] == 1
    assert log["rule08_non_product_stockcode_dropped"] == 1

    # 剩下 4 行：100001×2 + 100002×1 + 900002×1
    assert len(df) == 4
    assert log["clean_rows_total"] == 4
    assert set(df["invoice_no"]) == {"100001", "100002", "900002"}

    # 派生字段：line_amount = quantity × unit_price，year_month 格式
    row = df[(df["invoice_no"] == "100001") & (df["stock_code"] == "85123A")].iloc[0]
    assert row["line_amount"] == 15.0
    assert row["year_month"] == "2011-03"
    assert df["customer_id"].dtype == "int64"
    assert df["line_amount"].sum() == 10.0 + 15.0 + 5.0 + 10.0


def test_clean_keeps_legitimate_split_lines():
    """同一发票同一商品、数量不同的多行是合法拆行，不能被当成重复行剔除。"""
    raw = pd.DataFrame([
        _raw_row(invoice_no="200001", stock_code="85048", quantity=2, unit_price=5.0),
        _raw_row(invoice_no="200001", stock_code="85048", quantity=3, unit_price=5.0),
    ])
    df, log = clean.clean_transactions(raw)
    assert len(df) == 2
    assert log["rule02_exact_duplicates_dropped"] == 0
    assert df["line_amount"].sum() == 25.0


def test_clean_log_matches_real_dataset():
    """若已跑过真实数据，校验清洗日志与数据字典里引用的关键数字一致。"""
    import json

    log_path = ROOT / "data" / "processed" / "cleaning_log.json"
    if not log_path.exists():
        return
    log = json.loads(log_path.read_text(encoding="utf-8"))
    assert log["raw_rows_total"] == 1067371
    assert log["rule01_overlap_sheet1_dropped"] == 22523
    assert log["clean_rows_total"] == 776577
    assert log["clean_rows_total"] == log["raw_rows_total"] - log["dropped_total"]
