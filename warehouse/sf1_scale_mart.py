"""SF1-scale retail mart generator (DuckDB) — used when TPC-DS extension is unavailable.

Targets TPC-DS SF1 order-of-magnitude volumes:
  store_sales ~2.88M, store_returns ~288k, inventory ~2M (capped for POC),
  plus realistic dims. Keeps promo_id=17 as draft Winter Clearance for E8.

Store, item, and warehouse keys come from independent multiplicative hashes of the
row number. Deriving them all from `i % n` made every Electronics line land in an
East store with a promo, so E3 had no non-promo baseline and E5 had one region.

Deliberate structure, matching the TINY pack, so each scenario has something to find:
  Books cost 35% more (E1 worst margin), stores 10/20/30/40/50 open 2001-06-01
  (E2 same-store excludes them), and customers 100001+ first buy from 2001-12-01 (E6 new).
"""

from __future__ import annotations

import duckdb
import pyarrow as pa

# TPC-DS SF1 reference counts (approximate / capped where noted)
SF1_SALES = 2_880_404
SF1_RETURNS = 287_514
SF1_INVENTORY = 2_000_000  # full TPC-DS inventory ~11M; cap for laptop POC
SF1_CUSTOMERS = 100_000
SF1_ITEMS = 18_000
SF1_STORES = 50
SF1_WAREHOUSES = 10
SF1_PROMOS = 300
LATE_CUSTOMERS = 2_000

# Day offsets from 1998-01-01
STORE_OPEN_OFFSET = 1247  # 2001-06-01
DEC_2001_OFFSET = 1430  # 2001-12-01


def _mix(expr: str, multiplier: int) -> str:
    """Well-mixed 16-bit value from the high bits of a Knuth multiplicative hash."""
    return f"((({expr}) * {multiplier}) % 4294967296) // 65536"


ITEM_MIX, STORE_MIX, WAREHOUSE_MIX, CUSTOMER_MIX = 2654435761, 2246822519, 3266489917, 668265263


