# GC500 orders marked received on the record: DONE (6 Dec 2026)

Author: Andrew Fisher. Andrew, his Claude chat, 6 Dec 2026: "advanced all recieved" (with his upload `Advanced_Fencing.xlsx`,
Coates PO lines; private), then "treat everything we have done as complete and paid" and "everything needs to match".

`po_receipt.cjs` is the 19 Nov `po_fill.cjs` with one op added, `po_receipt`. It sets only `receipted` and `receipted_amount`
through the page's own `setPo`, checks the held order's supplier, branch and amount first, and refuses if `setPo` changes anything
else. Dry run by default, backup, page sha, the P&L gate (`expect`), and a read-back.

Both runs on live v13.09 (`f3eea79f…`), page unchanged:

1. `receipt_spec.json`: Advanced 4647522 (event week), 4647523, 4647525, 4647527 (demob weeks 1–3) and 4658850 (partial
   collection). Record 13465 to 13477. The page's fencing cost now equals Advanced's invoices (the 11 orders); charged to the V8s
   and branch revenue unchanged. Dry run `dryrun_20261206T065332Z.json`, report `report_20261206T065353Z.json`.
2. `receipt_spec_rest.json`: the other 17 orders with an amount, received in full. Record 13477 to 13511. No money moved
   (P&L gate expected no change and got none). Dry run `dryrun_20261206T065557Z.json`, report `report_20261206T065617Z.json`.

Six Job Connect orders carry no amount on the record (4665091, 4667755, 4668970, 4670882, 4671825, 4674741) and stay as they are.
Backups (`backup_state_*.json`) stay local and are not committed. Figures are in Andrew's chat and the Finance P&L, not here
(this repo is public).
