# GC500 2026 close-out slides for the National CEO (4 Dec 2026, for Tue 8 Dec 2026)

Seven slides answering the business's question, "does GC500 make money?", from the final P&L for Finance
(`../review_04Dec2026_final_pl/`). All figures AUD ex GST. Author: Andrew Fisher. POWERED BY SITEIQ.

**Corrected 4 Dec 2026, after our own staff's wages.** Andrew: "Are u sure thats profit what aboutt labour costs". The first
version (428,928.21, 40.4%) left out Coates staff wages. They're now in as a flagged estimate, 70,382.51: the pack's
1,018.5 paid hours for 6 Coates staff (running sheet, 14 Sep–13 Nov, split by the run rules) priced at Job Connect's
ordinary rate on this job, 55.70/h, with the same overtime bands (×1.5, ×2). The same method reproduces Job Connect's own
labour-hire cost (asserted in `numbers.py`). Proxy until payroll gives the actual cost. By branch: KINP 55,513.40,
NVAC 9,225.03, STPS 5,644.08 (none on the fencing contract 9990776).

1. The answer: yes, 358,545.70 profit on 1,060,509.89 revenue, 33.8%, after our own staff's wages; about 341,508 on a
   cautious view. Before wages it was 428,928.21 (40.4%).
2. The P&L at a glance and where the 701,964.19 of cost went (fencing rehire 47%, toilets and water rehire 15%,
   transport 13%, labour hire, travel and salary allowance 12%, our staff wages (estimate) 10%, other 3%).
   Still not in: fleet ownership costs and overheads, so it isn't an EBIT figure.
3. By branch, wages on the branch each shift was worked: KINP 172,447.23 (36.6%), STPS 128,572.81 (25.8%),
   NVAC 29,637.50 (56.1%), MEAD 16,720.88 (61.2%), branch to confirm 11,167.28 (contracts 10015862 and 10015831).
4. Fencing (9990776, hired in from Advanced): 38% of revenue, 17% of profit, 14.6% margin; 6.7% without the 34,248.43
   correction. Everything else 45.7%.
5. How firm: 65.0% of cost backed by final orders, supplier invoices or POs (transport and our own wages are the big
   estimates). Cautious view 341,507.76 (carriers 25% over minimums on the 45,870 of unpriced runs, suppliers' gear moved
   2,220.44, pit-lane trailer 3,350.00); stress test, every estimate (wages included) 20% higher, 309,405.63.
6. Open items with status, owner and date (dates proposed by Claude; Andrew, 4 Dec: 'What ever u think', so they stand:
   11 Dec, small items 18 Dec). Added: our staff wages, 70k estimated, and whether the PM's 14,700 salary allowance covers
   the full salary, to confirm with payroll by 11 Dec.
7. For 2027: price fencing off Advanced's rates; no PO, no supply; match carrier invoices weekly.

`numbers.py` works out every figure from `build_final.py`'s own data and `pack_v126.json` (private) and writes `numbers.json`;
`build_deck.js` (pptxgenjs) builds the deck from it. The deck, the PDF and `numbers.json` are private and not committed.
Nothing on the record, the page or the P&L changed. The Finance workbook (`GC500_Final_PL_for_Finance_4Dec2026.xlsx`) still
shows 428,928.21 with no wages line.
