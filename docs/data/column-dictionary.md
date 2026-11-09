# Column dictionary — retail mart (`mart`)

Business-facing names for the TPC-DS-derived POC mart. Agent + glossary must use these meanings.

| Table | Column | Type | Meaning | Join / notes |
|-------|--------|------|---------|--------------|
| `fact_store_sales` | `sale_date` | DATE | Calendar day of sale (partition key) | → `dim_date.date_key` |
| `fact_store_sales` | `store_id` | BIGINT | Selling store | → `dim_store.store_id` |
| `fact_store_sales` | `item_id` | BIGINT | SKU sold | → `dim_item.item_id` |
| `fact_store_sales` | `customer_id` | BIGINT | Buyer; `-1` = unknown | → `dim_customer` |
| `fact_store_sales` | `promo_id` | BIGINT | Promo on line; `0` = none | → `dim_promotion` |
| `fact_store_sales` | `quantity` | BIGINT | Units sold | |
| `fact_store_sales` | `net_paid` | DOUBLE | Amount paid after discount, before tax | Margin numerator/denom |
| `fact_store_sales` | `cost` | DOUBLE | Merchandise cost for the line | Margin |
| `fact_store_sales` | `ext_sales` | DOUBLE | Extended sales (pre-discount) | |
| `fact_store_sales` | `channel` | VARCHAR | `store` or `web` | E6 |
| `fact_store_returns` | `return_date` | DATE | Day of return | → `dim_date` |
| `fact_store_returns` | `store_id` | BIGINT | Return store | → `dim_store` |
| `fact_store_returns` | `item_id` | BIGINT | Returned SKU | → `dim_item` |
| `fact_store_returns` | `ticket_ref` | BIGINT | Original ticket reference | |
| `fact_store_returns` | `return_amt` | DOUBLE | Return amount | E4 numerator |
| `fact_store_returns` | `return_qty` | BIGINT | Units returned | |
| `fact_inventory` | `inv_date` | DATE | Snapshot day | **Semi-additive** — do not SUM across dates |
| `fact_inventory` | `warehouse_id` | BIGINT | Warehouse | → `dim_warehouse` |
| `fact_inventory` | `item_id` | BIGINT | SKU | → `dim_item` |
| `fact_inventory` | `on_hand_qty` | DOUBLE | Units on hand that day | E5 |
| `dim_date` | `date_key` | DATE | Surrogate = calendar date | PK |
| `dim_date` | `cal_date` | DATE | Same as date_key | |
| `dim_date` | `fiscal_year` | INT | Retail fiscal year | E1/E2/E7 |
| `dim_date` | `fiscal_quarter` | INT | 1–4 | |
| `dim_date` | `fiscal_week` | INT | Fiscal week of year | E2 |
| `dim_date` | `iso_week` | INT | ISO week | |
| `dim_store` | `store_id` | BIGINT | Store key | PK |
| `dim_store` | `store_name` | VARCHAR | Display name | |
| `dim_store` | `region` | VARCHAR | e.g. East, West | |
| `dim_store` | `open_date` | DATE | Opened | same-store rule |
| `dim_store` | `close_date` | DATE | Closed; NULL if open | |
| `dim_item` | `item_id` | BIGINT | SKU | PK |
| `dim_item` | `item_name` | VARCHAR | Display | |
| `dim_item` | `category` | VARCHAR | Merch category | E1/E3/E5 |
| `dim_item` | `brand` | VARCHAR | Brand | E7 |
| `dim_item` | `class` | VARCHAR | Class | |
| `dim_customer` | `customer_id` | BIGINT | Customer | PK |
| `dim_customer` | `segment` | VARCHAR | Segment label | |
| `dim_promotion` | `promo_id` | BIGINT | Promo | PK |
| `dim_promotion` | `promo_name` | VARCHAR | Display | |
| `dim_promotion` | `status` | VARCHAR | `draft` / `approved` / `ended` | allow-list write |
| `dim_promotion` | `owner` | VARCHAR | Steward | allow-list write |
| `dim_promotion` | `start_date` | DATE | Promo start | |
| `dim_promotion` | `end_date` | DATE | Promo end | |
| `dim_promotion` | `mechanic` | VARCHAR | e.g. `markdown`, `holiday` | |
| `dim_warehouse` | `warehouse_id` | BIGINT | Warehouse | PK |
| `dim_warehouse` | `region` | VARCHAR | Region | E5 |
