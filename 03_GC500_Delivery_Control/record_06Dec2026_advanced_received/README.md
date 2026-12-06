# Advanced orders marked received on the record: DRAFT, awaiting Andrew's yes (6 Dec 2026)

Author: Andrew Fisher. Andrew, 6 Dec 2026 (his Claude chat): "advanced all recieved", after his upload `Advanced_Fencing.xlsx`
(Coates PO lines; private). All 11 Advanced orders show received 1 of 1 and invoiced 1 of 1. The record already has the six
construction-week orders receipted in full. These five aren't: 4647522 (event week), 4647523, 4647525, 4647527 (demob weeks 1–3)
and 4658850 (partial collection).

`po_receipt.cjs` is the 19 Nov `po_fill.cjs` with one op added, `po_receipt`. It sets only `receipted` and `receipted_amount`
through the page's own `setPo`, checks the held order's supplier, branch and amount first, and refuses if `setPo` changes anything
else. Everything else is unchanged: dry run by default, backup, page sha, the P&L gate, and a read-back.

**Dry run, 6 Dec, record 13465, live v13.09 `f3eea79f…`: the P&L gate stopped it, and nothing was sent.** On the page's own rule (a
receipted order stands at its amount), receipting moves the page's known fencing cost from its docket figures to the invoiced
amounts. Event week goes up, demob weeks 1–3 come down, net a fall. 4658850 doesn't move. Charged-to-the-V8s and every branch total
don't move either. The Finance P&L and the CEO slides already use the invoiced amounts. The figures are in Andrew's chat, not here
(this repo is public).

Next: on Andrew's yes, rerun with `expect.costDelta` set to the dry run's figure, then apply. Without it, the record stays as is.
Reading Andrew's Event Portables PO export the same way (read only) showed that receipting those four orders wouldn't move the
page's P&L. They aren't in this spec.
