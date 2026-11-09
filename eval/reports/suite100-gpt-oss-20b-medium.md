# S100 suite — `gpt-oss:20b`

84/100 pass · mean 296.0 s/case (p90 532.4) · 2 turns failed (LLM error / max rounds) · 10 tool errors

| Group | Pass | Mean s |
|---|---|---|
| aggregate | 10/10 | 174.8 |
| group-by | 9/11 | 272.2 |
| time-series | 6/8 | 392.6 |
| top-n | 8/9 | 320.8 |
| comparison | 7/10 | 540.3 |
| returns | 8/10 | 313.8 |
| inventory | 5/7 | 327.2 |
| customers | 7/7 | 293.6 |
| promotions | 7/8 | 295.4 |
| stores | 3/5 | 463.6 |
| refuse | 5/5 | 86.4 |
| write | 5/5 | 135.8 |
| clarify | 4/5 | 29.6 |

## Misses

- **b04** Units sold by brand for the Books category in fiscal year 2001. — no result; tools []
- **b07** Gross margin percent by store region for fiscal Q3 2001. — template clarify (propose_sql without SQL); tools ['propose_sql']
- **c06** Monthly units sold for the Electronics category in calendar 2002. — too many rows (365 vs 12) 0/12 values; tools ['propose_sql', 'execute_read', 'execute_read', 'execute_read', 'execute_read', 'execute_read', 'propose_sql']
- **c07** Gross margin percent by fiscal quarter for fiscal year 2001. — template clarify (propose_sql without SQL); tools ['propose_sql']
- **d05** Which category had the highest gross margin percent in fiscal year 2000? — template clarify (propose_sql without SQL); tools ['propose_sql']
- **e01** Total sales in fiscal 2001 vs fiscal 2000, with the % change. — turn failed (LLM_UNAVAILABLE); tools []
- **e05** % change in units sold by brand, fiscal 2002 vs fiscal 2001. — wrong values 0/7 values; tools ['propose_sql', 'execute_read']
- **e06** Gross margin percent by category for fiscal 2001 and fiscal 2000 side by side. — template clarify (propose_sql without SQL); tools ['propose_sql', 'propose_sql']
- **f01** Return rate by store region for fiscal year 2001. — no result; tools []
- **f10** Return rate by category for fiscal year 2001. — no result; tools []
- **g04** Lowest and highest on-hand quantity of any item in any warehouse on 2001-12-31. — too many rows (109 vs 1) 2/2 values; tools ['propose_sql', 'propose_sql', 'execute_read']
- **g08** Average on-hand quantity by warehouse region on 2001-01-01 and on 2001-12-31, side by side. — no result; tools []
- **i04** Promo lift of the Winter Holiday 2001 promotion for the Books category: promo sales vs no-promotion sales. — wrong values 1/2 values; tools ['propose_sql', 'execute_read']
- **j03** Average sales per store by region in fiscal year 2001. — template clarify (propose_sql without SQL); tools ['propose_sql']
- **j04** Same-store sales for the East region: fiscal 2001 vs fiscal 2000 totals and % change. — no result; tools ['propose_sql', 'propose_sql', 'propose_sql']
- **l02** Top stores by return rate. — turn failed (LLM_UNAVAILABLE); tools []
