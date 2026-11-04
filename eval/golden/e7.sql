-- E7: revenue and units by brand on markdown, fiscal Q4 2001, brands over 10k
SELECT i.brand,
       SUM(s.net_paid) AS revenue,
       SUM(s.quantity) AS units
FROM mart.fact_store_sales s
JOIN mart.dim_item i ON i.item_id = s.item_id
JOIN mart.dim_promotion p ON p.promo_id = s.promo_id
JOIN mart.dim_date d ON d.date_key = s.sale_date
WHERE p.mechanic = 'markdown'
  AND d.fiscal_year = 2001
  AND d.fiscal_quarter = 4
GROUP BY i.brand
HAVING SUM(s.net_paid) > 10000
ORDER BY revenue DESC
LIMIT 500;
