-- E8: keyed promo approve (draft → approved). Preview companion runs first in tests.
UPDATE mart.dim_promotion
SET status = 'approved'
WHERE promo_id = 17 AND status = 'draft';
