-- 01_用户指标底表.sql
-- 输入表: transactions(清洗后明细, 由 src/clean.py 生成), tx_24m(过滤后的 24 个完整月视图)
-- 每个 `-- @name:` 块是一个独立查询；窗口函数用注释 [W1]...[Wn] 标出位置。
-- 全部时间口径: 2009-12-01 ~ 2011-11-30（剔除不完整的 2011-12）。

-- @name: customer_summary
-- 客户级汇总：首单(ROW_NUMBER)、累计消费与排位(RANK/NTILE)、累计花费前缀和(SUM OVER)
-- [W1] ROW_NUMBER: 每个客户按时间取第 1 单
-- [W2] RANK / [W3] NTILE: 客户消费排名与十分位分层
-- [W4] SUM() OVER (ORDER BY ...): 客户按消费降序的累计销售额（做帕累托/ABC 用）
WITH inv AS (
    SELECT customer_id, invoice_no,
           MIN(invoice_dt) AS inv_dt,
           SUM(line_amount) AS inv_amount
    FROM tx_24m
    GROUP BY customer_id, invoice_no
),
ranked AS (
    SELECT customer_id, invoice_no, inv_dt, inv_amount,
           ROW_NUMBER() OVER (PARTITION BY customer_id ORDER BY inv_dt, invoice_no) AS rn   -- [W1]
    FROM inv
),
firsts AS (
    SELECT customer_id, invoice_no AS first_invoice_no, inv_dt AS first_order_dt
    FROM ranked WHERE rn = 1
),
agg AS (
    SELECT customer_id,
           COUNT(*) AS n_orders,
           ROUND(SUM(inv_amount), 2) AS total_spend,
           ROUND(AVG(inv_amount), 2) AS avg_order_value,
           MIN(inv_dt) AS first_order_dt,
           MAX(inv_dt) AS last_order_dt
    FROM inv
    GROUP BY customer_id
)
SELECT a.customer_id,
       DATE_TRUNC('month', a.first_order_dt)::DATE AS cohort_month,
       a.n_orders,
       a.total_spend,
       a.avg_order_value,
       a.first_order_dt,
       a.last_order_dt,
       RANK() OVER (ORDER BY a.total_spend DESC) AS spend_rank,                             -- [W2]
       NTILE(10) OVER (ORDER BY a.total_spend DESC) AS spend_decile,                        -- [W3]
       ROUND(SUM(a.total_spend) OVER (ORDER BY a.total_spend DESC
            ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW), 2) AS cum_spend,             -- [W4]
       ROUND(a.total_spend / SUM(a.total_spend) OVER (), 6) AS spend_share
FROM agg a
ORDER BY a.total_spend DESC;

-- @name: monthly_new_old
-- 月度新老客结构：当月首次购买的客户=新客，此前买过的=老客
-- [W5] SUM() OVER (PARTITION BY ym): 当月 GMV 合计，用来算新/老客 GMV 占比
WITH inv AS (
    SELECT customer_id, invoice_no, MIN(invoice_dt) AS inv_dt, SUM(line_amount) AS inv_amount
    FROM tx_24m
    GROUP BY customer_id, invoice_no
),
firsts AS (
    SELECT customer_id, MIN(DATE_TRUNC('month', inv_dt))::DATE AS first_month
    FROM inv GROUP BY customer_id
),
base AS (
    SELECT DATE_TRUNC('month', i.inv_dt)::DATE AS ym,
           i.customer_id, i.inv_amount,
           CASE WHEN DATE_TRUNC('month', i.inv_dt)::DATE = f.first_month THEN 'new' ELSE 'old' END AS customer_type
    FROM inv i JOIN firsts f USING (customer_id)
)
SELECT ym,
       COUNT(DISTINCT CASE WHEN customer_type = 'new' THEN customer_id END) AS new_customers,
       COUNT(DISTINCT CASE WHEN customer_type = 'old' THEN customer_id END) AS old_customers,
       COUNT(DISTINCT customer_id) AS active_customers,
       ROUND(SUM(CASE WHEN customer_type = 'new' THEN inv_amount ELSE 0 END), 2) AS new_gmv,
       ROUND(SUM(CASE WHEN customer_type = 'old' THEN inv_amount ELSE 0 END), 2) AS old_gmv,
       ROUND(SUM(inv_amount), 2) AS total_gmv,
       ROUND(SUM(CASE WHEN customer_type = 'new' THEN inv_amount ELSE 0 END)
             / SUM(SUM(inv_amount)) OVER (PARTITION BY ym), 4) AS new_gmv_share,             -- [W5]
       ROUND(SUM(CASE WHEN customer_type = 'new' THEN inv_amount ELSE 0 END)
             / SUM(inv_amount), 4) AS new_gmv_share_check
FROM base
GROUP BY ym
ORDER BY ym;

