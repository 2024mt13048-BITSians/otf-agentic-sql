-- E4: top stores by return rate, last 90 days as-of 2001-12-31, East
WITH bounds AS (
  SELECT DATE '2001-12-31' AS as_of,
         DATE '2001-12-31' - INTERVAL 90 DAY AS start_dt
),
sales AS (
  SELECT s.store_id, SUM(s.net_paid) AS sales_amt
  FROM mart.fact_store_sales s
  JOIN mart.dim_store st ON st.store_id = s.store_id
  CROSS JOIN bounds b
  WHERE st.region = 'East'
    AND s.sale_date BETWEEN b.start_dt AND b.as_of
  GROUP BY s.store_id
),
returns AS (
  SELECT r.store_id, SUM(r.return_amt) AS return_amt
  FROM mart.fact_store_returns r
  JOIN mart.dim_store st ON st.store_id = r.store_id
  CROSS JOIN bounds b
  WHERE st.region = 'East'
    AND r.return_date BETWEEN b.start_dt AND b.as_of
  GROUP BY r.store_id
)
SELECT st.store_id, st.store_name,
       coalesce(r.return_amt, 0) / NULLIF(s.sales_amt, 0) AS return_rate
FROM sales s
JOIN mart.dim_store st ON st.store_id = s.store_id
LEFT JOIN returns r ON r.store_id = s.store_id
ORDER BY return_rate DESC NULLS LAST
LIMIT 20;
