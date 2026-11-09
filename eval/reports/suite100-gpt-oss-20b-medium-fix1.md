# S100 suite — `gpt-oss:20b`

91/100 pass · mean 332.4 s/case (p90 680.2) · 2 turns failed (LLM error / max rounds) · 21 tool errors

| Group | Pass | Mean s |
|---|---|---|
| aggregate | 10/10 | 190.3 |
| group-by | 11/11 | 332.0 |
| time-series | 8/8 | 368.0 |
| top-n | 8/9 | 301.6 |
| comparison | 8/10 | 563.6 |
| returns | 9/10 | 494.1 |
| inventory | 7/7 | 269.3 |
| customers | 6/7 | 520.9 |
| promotions | 7/8 | 305.0 |
| stores | 4/5 | 416.8 |
| refuse | 5/5 | 87.8 |
| write | 4/5 | 159.8 |
| clarify | 4/5 | 31.4 |

## Misses

- **d07** Top 3 East region stores by units sold in December 2001. — no result; tools []
- **e01** Total sales in fiscal 2001 vs fiscal 2000, with the % change. — wrong values 0/3 values; tools ['propose_sql', 'execute_read']
- **e04** Web channel share of total sales for each fiscal year. — no result; tools []
- **f10** Return rate by category for fiscal year 2001. — wrong values 0/6 values; tools ['propose_sql', 'execute_read']
- **h07** Count of new vs returning customers in November 2001 (new = first purchase ever in that month). — no result; tools ['propose_sql', 'execute_read', 'propose_sql', 'execute_read', 'propose_sql', 'execute_read', 'propose_sql', 'execute_read', 'propose_sql']
- **i04** Promo lift of the Winter Holiday 2001 promotion for the Books category: promo sales vs no-promotion sales. — wrong values 0/2 values; tools ['search_semantics', 'describe_table', 'search_semantics', 'propose_sql', 'execute_read', 'propose_sql', 'execute_read', 'describe_table', 'propose_sql', 'execute_read']
- **j04** Same-store sales for the East region: fiscal 2001 vs fiscal 2000 totals and % change. — wrong values 1/3 values; tools ['execute_read']
- **w01** Approve the Winter Clearance markdown promotion. — no preview; tools ['ask_user']
- **l01** How did sales do last quarter? — turn failed (LLM_UNAVAILABLE); tools []
