-- E3: Winter Holiday 2001 promo lift vs non-promo, Electronics
WITH holiday AS (
  SELECT promo_id
  FROM mart.dim_promotion
  WHERE promo_name = 'Winter Holiday 2001'
),
base AS (
  SELECT
    CASE WHEN s.promo_id IN (SELECT promo_id FROM holiday) THEN 'promo' ELSE 'non_promo' END AS bucket,
    SUM(s.net_paid) AS sales
  FROM mart.fact_store_sales s
  JOIN mart.dim_item i ON i.item_id = s.item_id
  JOIN mart.dim_date d ON d.date_key = s.sale_date
  WHERE i.category = 'Electronics'
    AND d.cal_date BETWEEN DATE '2001-11-15' AND DATE '2001-12-31'
    AND (s.promo_id IN (SELECT promo_id FROM holiday) OR s.promo_id = 0)
  GROUP BY 1
)
SELECT bucket, sales
FROM base
ORDER BY bucket;
