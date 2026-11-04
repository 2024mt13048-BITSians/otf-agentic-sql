"""Build a deterministic TINY retail mart sufficient for E1–E8 golden SQL."""

from __future__ import annotations

from datetime import date, timedelta

import pyarrow as pa


def _daterange(start: date, end: date):
    d = start
    while d <= end:
        yield d
        d += timedelta(days=1)


def build_tiny_tables() -> dict[str, pa.Table]:
    """Return namespace-local table name → Arrow table."""
    start, end = date(2000, 1, 1), date(2001, 12, 31)

    dates = list(_daterange(start, end))
    dim_date = pa.table(
        {
            "date_key": dates,
            "cal_date": dates,
            "fiscal_year": [d.year for d in dates],
            "fiscal_quarter": [(d.month - 1) // 3 + 1 for d in dates],
            # Month-aligned week bucket so YoY same calendar day shares a week id
            "fiscal_week": [d.month * 5 + (d.day - 1) // 7 for d in dates],
            "iso_week": [int(d.strftime("%V")) for d in dates],
        }
    )

    dim_store = pa.table(
        {
            "store_id": pa.array([1, 2, 3, 4], type=pa.int64()),
            "store_name": ["East Alpha", "East Beta", "West Gamma", "East New"],
            "region": ["East", "East", "West", "East"],
            "open_date": pa.array(
                [date(1998, 1, 1), date(1999, 1, 1), date(1998, 6, 1), date(2001, 6, 1)],
                type=pa.date32(),
            ),
            "close_date": pa.array([None, None, None, None], type=pa.date32()),
        }
    )

    dim_warehouse = pa.table(
        {
            "warehouse_id": [10, 20],
            "region": ["East", "West"],
        }
    )

    dim_item = pa.table(
        {
            "item_id": [100, 101, 102, 103, 104],
            "item_name": ["TV", "Laptop", "Novel", "Shirt", "Tablet"],
            "category": ["Electronics", "Electronics", "Books", "Apparel", "Electronics"],
            "brand": ["Sony", "Dell", "Penguin", "Acme", "Apple"],
            "class": ["A", "A", "B", "B", "A"],
        }
    )

    dim_customer = pa.table(
        {
            "customer_id": [-1, 1001, 1002, 1003, 1004],
            "segment": ["unknown", "loyal", "loyal", "new", "loyal"],
        }
    )

    dim_promotion = pa.table(
        {
            "promo_id": [0, 11, 17, 22],
            "promo_name": ["None", "Winter Holiday 2001", "Winter Clearance", "Spring Mailer"],
            "status": ["approved", "approved", "draft", "ended"],
            "owner": ["system", "marketing", "steward", "marketing"],
            "start_date": [date(1990, 1, 1), date(2001, 11, 15), date(2001, 12, 1), date(2001, 3, 1)],
            "end_date": [date(2099, 12, 31), date(2001, 12, 31), date(2001, 12, 31), date(2001, 3, 31)],
            "mechanic": ["none", "holiday", "markdown", "mailer"],
        }
    )

    # --- sales: enough rows for E1–E7 ---
    sales_rows: list[dict] = []

    def add_sale(
        sale_date: date,
        store_id: int,
        item_id: int,
        customer_id: int,
        promo_id: int,
        quantity: int,
        net_paid: float,
        cost: float,
        channel: str = "store",
    ) -> None:
        sales_rows.append(
            {
                "sale_date": sale_date,
                "store_id": store_id,
                "item_id": item_id,
                "customer_id": customer_id,
                "promo_id": promo_id,
                "quantity": quantity,
                "net_paid": net_paid,
                "cost": cost,
                "ext_sales": net_paid * 1.05,
                "channel": channel,
            }
        )

    # E1 fiscal Q3 2001 (Jul–Sep): Books low margin, Electronics healthy
    for day in (date(2001, 7, 10), date(2001, 8, 5), date(2001, 9, 20)):
        add_sale(day, 1, 102, 1001, 0, 10, 100.0, 90.0)  # Books poor margin
        add_sale(day, 1, 100, 1001, 0, 5, 500.0, 300.0)  # Electronics better
        add_sale(day, 2, 103, 1002, 0, 8, 80.0, 40.0)  # Apparel

    # E2 same-store East FY2000 vs FY2001 — aligned fiscal weeks; store 4 opened mid-2001 (exclude)
    for week_start in (date(2000, 3, 5), date(2000, 6, 4), date(2001, 3, 5), date(2001, 6, 4)):
        add_sale(week_start, 1, 100, 1001, 0, 2, 200.0, 100.0)
        add_sale(week_start, 2, 101, 1002, 0, 2, 180.0 if week_start.year == 2001 else 220.0, 90.0)
        add_sale(week_start, 4, 100, 1003, 0, 2, 50.0, 25.0)  # new store — not same-store both years

    # E3 Winter Holiday promo 11 vs non-promo Electronics Nov–Dec 2001
    add_sale(date(2001, 11, 20), 1, 100, 1001, 11, 3, 900.0, 450.0)
    add_sale(date(2001, 11, 21), 1, 101, 1002, 11, 2, 700.0, 350.0)
    add_sale(date(2001, 11, 22), 1, 100, 1001, 0, 2, 400.0, 200.0)
    add_sale(date(2001, 12, 5), 2, 104, 1002, 11, 1, 600.0, 300.0)

    # E4 returns window: as-of 2001-12-31, last 90 days → from 2001-10-02
    add_sale(date(2001, 10, 15), 1, 100, 1001, 0, 4, 400.0, 200.0)
    add_sale(date(2001, 11, 1), 2, 101, 1002, 0, 5, 500.0, 250.0)
    add_sale(date(2001, 11, 10), 3, 100, 1001, 0, 3, 300.0, 150.0)

    # E6 Dec 2001 new vs returning by channel
    add_sale(date(2001, 12, 2), 1, 100, 1003, 0, 1, 50.0, 25.0, "web")  # 1003 first ever
    add_sale(date(2001, 12, 3), 1, 101, 1001, 0, 1, 80.0, 40.0, "store")  # returning
    add_sale(date(2001, 12, 4), 2, 102, 1004, 0, 1, 40.0, 20.0, "web")  # first
    add_sale(date(2000, 5, 1), 1, 100, 1004, 0, 1, 30.0, 15.0, "store")  # 1004 prior → returning if also Dec? 1004 has Dec sale as "first in month" but lifetime returning

    # E7 markdown promo 17 fiscal Q4 2001 (Oct–Dec) — still draft in dim; attach sales via promo 17 for brand rollup scenario using mechanic join
    # Sales can reference promo_id 17 even while status=draft (pre-approval traffic)
    add_sale(date(2001, 10, 20), 1, 100, 1001, 17, 4, 12000.0, 6000.0)
    add_sale(date(2001, 11, 2), 1, 101, 1002, 17, 3, 8000.0, 4000.0)
    add_sale(date(2001, 11, 3), 2, 104, 1001, 17, 2, 5000.0, 2500.0)
    add_sale(date(2001, 10, 21), 1, 103, 1002, 17, 5, 900.0, 450.0)  # Apparel under 10k brand filter

    fact_store_sales = pa.Table.from_pylist(sales_rows)

    returns_rows = [
        {
            "return_date": date(2001, 11, 5),
            "store_id": 1,
            "item_id": 100,
            "ticket_ref": 1,
            "return_amt": 120.0,
            "return_qty": 1,
        },
        {
            "return_date": date(2001, 11, 12),
            "store_id": 2,
            "item_id": 101,
            "ticket_ref": 2,
            "return_amt": 50.0,
            "return_qty": 1,
        },
        {
            "return_date": date(2001, 11, 15),
            "store_id": 1,
            "item_id": 100,
            "ticket_ref": 3,
            "return_amt": 80.0,
            "return_qty": 1,
        },
    ]
    fact_store_returns = pa.Table.from_pylist(returns_rows)

    inv_rows = []
    for wh, item, qty in (
        (10, 100, 100.0),
        (10, 101, 80.0),
        (10, 104, 40.0),
        (20, 100, 60.0),
        (20, 101, 50.0),
    ):
        inv_rows.append(
            {
                "inv_date": date(2001, 12, 1),
                "warehouse_id": wh,
                "item_id": item,
                "on_hand_qty": qty,
            }
        )
        # decoy other day — must not be summed into E5
        inv_rows.append(
            {
                "inv_date": date(2001, 11, 1),
                "warehouse_id": wh,
                "item_id": item,
                "on_hand_qty": qty * 10,
            }
        )
    fact_inventory = pa.Table.from_pylist(inv_rows)

    return {
        "dim_date": dim_date,
        "dim_store": dim_store,
        "dim_warehouse": dim_warehouse,
        "dim_item": dim_item,
        "dim_customer": dim_customer,
        "dim_promotion": dim_promotion,
        "fact_store_sales": fact_store_sales,
        "fact_store_returns": fact_store_returns,
        "fact_inventory": fact_inventory,
    }
