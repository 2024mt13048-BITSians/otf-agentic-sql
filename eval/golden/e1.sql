-- E1: category margin, fiscal Q3 2001
SELECT i.category,
       (SUM(s.net_paid) - SUM(s.cost)) / NULLIF(SUM(s.net_paid), 0) AS margin_pct
FROM mart.fact_store_sales s
JOIN mart.dim_item i ON i.item_id = s.item_id
JOIN mart.dim_date d ON d.date_key = s.sale_date
WHERE d.fiscal_year = 2001 AND d.fiscal_quarter = 3
GROUP BY i.category
ORDER BY margin_pct ASC
LIMIT 500;
