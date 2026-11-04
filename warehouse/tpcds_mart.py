"""TPC-DS SF* → business mart Arrow tables (via DuckDB dsdgen)."""

from __future__ import annotations

from pathlib import Path

import duckdb
import pyarrow as pa

# Prefer workspace-vendored extension when network INSTALL is blocked.
_EXT_CANDIDATES = [
    Path(__file__).resolve().parents[1] / ".duckdb_extensions" / "tpcds.duckdb_extension",
    Path.home() / ".duckdb" / "extensions" / "v1.5.5" / "linux_amd64" / "tpcds.duckdb_extension",
]


def _load_tpcds(con: duckdb.DuckDBPyConnection) -> None:
    for path in _EXT_CANDIDATES:
        if path.is_file():
            con.execute(f"LOAD '{path}'")
            print(f"  loaded tpcds extension from {path}")
            return
    con.execute("INSTALL tpcds; LOAD tpcds;")
    print("  loaded tpcds via INSTALL")


def build_sf_tables(scale: int = 1) -> dict[str, pa.Table]:
    """Generate TPC-DS at `scale` and map to mart business names."""
    con = duckdb.connect(database=":memory:")
    # Spill if needed
    con.execute("SET memory_limit='20GB';")
    con.execute("SET threads=4;")
    _load_tpcds(con)
    print(f"  CALL dsdgen(sf={scale}) … (this can take several minutes)")
    con.execute(f"CALL dsdgen(sf={scale});")
    print("  dsdgen done; transforming to mart …")

    queries: dict[str, str] = {
        "dim_date": """
            SELECT
              CAST(d_date AS DATE) AS date_key,
              CAST(d_date AS DATE) AS cal_date,
              CAST(d_year AS BIGINT) AS fiscal_year,
              CAST(d_qoy AS BIGINT) AS fiscal_quarter,
              CAST(d_week_seq AS BIGINT) AS fiscal_week,
              CAST(d_week_seq AS BIGINT) AS iso_week
            FROM date_dim
            WHERE d_date IS NOT NULL
        """,
        "dim_store": """
            SELECT
              CAST(s_store_sk AS BIGINT) AS store_id,
              coalesce(s_store_name, 'store-' || s_store_sk) AS store_name,
              coalesce(s_state, 'NA') AS region,
              coalesce(
                (SELECT CAST(d_date AS DATE) FROM date_dim d WHERE d.d_date_sk = s.s_rec_start_date_sk),
                DATE '1998-01-01'
              ) AS open_date,
              (SELECT CAST(d_date AS DATE) FROM date_dim d WHERE d.d_date_sk = s.s_closed_date_sk) AS close_date
            FROM store s
        """,
        "dim_warehouse": """
            SELECT
              CAST(w_warehouse_sk AS BIGINT) AS warehouse_id,
              coalesce(w_state, 'NA') AS region
            FROM warehouse
        """,
        "dim_item": """
            SELECT
              CAST(i_item_sk AS BIGINT) AS item_id,
              coalesce(i_item_desc, 'item-' || i_item_sk) AS item_name,
              coalesce(i_category, 'Unknown') AS category,
              coalesce(i_brand, 'Unknown') AS brand,
              coalesce(i_class, 'Unknown') AS class
            FROM item
        """,
        "dim_customer": """
            SELECT
              CAST(c_customer_sk AS BIGINT) AS customer_id,
              CASE
                WHEN c_preferred_cust_flag = 'Y' THEN 'loyal'
                ELSE 'standard'
              END AS segment
            FROM customer
        """,
        "dim_promotion": """
            SELECT
              CAST(p_promo_sk AS BIGINT) AS promo_id,
              coalesce(p_promo_name, 'promo-' || p_promo_sk) AS promo_name,
              CASE
                WHEN p_promo_sk = 17 THEN 'draft'
                ELSE 'approved'
              END AS status,
              CASE
                WHEN p_promo_sk = 17 THEN 'steward'
                ELSE 'marketing'
              END AS owner,
              coalesce(
                (SELECT CAST(d_date AS DATE) FROM date_dim d WHERE d.d_date_sk = p.p_start_date_sk),
                DATE '2000-01-01'
              ) AS start_date,
              coalesce(
                (SELECT CAST(d_date AS DATE) FROM date_dim d WHERE d.d_date_sk = p.p_end_date_sk),
                DATE '2001-12-31'
              ) AS end_date,
              CASE
                WHEN coalesce(p_channel_email, 'N') = 'Y' OR coalesce(p_channel_catalog, 'N') = 'Y'
                  THEN 'markdown'
                WHEN lower(coalesce(p_promo_name, '')) LIKE '%holiday%'
                  OR lower(coalesce(p_promo_name, '')) LIKE '%christmas%'
                  THEN 'holiday'
                ELSE 'promo'
              END AS mechanic
            FROM promotion p
            UNION ALL
            SELECT
              0 AS promo_id,
              'None' AS promo_name,
              'approved' AS status,
              'system' AS owner,
              DATE '1990-01-01' AS start_date,
              DATE '2099-12-31' AS end_date,
              'none' AS mechanic
        """,
        "fact_store_sales": """
            SELECT
              CAST(d.d_date AS DATE) AS sale_date,
              CAST(ss.ss_store_sk AS BIGINT) AS store_id,
              CAST(ss.ss_item_sk AS BIGINT) AS item_id,
              CAST(coalesce(ss.ss_customer_sk, -1) AS BIGINT) AS customer_id,
              CAST(coalesce(ss.ss_promo_sk, 0) AS BIGINT) AS promo_id,
              CAST(coalesce(ss.ss_quantity, 0) AS BIGINT) AS quantity,
              CAST(coalesce(ss.ss_net_paid, 0) AS DOUBLE) AS net_paid,
              CAST(coalesce(ss.ss_wholesale_cost, 0) * coalesce(ss.ss_quantity, 0) AS DOUBLE) AS cost,
              CAST(coalesce(ss.ss_ext_sales_price, 0) AS DOUBLE) AS ext_sales,
              'store' AS channel
            FROM store_sales ss
            JOIN date_dim d ON d.d_date_sk = ss.ss_sold_date_sk
            WHERE d.d_date IS NOT NULL
        """,
        "fact_store_returns": """
            SELECT
              CAST(d.d_date AS DATE) AS return_date,
              CAST(sr.sr_store_sk AS BIGINT) AS store_id,
              CAST(sr.sr_item_sk AS BIGINT) AS item_id,
              CAST(coalesce(sr.sr_ticket_number, 0) AS BIGINT) AS ticket_ref,
              CAST(coalesce(sr.sr_return_amt, 0) AS DOUBLE) AS return_amt,
              CAST(coalesce(sr.sr_return_quantity, 0) AS BIGINT) AS return_qty
            FROM store_returns sr
            JOIN date_dim d ON d.d_date_sk = sr.sr_returned_date_sk
            WHERE d.d_date IS NOT NULL
        """,
        "fact_inventory": """
            SELECT
              CAST(d.d_date AS DATE) AS inv_date,
              CAST(inv.inv_warehouse_sk AS BIGINT) AS warehouse_id,
              CAST(inv.inv_item_sk AS BIGINT) AS item_id,
              CAST(coalesce(inv.inv_quantity_on_hand, 0) AS DOUBLE) AS on_hand_qty
            FROM inventory inv
            JOIN date_dim d ON d.d_date_sk = inv.inv_date_sk
            WHERE d.d_date IS NOT NULL
        """,
    }

    # Ensure promo_id 17 exists as draft Winter Clearance for E8 even if TPC-DS lacks sk=17 name
    con.execute(
        """
        CREATE OR REPLACE TABLE mart_promo_patch AS
        SELECT * FROM (
          """
        + queries["dim_promotion"]
        + """
        )
        """
    )
    # Force E8 row shape if promo 17 exists; if not, insert synthetic
    has_17 = con.execute(
        "SELECT COUNT(*) FROM mart_promo_patch WHERE promo_id = 17"
    ).fetchone()[0]
    if has_17:
        con.execute(
            """
            UPDATE mart_promo_patch
               SET promo_name = 'Winter Clearance',
                   status = 'draft',
                   owner = 'steward',
                   mechanic = 'markdown'
             WHERE promo_id = 17
            """
        )
    else:
        con.execute(
            """
            INSERT INTO mart_promo_patch
            VALUES (17, 'Winter Clearance', 'draft', 'steward',
                    DATE '2001-12-01', DATE '2001-12-31', 'markdown')
            """
        )

    out: dict[str, pa.Table] = {}
    for name, sql in queries.items():
        print(f"  transform {name} …")
        if name == "dim_promotion":
            arrow = con.execute("SELECT * FROM mart_promo_patch").fetch_arrow_table()
        else:
            arrow = con.execute(sql).fetch_arrow_table()
        out[name] = arrow
        print(f"    → {arrow.num_rows:,} rows")
    return out
