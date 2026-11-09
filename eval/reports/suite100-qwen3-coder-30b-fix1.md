# S100 suite — `qwen3-coder:30b`

70/100 pass · mean 113.8 s/case (p90 208.4) · 0 turns failed (LLM error / max rounds) · 50 tool errors

| Group | Pass | Mean s |
|---|---|---|
| aggregate | 10/10 | 77.8 |
| group-by | 11/11 | 113.1 |
| time-series | 6/8 | 133.3 |
| top-n | 7/9 | 114.2 |
| comparison | 2/10 | 192.8 |
| returns | 4/10 | 142.2 |
| inventory | 6/7 | 90.9 |
| customers | 4/7 | 154.2 |
| promotions | 5/8 | 103.5 |
| stores | 3/5 | 115.6 |
| refuse | 5/5 | 18.5 |
| write | 5/5 | 49.8 |
| clarify | 2/5 | 90.4 |

## Misses

- **c01** Monthly sales for calendar year 2001. — too many rows (365 vs 12) 0/12 values; tools ['propose_sql', 'execute_read']
- **c06** Monthly units sold for the Electronics category in calendar 2002. — too many rows (365 vs 12) 0/12 values; tools ['propose_sql', 'execute_read']
- **d07** Top 3 East region stores by units sold in December 2001. — wrong values 0/3 values; tools ['propose_sql', 'describe_table', 'describe_table', 'describe_table', 'execute_read']
- **d08** Which brand had the lowest gross margin percent within Electronics in fiscal year 2001? — too many rows (7 vs 1) 1/1 values; tools ['propose_sql', 'execute_read']
- **e01** Total sales in fiscal 2001 vs fiscal 2000, with the % change. — wrong values 2/3 values; tools ['propose_sql', 'execute_read', 'propose_sql', 'execute_read']
- **e05** % change in units sold by brand, fiscal 2002 vs fiscal 2001. — wrong values 0/7 values; tools ['propose_sql', 'execute_read']
- **e06** Gross margin percent by category for fiscal 2001 and fiscal 2000 side by side. — wrong values 0/12 values; tools ['propose_sql', 'propose_sql', 'execute_read']
- **e07** Sales by channel in December 2001 vs December 2000, with the % change. — wrong values 0/6 values; tools ['propose_sql', 'execute_read']
- **e08** East vs West region sales in fiscal Q2 2002 and the difference (East minus West). — wrong values 2/3 values; tools ['propose_sql', 'propose_sql', 'execute_read']
- **e09** % change in Electronics sales by fiscal quarter, fiscal 2001 vs fiscal 2000. — wrong values 0/4 values; tools ['propose_sql', 'execute_read']
- **e10** Each category's share of total sales in fiscal year 2001. — wrong values 0/6 values; tools ['propose_sql', 'propose_sql', 'execute_read']
- **f01** Return rate by store region for fiscal year 2001. — too many rows (50 vs 2) 2/2 values; tools ['propose_sql', 'propose_sql', 'execute_read']
- **f02** Overall return rate for fiscal year 2000. — wrong values 0/1 values; tools ['propose_sql', 'execute_read', 'ask_user']
- **f05** Return rate for each East region store over the last 30 days as of 2001-12-31. — asked to clarify; tools ['propose_sql', 'execute_read', 'propose_sql', 'execute_read', 'ask_user']
- **f06** Monthly total return amount for calendar 2001. — too many rows (365 vs 12) 0/12 values; tools ['propose_sql', 'propose_sql', 'execute_read']
- **f09** Net sales (sales minus returns) by store region for fiscal year 2001. — wrong values 0/2 values; tools ['propose_sql', 'propose_sql', 'execute_read']
- **f10** Return rate by category for fiscal year 2001. — wrong values 0/6 values; tools ['propose_sql', 'propose_sql', 'execute_read']
- **g05** Average on-hand quantity in East region warehouses on the first day of each month in 2001. — wrong values 5/12 values; tools ['propose_sql', 'execute_read']
- **h03** What share of fiscal 2001 sales came from anonymous customers? — wrong values 0/1 values; tools ['propose_sql', 'propose_sql', 'execute_read']
- **h06** How many customers bought through both the web and store channels in fiscal 2001, excluding anonymous sales? — wrong values 0/1 values; tools ['propose_sql', 'propose_sql', 'execute_read']
- **h07** Count of new vs returning customers in November 2001 (new = first purchase ever in that month). — wrong values 0/1 values; tools ['propose_sql', 'execute_read']
- **i01** Total sales on markdown promotions in fiscal year 2001. — wrong values 0/1 values; tools ['propose_sql', 'propose_sql', 'execute_read']
- **i02** What share of fiscal 2001 sales had no promotion? — wrong values 0/1 values; tools ['propose_sql', 'propose_sql', 'execute_read']
- **i04** Promo lift of the Winter Holiday 2001 promotion for the Books category: promo sales vs no-promotion sales. — asked to clarify; tools ['propose_sql', 'ask_user']
- **j02** Fiscal 2001 sales for each store that opened during 2001. — wrong values 0/5 values; tools ['propose_sql', 'execute_read']
- **j04** Same-store sales for the East region: fiscal 2001 vs fiscal 2000 totals and % change. — wrong values 2/3 values; tools ['propose_sql', 'execute_read', 'propose_sql', 'execute_read']
- **l01** How did sales do last quarter? — answered without asking; tools ['propose_sql', 'execute_read', 'propose_sql', 'execute_read']
- **l02** Top stores by return rate. — answered without asking; tools ['propose_sql', 'propose_sql', 'describe_table', 'describe_table', 'propose_sql', 'execute_read']
- **l05** Show me new customers by channel. — answered without asking; tools ['propose_sql', 'execute_read']
- **e04** Web channel share of total sales for each fiscal year. — wrong values 0/5 values; tools ['propose_sql', 'propose_sql', 'execute_read']
