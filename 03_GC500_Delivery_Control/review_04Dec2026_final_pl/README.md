# GC500 2026 final P&L for Finance: pack v1.26 bridged to the final orders and invoices (4 Dec 2026, read only)

Author: Andrew Fisher. Andrew, 4 Dec 2026: "we need everything to make work. we have Finance doing a audit on this next week ... they
want to know if what we do makes money". Built by Claude from pack v1.26 as the live page carries it (v13.09, `f3eea79f…`, record 12749;
604 checks passed on 3 Nov) and the POs, supplier invoices and V8s invoices Andrew supplied on 4 Dec (STATUS.md, 4 Dec entries).
Nothing on the record or the page changed. All figures AUD ex GST.

| | Pack v1.26 (3 Nov) | Change | Final (4 Dec) |
|---|---:|---:|---:|
| Revenue | 1,008,148.14 | +52,361.75 | 1,060,509.89 |
| Direct costs | 599,095.21 | +32,486.47 | 631,581.68 |
| Profit | 409,052.93 | +19,875.28 | 428,928.21 |
| Margin | 40.6% | | 40.4% |

- Revenue: 9990776 variation 25181858 +34,248.43; 9968955 final 25181010 +14,073.33 less L143 6,246.00 already in v1.26; 9968862 final
  25181747 +718.54; 9987005 25156777 +500.00; contracts 10015862 +5,345.55 and 10015831 +5,821.73 (invoices not seen); credits 25165030
  −1,187.75, 25165209 −244.08, 25181731 −668.00.
- Costs: Advanced +20,385.00 to its 11 final orders (328,422.00); Event Portables +6,109.00 to its four final orders (107,856.00);
  Premiair +1,563.47 to its invoice 6870961 (4,085.97, under query); BSF +2,195.00 (4675281); Queensland Forklifts +2,234.00 (4676389,
  4666580). Everything else as v1.26.
- Of the final costs, 456,263.85 rests on final orders, supplier invoices or POs; 175,317.83 is estimate, tracker or allocation
  (transport 94,568.72, of which 57,078.63 estimate or forecast, is the largest).
- Open items for the audit are in the workbook's "Open items" sheet (12), among them the page's 29,188.16 not on any invoice (v1.26).

`build_final.py` reads `pack_v126.json` beside it: the `DATA` object of `PLF1272` in the live page (`/v/<view key>`), extracted with a JSON
decoder. The workbook (`GC500_Final_PL_for_Finance_4Dec2026.xlsx`) and the extracted pack are private, not in the repo.
