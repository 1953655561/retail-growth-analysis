-- 02_月度经营.sql
-- 月度经营指标：GMV/订单/客单/活跃客户/新客占比/环比(LAG)/累计(SUM OVER)/排名(RANK)/同比(LAG 12)
-- 时间口径：2009-12 ~ 2011-11（24 个完整月）

-- @name: monthly_kpi
-- [W11] LAG(gmv): 月度环比
-- [W12] SUM(gmv) OVER (ORDER BY ym): 累计 GMV
-- [W13] RANK() OVER (ORDER BY gmv DESC): 月度 GMV 排名
WITH monthly AS (
    SELECT DATE_TRUNC('month', invoice_dt)::DATE AS ym,
           ROUND(SUM(line_amount), 2) AS gmv,
           COUNT(DISTINCT invoice_no) AS orders,
           COUNT(DISTINCT customer_id) AS active_customers,
           SUM(quantity) AS units,
           ROUND(SUM(line_amount) / COUNT(DISTINCT invoice_no), 2) AS aov,
           ROUND(SUM(line_amount) / COUNT(DISTINCT customer_id), 2) AS arpu
    FROM tx_24m
    GROUP BY DATE_TRUNC('month', invoice_dt)::DATE
)
SELECT strftime(ym, '%Y-%m') AS ym,
       gmv, orders, active_customers, units, aov, arpu,
       ROUND(gmv / orders, 2) AS aov_check,
       LAG(gmv) OVER (ORDER BY ym) AS prev_gmv,                                              -- [W11]
       ROUND((gmv / LAG(gmv) OVER (ORDER BY ym) - 1) * 100, 2) AS gmv_mom_pct,
       ROUND((orders / LAG(orders) OVER (ORDER BY ym) - 1) * 100, 2) AS orders_mom_pct,
       ROUND((aov / LAG(aov) OVER (ORDER BY ym) - 1) * 100, 2) AS aov_mom_pct,
       ROUND((active_customers / LAG(active_customers) OVER (ORDER BY ym) - 1) * 100, 2) AS customers_mom_pct,
       ROUND(SUM(gmv) OVER (ORDER BY ym ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW), 2) AS cum_gmv, -- [W12]
       RANK() OVER (ORDER BY gmv DESC) AS gmv_rank,                                          -- [W13]
       LAG(gmv, 12) OVER (ORDER BY ym) AS gmv_last_year,
       ROUND((gmv / LAG(gmv, 12) OVER (ORDER BY ym) - 1) * 100, 2) AS gmv_yoy_pct            -- [W14] LAG 12 期做同比
FROM monthly
ORDER BY ym;

-- @name: monthly_decomposition
-- 月度 GMV 变动归因：GMV = 活跃客户 × 客单频次(订单/客户) × 客单价(GMV/订单)
-- 用对数贡献拆分环比增量：ΔlnGMV ≈ Δln(客户) + Δln(频次) + Δln(客单价)
WITH monthly AS (
    SELECT DATE_TRUNC('month', invoice_dt)::DATE AS ym,
           SUM(line_amount) AS gmv,
           COUNT(DISTINCT invoice_no) AS orders,
           COUNT(DISTINCT customer_id) AS customers
    FROM tx_24m GROUP BY 1
),
lagged AS (
    SELECT ym, gmv, orders, customers,
           LAG(gmv) OVER (ORDER BY ym) AS prev_gmv,
           LAG(orders) OVER (ORDER BY ym) AS prev_orders,
           LAG(customers) OVER (ORDER BY ym) AS prev_customers
    FROM monthly
)
SELECT strftime(ym, '%Y-%m') AS ym,
       ROUND((gmv - prev_gmv), 2) AS gmv_delta,
       ROUND(LN(gmv / prev_gmv) * 100, 2) AS gmv_log_growth_pct,
       ROUND(LN(customers / prev_customers) * 100, 2) AS customers_contrib_pp,
       ROUND(LN((orders / customers) / (prev_orders / prev_customers)) * 100, 2) AS frequency_contrib_pp,
       ROUND(LN((gmv / orders) / (prev_gmv / prev_orders)) * 100, 2) AS aov_contrib_pp
FROM lagged
ORDER BY ym;

-- @name: product_abc
-- 商品 GMV 排名 + 累计占比 + ABC 分层
-- [W15] SUM() OVER (ORDER BY gmv DESC): 商品累计 GMV（做 ABC 分类）
WITH prod AS (
    SELECT stock_code,
           ANY_VALUE(description) AS description,
           ROUND(SUM(line_amount), 2) AS gmv,
           SUM(quantity) AS units,
           COUNT(DISTINCT invoice_no) AS n_orders
    FROM tx_24m GROUP BY stock_code
)
SELECT stock_code, description, gmv, units, n_orders,
       RANK() OVER (ORDER BY gmv DESC) AS gmv_rank,
       ROUND(SUM(gmv) OVER (ORDER BY gmv DESC ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW)
             / SUM(gmv) OVER (), 4) AS cum_gmv_share,
       CASE WHEN SUM(gmv) OVER (ORDER BY gmv DESC ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW)
                 / SUM(gmv) OVER () <= 0.80 THEN 'A'
            WHEN SUM(gmv) OVER (ORDER BY gmv DESC ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW)
                 / SUM(gmv) OVER () <= 0.95 THEN 'B'
            ELSE 'C' END AS abc_class
FROM prod
ORDER BY gmv DESC;

-- @name: monthly_country_top
-- 每月 Top5 国家（分区排名），供看板下钻
-- [W16] RANK() OVER (PARTITION BY ym ORDER BY gmv DESC)
WITH mc AS (
    SELECT DATE_TRUNC('month', invoice_dt)::DATE AS ym, country,
           ROUND(SUM(line_amount), 2) AS gmv, COUNT(DISTINCT invoice_no) AS orders
    FROM tx_24m
    WHERE country <> 'United Kingdom'
    GROUP BY 1, 2
)
SELECT strftime(ym, '%Y-%m') AS ym, country, gmv, orders,
       RANK() OVER (PARTITION BY ym ORDER BY gmv DESC) AS country_rank_in_month
FROM mc
QUALIFY country_rank_in_month <= 5
ORDER BY ym, country_rank_in_month;
