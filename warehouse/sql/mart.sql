-- Retail mart DDL (logical). Physical tables are created by warehouse/seed.py as Iceberg.
-- Namespace: mart

-- fact_store_sales (ticket line)
--   sale_date DATE, store_id BIGINT, item_id BIGINT, customer_id BIGINT,
--   promo_id BIGINT, quantity BIGINT, net_paid DOUBLE, cost DOUBLE, ext_sales DOUBLE,
--   channel VARCHAR  -- 'store' | 'web' (E6)

-- fact_store_returns (return line)
--   return_date DATE, store_id BIGINT, item_id BIGINT, ticket_ref BIGINT,
--   return_amt DOUBLE, return_qty BIGINT

-- fact_inventory (item × warehouse × date snapshot; semi-additive)
--   inv_date DATE, warehouse_id BIGINT, item_id BIGINT, on_hand_qty DOUBLE

-- dim_date
--   date_key DATE PK, cal_date DATE, fiscal_year INT, fiscal_quarter INT, fiscal_week INT, iso_week INT

-- dim_store
--   store_id BIGINT, store_name VARCHAR, region VARCHAR, open_date DATE, close_date DATE

-- dim_item
--   item_id BIGINT, item_name VARCHAR, category VARCHAR, brand VARCHAR, class VARCHAR

-- dim_customer
--   customer_id BIGINT, segment VARCHAR

-- dim_promotion
--   promo_id BIGINT, promo_name VARCHAR, status VARCHAR, owner VARCHAR,
--   start_date DATE, end_date DATE, mechanic VARCHAR

-- dim_warehouse
--   warehouse_id BIGINT, region VARCHAR
