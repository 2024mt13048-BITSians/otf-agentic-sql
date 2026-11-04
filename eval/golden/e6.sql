-- E6: new vs returning customers, calendar Dec 2001, by channel
-- new = first purchase ever occurs in Dec 2001
WITH first_purchase AS (
  SELECT customer_id, MIN(sale_date) AS first_sale
  FROM mart.fact_store_sales
  WHERE customer_id <> -1
  GROUP BY customer_id
),
dec AS (
  SELECT s.customer_id, s.channel, SUM(s.net_paid) AS sales, COUNT(*) AS tickets
  FROM mart.fact_store_sales s
  JOIN mart.dim_date d ON d.date_key = s.sale_date
  WHERE d.cal_date BETWEEN DATE '2001-12-01' AND DATE '2001-12-31'
    AND s.customer_id <> -1
  GROUP BY s.customer_id, s.channel
)
SELECT
  dec.channel,
  CASE WHEN fp.first_sale BETWEEN DATE '2001-12-01' AND DATE '2001-12-31'
       THEN 'new' ELSE 'returning' END AS cohort,
  COUNT(*) AS customers,
  SUM(dec.sales) AS sales
FROM dec
JOIN first_purchase fp ON fp.customer_id = dec.customer_id
GROUP BY 1, 2
ORDER BY 1, 2;
