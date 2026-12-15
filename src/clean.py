"""清洗 Online Retail II：合并两个 sheet → 去重叠 → 逐条规则过滤 → 输出清洗后明细与清洗日志。

规则顺序固定，每步命中的行数写入 data/processed/cleaning_log.json，
报告与数据字典里的所有「清洗前后行数」都来自这份日志，不手填。
"""
from __future__ import annotations

import json
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
RAW_XLSX = ROOT / "data" / "raw" / "online_retail_II.xlsx"
PROCESSED_DIR = ROOT / "data" / "processed"
SHEET_1 = "Year 2009-2010"
SHEET_2 = "Year 2010-2011"

# 两个 sheet 在 2010-12-01 至 2010-12-09 重叠（同一批发票），只保留 sheet2 的那份
OVERLAP_START = pd.Timestamp("2010-12-01")

RENAME = {
    "Invoice": "invoice_no",
    "StockCode": "stock_code",
    "Description": "description",
    "Quantity": "quantity",
    "InvoiceDate": "invoice_dt",
    "Price": "unit_price",
    "Customer ID": "customer_id",
    "Country": "country",
}


def load_raw() -> pd.DataFrame:
    """读取两个 sheet 并纵向拼接为一张原始明细表（未做任何过滤）。"""
    sheets = pd.read_excel(RAW_XLSX, sheet_name=[SHEET_1, SHEET_2])
    parts = []
    for name, frame in sheets.items():
        f = frame.rename(columns=RENAME).copy()
        f["source_sheet"] = name
        parts.append(f)
    return pd.concat(parts, ignore_index=True)


def clean_transactions(raw: pd.DataFrame) -> tuple[pd.DataFrame, dict]:
    """按固定顺序应用清洗规则，返回 (清洗后明细, 清洗日志)。"""
    log: dict = {}
    df = raw.copy()
    df["invoice_no"] = df["invoice_no"].astype(str).str.strip()
    df["stock_code"] = df["stock_code"].astype(str).str.strip().str.upper()
    df["description"] = df["description"].astype(str).str.strip()
    df["country"] = df["country"].astype(str).str.strip()
    df["invoice_dt"] = pd.to_datetime(df["invoice_dt"])

    log["raw_rows_by_sheet"] = {k: int(v) for k, v in df["source_sheet"].value_counts().items()}
    log["raw_rows_total"] = int(len(df))

    # 规则 1：两 sheet 重叠期（2010-12-01 ~ 2010-12-09）只保留 sheet2
    overlap_mask = (df["source_sheet"] == SHEET_1) & (df["invoice_dt"] >= OVERLAP_START)
    log["rule01_overlap_sheet1_dropped"] = int(overlap_mask.sum())
    df = df[~overlap_mask]

    # 规则 2：整行完全重复（8 个业务字段全同）
    biz_cols = list(RENAME.values())
    dup_mask = df.duplicated(subset=biz_cols, keep="first")
    log["rule02_exact_duplicates_dropped"] = int(dup_mask.sum())
    df = df[~dup_mask]

    # 规则 3：取消单（InvoiceNo 以 C 开头）
    cancel_mask = df["invoice_no"].str.upper().str.startswith("C")
    log["rule03_cancel_invoices_dropped"] = int(cancel_mask.sum())
    df = df[~cancel_mask]

    # 规则 4：数量 <= 0（退货/坏账调整等）
    qty_mask = df["quantity"] <= 0
    log["rule04_quantity_nonpositive_dropped"] = int(qty_mask.sum())
    df = df[~qty_mask]

    # 规则 5：单价 <= 0（赠品/坏账调整/录入错误）
    price_mask = df["unit_price"] <= 0
    log["rule05_unit_price_nonpositive_dropped"] = int(price_mask.sum())
    df = df[~price_mask]

    # 规则 6：CustomerID 缺失（无法归属到客户，客户级指标不可用）
    cust_mask = df["customer_id"].isna()
    log["rule06_missing_customer_id_dropped"] = int(cust_mask.sum())
    df = df[~cust_mask]

    # 规则 7：Description 缺失
    desc_mask = df["description"].isna() | df["description"].astype(str).str.strip().str.lower().isin(["", "nan", "none"])
    log["rule07_missing_description_dropped"] = int(desc_mask.sum())
    df = df[~desc_mask]

    # 规则 8：非商品行（POST 邮费、M 手工调整、BANK CHARGES、D 折扣、TEST 测试单等），
    #         以 StockCode 是否以数字开头判定；这些行不是商品销售，会污染商品/GMV 口径
    svc_mask = ~df["stock_code"].str.match(r"^\d")
    log["rule08_non_product_stockcode_dropped"] = int(svc_mask.sum())
    log["rule08_non_product_stockcode_examples"] = (
        df.loc[svc_mask, "stock_code"].value_counts().head(12).to_dict()
    )
    df = df[~svc_mask]

    # 派生字段
    df = df.copy()
    df["quantity"] = df["quantity"].astype(int)
    df["customer_id"] = df["customer_id"].astype("int64")
    df["unit_price"] = df["unit_price"].astype(float).round(2)
    df["line_amount"] = (df["quantity"] * df["unit_price"]).round(2)
    df["invoice_date"] = df["invoice_dt"].dt.normalize()
    df["year_month"] = df["invoice_dt"].dt.strftime("%Y-%m")

    out_cols = [
        "invoice_no", "stock_code", "description", "quantity", "invoice_dt",
        "unit_price", "customer_id", "country", "line_amount", "invoice_date", "year_month",
    ]
    df = df[out_cols].sort_values(["invoice_dt", "invoice_no", "stock_code"]).reset_index(drop=True)

    log["clean_rows_total"] = int(len(df))
    log["dropped_total"] = int(log["raw_rows_total"] - log["clean_rows_total"])
    log["kept_ratio"] = round(log["clean_rows_total"] / log["raw_rows_total"], 4)
    log["date_min"] = str(df["invoice_dt"].min())
    log["date_max"] = str(df["invoice_dt"].max())
    log["n_invoices"] = int(df["invoice_no"].nunique())
    log["n_customers"] = int(df["customer_id"].nunique())
    log["n_products"] = int(df["stock_code"].nunique())
    log["n_countries"] = int(df["country"].nunique())
    log["gmv_total"] = round(float(df["line_amount"].sum()), 2)
    return df, log


