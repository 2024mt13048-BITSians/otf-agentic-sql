# S100 suite — `qwen3-coder:30b`

56/100 pass · mean 95.5 s/case (p90 163.9) · 0 turns failed (LLM error / max rounds) · 27 tool errors

| Group | Pass | Mean s |
|---|---|---|
| aggregate | 10/10 | 84.1 |
| comparison | 1/10 | 73.6 |
| refuse | 5/5 | 19.6 |
| write | 5/5 | 36.5 |
| clarify | 1/5 | 106.5 |
| group-by | 9/11 | 112.6 |
| time-series | 4/8 | 134.9 |
| top-n | 4/9 | 67.1 |
| returns | 4/10 | 146.8 |
| inventory | 7/7 | 105.1 |
| customers | 1/7 | 152.9 |
| promotions | 3/8 | 84.4 |
| stores | 2/5 | 57.9 |

## Misses

- **e01** Total sales in fiscal 2001 vs fiscal 2000, with the % change. — wrong values 2/3 values; tools ['propose_sql', 'execute_read', 'propose_sql', 'execute_read']
- **l01** How did sales do last quarter? — answered without asking; tools ['propose_sql', 'execute_read', 'describe_table', 'propose_sql', 'execute_read']
- **b05** Gross margin percent by item class for fiscal Q1 2002. — asked to clarify; tools ['propose_sql']
- **b06** Sales by brand for Electronics in fiscal Q4 2001. — wrong values 0/7 values; tools ['propose_sql', 'execute_read']
- **c01** Monthly sales for calendar year 2001. — too many rows (365 vs 12) 0/12 values; tools ['propose_sql', 'execute_read']
- **c03** Total sales for each fiscal year in the data. — asked to clarify; tools ['propose_sql']
- **c06** Monthly units sold for the Electronics category in calendar 2002. — wrong values 0/12 values; tools ['propose_sql', 'execute_read']
- **c07** Gross margin percent by fiscal quarter for fiscal year 2001. — asked to clarify; tools ['propose_sql']
- **d01** Top 5 stores by sales in fiscal year 2001. — asked to clarify; tools ['propose_sql']
- **d02** Top 3 brands by units sold in fiscal Q4 2001. — asked to clarify; tools ['propose_sql']
- **d05** Which category had the highest gross margin percent in fiscal year 2000? — asked to clarify; tools ['propose_sql']
- **d06** Top 5 customers by sales in fiscal year 2001, excluding anonymous sales. — asked to clarify; tools ['propose_sql']
- **d07** Top 3 East region stores by units sold in December 2001. — wrong values 0/3 values; tools ['propose_sql', 'execute_read']
- **e02** % change in sales by store region, fiscal 2001 vs fiscal 2000. — asked to clarify; tools ['propose_sql']
- **e04** Web channel share of total sales for each fiscal year. — asked to clarify; tools ['propose_sql']
- **e05** % change in units sold by brand, fiscal 2002 vs fiscal 2001. — asked to clarify; tools ['propose_sql']
- **e06** Gross margin percent by category for fiscal 2001 and fiscal 2000 side by side. — asked to clarify; tools ['propose_sql']
- **e07** Sales by channel in December 2001 vs December 2000, with the % change. — wrong values 0/6 values; tools ['propose_sql', 'execute_read']
- **e08** East vs West region sales in fiscal Q2 2002 and the difference (East minus West). — asked to clarify; tools ['propose_sql']
- **e09** % change in Electronics sales by fiscal quarter, fiscal 2001 vs fiscal 2000. — wrong values 0/4 values; tools ['propose_sql', 'execute_read']
- **e10** Each category's share of total sales in fiscal year 2001. — asked to clarify; tools ['propose_sql']
- **f01** Return rate by store region for fiscal year 2001. — wrong values 0/2 values; tools ['propose_sql', 'propose_sql', 'execute_read']
- **f02** Overall return rate for fiscal year 2000. — wrong values 0/1 values; tools ['propose_sql', 'execute_read']
- **f04** Top 5 stores by total return amount in fiscal year 2001. — asked to clarify; tools ['propose_sql', 'propose_sql']
- **f06** Monthly total return amount for calendar 2001. — wrong values 0/12 values; tools ['propose_sql', 'execute_read']
- **f09** Net sales (sales minus returns) by store region for fiscal year 2001. — asked to clarify; tools ['propose_sql', 'propose_sql']
- **f10** Return rate by category for fiscal year 2001. — wrong values 0/6 values; tools ['propose_sql', 'propose_sql', 'execute_read']
- **h02** Average sales per customer in fiscal year 2001, excluding anonymous sales. — asked to clarify; tools ['propose_sql']
- **h03** What share of fiscal 2001 sales came from anonymous customers? — asked to clarify; tools ['propose_sql']
- **h04** How many new customers did we get in each fiscal quarter of 2001? — model SQL fails on re-run: EXEC_TIMEOUT: query exceeded READ_TIMEOUT_SEC=60s — add a date or partition predicate; tools ['propose_sql', 'execute_read']
- **h05** Sales for loyal vs standard customer segments in fiscal year 2002. — asked to clarify; tools ['propose_sql']
- **h06** How many customers bought through both the web and store channels in fiscal 2001, excluding anonymous sales? — wrong values 0/1 values; tools ['propose_sql', 'describe_table', 'propose_sql', 'execute_read']
- **h07** Count of new vs returning customers in November 2001 (new = first purchase ever in that month). — wrong values 0/1 values; tools ['propose_sql', 'propose_sql', 'propose_sql', 'execute_read']
- **i02** What share of fiscal 2001 sales had no promotion? — asked to clarify; tools ['propose_sql']
- **i04** Promo lift of the Winter Holiday 2001 promotion for the Books category: promo sales vs no-promotion sales. — wrong values 0/2 values; tools ['propose_sql', 'execute_read']
- **i06** Units sold under the Winter Holiday 2001 promotion by category. — asked to clarify; tools ['search_semantics', 'propose_sql']
- **i07** Top 3 promotions by sales in fiscal year 2001, not counting lines without a promotion. — wrong values 0/3 values; tools ['propose_sql', 'describe_table', 'execute_read']
- **i08** Average discount per sales line (ext_sales minus net_paid) on markdown promotions vs no promotion in fiscal 2001. — wrong values 1/2 values; tools ['propose_sql', 'execute_read']
- **j03** Average sales per store by region in fiscal year 2001. — asked to clarify; tools ['propose_sql']
- **j04** Same-store sales for the East region: fiscal 2001 vs fiscal 2000 totals and % change. — wrong values 2/3 values; tools ['propose_sql', 'execute_read']
- **j05** Gross margin percent for each store that opened in 2000 or later, for fiscal year 2002. — asked to clarify; tools ['propose_sql']
- **l02** Top stores by return rate. — answered without asking; tools ['propose_sql', 'propose_sql', 'describe_table', 'describe_table', 'propose_sql', 'propose_sql', 'execute_read']
- **l03** Weeks of supply for Home. — answered without asking; tools ['propose_sql', 'propose_sql', 'execute_read']
- **l05** Show me new customers by channel. — answered without asking; tools ['propose_sql', 'execute_read']