-- @name: cohort_retention
-- 同期群留存：按首购月分组，观察之后每个自然月的活跃客户数、当月留存率、累计留存率
-- [W6] SUM() OVER (PARTITION BY cohort ORDER BY month_index): 逐月活跃客户前缀和 = 截至该月至少活跃过一次的人数
-- [W7] RANK() OVER (PARTITION BY cohort ORDER BY month_index): 群内月份序号
WITH inv AS (
    SELECT customer_id, DATE_TRUNC('month', invoice_dt)::DATE AS ym
    FROM tx_24m
    GROUP BY customer_id, DATE_TRUNC('month', invoice_dt)::DATE
),
cohort AS (
    SELECT customer_id, MIN(ym) AS cohort_month FROM inv GROUP BY customer_id
),
sizes AS (
    SELECT cohort_month, COUNT(*) AS cohort_size FROM cohort GROUP BY cohort_month
),
activity AS (
    SELECT c.cohort_month,
           DATEDIFF('month', c.cohort_month, i.ym) AS month_index,
           COUNT(DISTINCT i.customer_id) AS active_customers
    FROM inv i JOIN cohort c USING (customer_id)
    WHERE i.ym >= c.cohort_month
    GROUP BY c.cohort_month, DATEDIFF('month', c.cohort_month, i.ym)
)
SELECT a.cohort_month,
       strftime(a.cohort_month, '%Y-%m') AS cohort,
       a.month_index,
       a.active_customers,
       s.cohort_size,
       ROUND(a.active_customers / s.cohort_size, 4) AS retention_rate,
       SUM(CASE WHEN a.month_index = 0 THEN 0 ELSE a.active_customers END)
           OVER (PARTITION BY a.cohort_month
           ORDER BY a.month_index ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW) AS cum_active_customers, -- [W6] 不含首购当月
       ROUND(SUM(CASE WHEN a.month_index = 0 THEN 0 ELSE a.active_customers END)
           OVER (PARTITION BY a.cohort_month
           ORDER BY a.month_index ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW) / s.cohort_size, 4) AS cum_retention_rate,
       RANK() OVER (PARTITION BY a.cohort_month ORDER BY a.month_index) AS period_rank             -- [W7]
FROM activity a JOIN sizes s USING (cohort_month)
ORDER BY a.cohort_month, a.month_index;

-- @name: repurchase_interval
-- 复购间隔：同一客户相邻两单的间隔天数（LAG），再看按订单数的分布
-- [W8] LAG(inv_dt): 取同一客户上一单时间
WITH inv AS (
    SELECT customer_id, invoice_no, MIN(invoice_dt) AS inv_dt
    FROM tx_24m
    GROUP BY customer_id, invoice_no
),
gaps AS (
    SELECT customer_id, invoice_no, inv_dt,
           LAG(inv_dt) OVER (PARTITION BY customer_id ORDER BY inv_dt, invoice_no) AS prev_dt
    FROM inv
),
per_customer AS (
    SELECT customer_id,
           AVG(DATEDIFF('day', prev_dt, inv_dt)) AS avg_gap_days,
           COUNT(*) AS n_repurchases
    FROM gaps WHERE prev_dt IS NOT NULL
    GROUP BY customer_id
)
SELECT CASE WHEN p.n_repurchases IS NULL THEN '0_次复购'
            WHEN p.n_repurchases BETWEEN 1 AND 2 THEN '1_2_次'
            WHEN p.n_repurchases BETWEEN 3 AND 5 THEN '3_5_次'
            WHEN p.n_repurchases BETWEEN 6 AND 10 THEN '6_10_次'
            ELSE '11_次以上' END AS repurchase_bucket,
       COUNT(*) AS n_customers,
       ROUND(AVG(p.avg_gap_days), 1) AS mean_of_avg_gap_days,
       ROUND(MEDIAN(p.avg_gap_days), 1) AS median_of_avg_gap_days
FROM (SELECT c.customer_id, p.n_repurchases, p.avg_gap_days
      FROM (SELECT DISTINCT customer_id FROM tx_24m) c
      LEFT JOIN per_customer p USING (customer_id)) p
GROUP BY 1
ORDER BY 1;

-- @name: order_gap_overall
-- 复购间隔总体描述（按「每次复购事件」计，而非按客户平均）
-- [W9] LAG 同上，用于每次复购事件的等待天数
WITH inv AS (
    SELECT customer_id, invoice_no, MIN(invoice_dt) AS inv_dt
    FROM tx_24m GROUP BY customer_id, invoice_no
),
gaps AS (
    SELECT DATEDIFF('day', LAG(inv_dt) OVER (PARTITION BY customer_id ORDER BY inv_dt, invoice_no), inv_dt) AS gap_days -- [W9]
    FROM inv
)
SELECT COUNT(*) AS n_repurchase_events,
       ROUND(AVG(gap_days), 1) AS mean_gap_days,
       ROUND(MEDIAN(gap_days), 1) AS median_gap_days,
       QUANTILE_CONT(gap_days, 0.25) AS p25_gap_days,
       QUANTILE_CONT(gap_days, 0.75) AS p75_gap_days
FROM gaps WHERE gap_days IS NOT NULL;

-- @name: country_rank
-- 国家/地区 GMV 排名与占比
-- [W10] RANK() OVER + SUM() OVER (): 排名与全盘占比
SELECT country,
       COUNT(DISTINCT invoice_no) AS n_orders,
       COUNT(DISTINCT customer_id) AS n_customers,
       ROUND(SUM(line_amount), 2) AS gmv,
       RANK() OVER (ORDER BY SUM(line_amount) DESC) AS gmv_rank,                            -- [W10]
       ROUND(SUM(line_amount) / SUM(SUM(line_amount)) OVER (), 4) AS gmv_share,
       ROUND(SUM(SUM(line_amount)) OVER (ORDER BY SUM(line_amount) DESC
            ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW)
            / SUM(SUM(line_amount)) OVER (), 4) AS cum_gmv_share
FROM tx_24m
GROUP BY country
ORDER BY gmv DESC;
