-- E8 preview: row that will be updated
SELECT promo_id, promo_name, status, owner, mechanic
FROM mart.dim_promotion
WHERE promo_id = 17 AND status = 'draft';