def build_sf1_scale_tables(
    *,
    sales_rows: int = SF1_SALES,
    returns_rows: int = SF1_RETURNS,
    inventory_rows: int = SF1_INVENTORY,
) -> dict[str, pa.Table]:
    con = duckdb.connect(database=":memory:")
    con.execute("SET memory_limit='22GB';")
    con.execute("SET threads=4;")
    print(
        f"  generating SF1-scale mart "
        f"(sales={sales_rows:,}, returns={returns_rows:,}, inv={inventory_rows:,})"
    )

    con.execute(
        f"""
        CREATE TABLE dim_date AS
        SELECT
          CAST(d AS DATE) AS date_key,
          CAST(d AS DATE) AS cal_date,
          CAST(year(d) AS BIGINT) AS fiscal_year,
          CAST(quarter(d) AS BIGINT) AS fiscal_quarter,
          CAST(week(d) AS BIGINT) AS fiscal_week,
          CAST(week(d) AS BIGINT) AS iso_week
        FROM (
          SELECT DATE '1998-01-01' + INTERVAL (i) DAY AS d
          FROM range(0, 1826) t(i)   -- ~5 years through 2002-12-31
        );
        """
    )

    con.execute(
        f"""
        CREATE TABLE dim_store AS
        SELECT
          CAST(i AS BIGINT) AS store_id,
          'Store ' || i AS store_name,
          CASE WHEN i % 2 = 0 THEN 'East' ELSE 'West' END AS region,
          CASE WHEN i % 10 = 0 THEN DATE '2001-06-01' ELSE DATE '1995-01-01' END AS open_date,
          CAST(NULL AS DATE) AS close_date
        FROM range(1, {SF1_STORES + 1}) t(i);
        """
    )

    con.execute(
        f"""
        CREATE TABLE dim_warehouse AS
        SELECT
          CAST(i AS BIGINT) AS warehouse_id,
          CASE WHEN i % 2 = 0 THEN 'East' ELSE 'West' END AS region
        FROM range(1, {SF1_WAREHOUSES + 1}) t(i);
        """
    )

    categories = "['Electronics','Books','Apparel','Home','Sports','Grocery']"
    brands = "['Sony','Dell','Apple','Acme','Penguin','Nike','Samsung']"
    con.execute(
        f"""
        CREATE TABLE dim_item AS
        SELECT
          CAST(i AS BIGINT) AS item_id,
          'Item ' || i AS item_name,
          {categories}[1 + CAST(i % 6 AS INTEGER)] AS category,
          {brands}[1 + CAST(i % 7 AS INTEGER)] AS brand,
          CASE WHEN i % 3 = 0 THEN 'A' WHEN i % 3 = 1 THEN 'B' ELSE 'C' END AS class
        FROM range(1, {SF1_ITEMS + 1}) t(i);
        """
    )

    con.execute(
        f"""
        CREATE TABLE dim_customer AS
        SELECT
          CAST(i AS BIGINT) AS customer_id,
          CASE WHEN i % 5 = 0 THEN 'loyal' ELSE 'standard' END AS segment
        FROM range(1, {SF1_CUSTOMERS + LATE_CUSTOMERS + 1}) t(i)
        UNION ALL
        SELECT -1, 'unknown';
        """
    )

    con.execute(
        f"""
        CREATE TABLE dim_promotion AS
        SELECT
          CAST(i AS BIGINT) AS promo_id,
          CASE
            WHEN i = 0 THEN 'None'
            WHEN i = 11 THEN 'Winter Holiday 2001'
            WHEN i = 17 THEN 'Winter Clearance'
            ELSE 'Promo ' || i
          END AS promo_name,
          CASE WHEN i = 17 THEN 'draft' ELSE 'approved' END AS status,
          CASE WHEN i = 17 THEN 'steward' WHEN i = 0 THEN 'system' ELSE 'marketing' END AS owner,
          CASE
            WHEN i = 11 THEN DATE '2001-11-15'
            WHEN i = 17 THEN DATE '2001-12-01'
            ELSE DATE '2000-01-01'
          END AS start_date,
          CASE
            WHEN i = 11 THEN DATE '2001-12-31'
            WHEN i = 17 THEN DATE '2001-12-31'
            ELSE DATE '2002-12-31'
          END AS end_date,
          CASE
            WHEN i = 0 THEN 'none'
            WHEN i = 11 THEN 'holiday'
            WHEN i = 17 OR i % 7 = 0 THEN 'markdown'
            ELSE 'promo'
          END AS mechanic
        FROM range(0, {SF1_PROMOS + 1}) t(i);
        """
    )

    print("  building fact_store_sales …")
    con.execute(
        f"""
        CREATE TABLE fact_store_sales AS
        WITH k AS (
          SELECT
            i,
            i % 1826 AS day_off,
            1 + {_mix("i", STORE_MIX)} % {SF1_STORES} AS raw_store,
            1 + {_mix("i", ITEM_MIX)} % {SF1_ITEMS} AS item_id
          FROM range({sales_rows}) t(i)
        )
        SELECT
          DATE '1998-01-01' + INTERVAL (day_off) DAY AS sale_date,
          -- a store that opens 2001-06-01 has no sales before it opens
          CAST(CASE WHEN raw_store % 10 = 0 AND day_off < {STORE_OPEN_OFFSET}
                    THEN raw_store - 1 ELSE raw_store END AS BIGINT) AS store_id,
          CAST(item_id AS BIGINT) AS item_id,
          CAST(CASE
                 WHEN i % 20 = 0 THEN -1
                 WHEN day_off >= {DEC_2001_OFFSET} AND (i // 1826) % 10 = 0
                   THEN {SF1_CUSTOMERS} + 1 + {_mix("i", CUSTOMER_MIX)} % {LATE_CUSTOMERS}
                 ELSE 1 + (i % {SF1_CUSTOMERS})
               END AS BIGINT) AS customer_id,
          CAST(CASE WHEN i % 11 = 0 THEN 11 WHEN i % 17 = 0 THEN 17 WHEN i % 9 = 0 THEN 0
                    ELSE (i % {SF1_PROMOS}) END AS BIGINT) AS promo_id,
          CAST(1 + (i % 5) AS BIGINT) AS quantity,
          CAST(10.0 + (i % 500) AS DOUBLE) AS net_paid,
          -- dim_item category index 1 is Books
          CAST((5.0 + (i % 250)) * CASE WHEN item_id % 6 = 1 THEN 1.35 ELSE 1.0 END AS DOUBLE) AS cost,
          CAST(12.0 + (i % 600) AS DOUBLE) AS ext_sales,
          CASE WHEN i % 4 = 0 THEN 'web' ELSE 'store' END AS channel
        FROM k;
        """
    )

    print("  building fact_store_returns …")
    con.execute(
        f"""
        CREATE TABLE fact_store_returns AS
        SELECT
          DATE '1998-01-01' + INTERVAL (i % 1826) DAY AS return_date,
          CAST(1 + {_mix("i", STORE_MIX)} % {SF1_STORES} AS BIGINT) AS store_id,
          CAST(1 + {_mix("i", ITEM_MIX)} % {SF1_ITEMS} AS BIGINT) AS item_id,
          CAST(i AS BIGINT) AS ticket_ref,
          CAST(5.0 + (i % 100) AS DOUBLE) AS return_amt,
          CAST(1 + (i % 3) AS BIGINT) AS return_qty
        FROM range({returns_rows}) t(i);
        """
    )

    print("  building fact_inventory …")
    con.execute(
        f"""
        CREATE TABLE fact_inventory AS
        SELECT
          DATE '2001-01-01' + INTERVAL (i % 365) DAY AS inv_date,
          CAST(1 + {_mix("i", WAREHOUSE_MIX)} % {SF1_WAREHOUSES} AS BIGINT) AS warehouse_id,
          CAST(1 + {_mix("i", ITEM_MIX)} % {SF1_ITEMS} AS BIGINT) AS item_id,
          CAST(10.0 + (i % 500) AS DOUBLE) AS on_hand_qty
        FROM range({inventory_rows}) t(i);
        """
    )

    names = [
        "dim_date",
        "dim_store",
        "dim_warehouse",
        "dim_item",
        "dim_customer",
        "dim_promotion",
        "fact_store_sales",
        "fact_store_returns",
        "fact_inventory",
    ]
    out: dict[str, pa.Table] = {}
    for name in names:
        arrow = con.execute(f"SELECT * FROM {name}").fetch_arrow_table()
        out[name] = arrow
        print(f"    {name}: {arrow.num_rows:,} rows")
    return out
