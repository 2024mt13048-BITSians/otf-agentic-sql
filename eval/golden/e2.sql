-- E2: same-store East sales by fiscal week, FY2001 vs FY2000 (store-level YoY)
WITH same_stores AS (
  SELECT store_id, store_name
  FROM mart.dim_store
  WHERE region = 'East'
    AND open_date < DATE '2000-01-01'
    AND (close_date IS NULL OR close_date > DATE '2001-12-31')
),
by_week AS (
  SELECT st.store_id,
         st.store_name,
         d.fiscal_year,
         d.fiscal_week,
         SUM(s.net_paid) AS sales
  FROM mart.fact_store_sales s
  JOIN mart.dim_date d ON d.date_key = s.sale_date
  JOIN same_stores st ON st.store_id = s.store_id
  WHERE d.fiscal_year IN (2000, 2001)
  GROUP BY st.store_id, st.store_name, d.fiscal_year, d.fiscal_week
),
pivoted AS (
  SELECT
    a.store_id,
    a.store_name,
    a.fiscal_week,
    a.sales AS sales_2001,
    b.sales AS sales_2000,
    (a.sales - b.sales) / NULLIF(b.sales, 0) AS pct_change
  FROM by_week a
  JOIN by_week b
    ON a.store_id = b.store_id
   AND a.fiscal_week = b.fiscal_week
   AND a.fiscal_year = 2001
   AND b.fiscal_year = 2000
)
SELECT store_id, store_name, fiscal_week, sales_2001, sales_2000, pct_change
FROM pivoted
ORDER BY pct_change ASC
LIMIT 10;
