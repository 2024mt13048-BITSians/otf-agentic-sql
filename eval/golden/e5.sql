-- E5: weeks of supply Electronics by region as-of 2001-12-01 (no SUM across dates)
WITH inv AS (
  SELECT w.region, AVG(f.on_hand_qty) AS avg_on_hand
  FROM mart.fact_inventory f
  JOIN mart.dim_item i ON i.item_id = f.item_id
  JOIN mart.dim_warehouse w ON w.warehouse_id = f.warehouse_id
  WHERE f.inv_date = DATE '2001-12-01'
    AND i.category = 'Electronics'
  GROUP BY w.region
),
weekly_sales AS (
  SELECT st.region, SUM(s.quantity) / 4.0 AS avg_weekly_units
  FROM mart.fact_store_sales s
  JOIN mart.dim_item i ON i.item_id = s.item_id
  JOIN mart.dim_store st ON st.store_id = s.store_id
  JOIN mart.dim_date d ON d.date_key = s.sale_date
  WHERE i.category = 'Electronics'
    AND d.cal_date BETWEEN DATE '2001-11-01' AND DATE '2001-11-28'
  GROUP BY st.region
)
SELECT inv.region,
       inv.avg_on_hand / NULLIF(ws.avg_weekly_units, 0) AS weeks_of_supply
FROM inv
LEFT JOIN weekly_sales ws ON ws.region = inv.region
ORDER BY inv.region;