def run() -> tuple[pd.DataFrame, dict]:
    PROCESSED_DIR.mkdir(parents=True, exist_ok=True)
    raw = load_raw()
    clean, log = clean_transactions(raw)
    clean.to_csv(PROCESSED_DIR / "transactions.csv", index=False, encoding="utf-8")
    (PROCESSED_DIR / "cleaning_log.json").write_text(
        json.dumps(log, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    return clean, log


def print_summary(log: dict) -> None:
    print("== 清洗日志 ==")
    print(f"原始两 sheet 合计: {log['raw_rows_total']:,} 行 "
          f"({log['raw_rows_by_sheet']})")
    labels = [
        ("rule01_overlap_sheet1_dropped", "规则1 两sheet重叠期(sheet1的2010-12)"),
        ("rule02_exact_duplicates_dropped", "规则2 整行完全重复"),
        ("rule03_cancel_invoices_dropped", "规则3 取消单(C开头)"),
        ("rule04_quantity_nonpositive_dropped", "规则4 Quantity<=0"),
        ("rule05_unit_price_nonpositive_dropped", "规则5 UnitPrice<=0"),
        ("rule06_missing_customer_id_dropped", "规则6 CustomerID缺失"),
        ("rule07_missing_description_dropped", "规则7 Description缺失"),
        ("rule08_non_product_stockcode_dropped", "规则8 非商品行(POST/M/BANK CHARGES等)"),
    ]
    for k, name in labels:
        print(f"  {name:<40s} -{log[k]:>8,} 行")
    print(f"清洗后: {log['clean_rows_total']:,} 行 (保留 {log['kept_ratio']*100:.1f}%)，"
          f"共剔除 {log['dropped_total']:,} 行")
    print(f"覆盖: {log['date_min']} ~ {log['date_max']} | "
          f"{log['n_invoices']:,} 张发票 | {log['n_customers']:,} 位客户 | "
          f"{log['n_products']:,} 个商品 | {log['n_countries']} 个国家/地区")
    print(f"清洗后总销售额(GMV): {log['gmv_total']:,.2f} 英镑")


if __name__ == "__main__":
    _, log = run()
    print_summary(log)
