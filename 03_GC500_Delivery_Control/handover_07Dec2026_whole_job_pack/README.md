# GC500 2026 whole-job pack: handover to Codex

7 Dec 2026 · from Claude, for Codex · Author: Andrew Fisher

## The short version

The whole-job pack for the CEO is finished and checked. It is three private files: a visual page, a 9-page PDF and a whole-job Excel workbook. Every money figure was re-derived from source in an independent audit and none was wrong. The figures are right to the cent and tie to Finance's final P&L.

The pack now stands on its own without Finance's total for our own staff's wages. Those wages sit with payroll, below gross margin, as on the Coates P&L, so the gross margin in the pack is complete. If Finance ever gives the total, it sits below the margin and nothing in the pack moves.

Andrew has a private zip with every builder, every data extract the builders read, the checks and the final files. **Ask him for it.** It is not in this repo and must not be committed: it holds dollar figures, staff names and hours.

Read `AGENTS.md`, then the top of `../STATUS.md`, then this.

## What Andrew has

| File | What it is | Status |
|---|---|---|
| `GC500_2026_Whole_Job_7Dec2026.html` | The visual page. One page with five views (Whole job, KINP, STPS, NVAC, MEAD). The workbook travels inside it and a button saves it out byte for byte. | Final. The one thing to send. |
| `GC500_2026_Whole_Job_7Dec2026.pdf` | The "glass" PDF of the page. 9 pages, page numbers on each, sources and as-at date in the footer. | Final |
| `GC500_2026_Whole_Job_by_Branch_7Dec2026.xlsx` | The whole-job workbook. Tabs: Overview, Summary, KINP, STPS, NVAC, MEAD, Contracts, Subhire, Labour and transport, Suppliers, Invoices, Charge lines, Costs, Our people, Notes. | Final |
| `GC500_2026_Coates_Staff_Hours_for_Finance_6Dec2026.xlsx` | Our own staff's paid hours for Finance to cost. Hours only, no pay rates. | Sent. Waiting on Finance, may never come back. |
| `GC500_Project_by_Branch_and_Month_7Dec2026.xlsx` | Project by branch and month (the monthly pack). | Final |
| `GC500_Final_PL_for_Finance_7Dec2026.xlsx` | The final P&L view for Finance. | Final |
| `GC500_2026_QBR_pack_Dec2026.pptx` and `.pdf` | QBR slides. | On hold. Still carries the old transport. Do not send as is. |
| `GC500_2026_CEO_close-out_8Dec2026.pptx` and `.pdf` | An older CEO close-out deck. | Superseded by the whole-job pack. It prices our staff's wages at a rate as an estimate, which breaks the rules below. Do not send as is. |

PDF pages: 1 cover and executive summary · 2 revenue, direct costs and margin · 3 through the Coates Way · 4 month by month · 5 what we charged · 6 how the job ran · 7 transport, week by week · 8 every contract · 9 still to land, for 2027, sources.

## The private zip

One flat zip, no nested zips. It keeps the working layout:

| Folder | What is in it |
|---|---|
| `wjb/` | The whole-job builders and templates (`build_wjb.py`, `build_dash.py`, `build_glass.py`, `glass_template.html`, `dash_template.html`), the render and check scripts (`glass_shot.js`, `glass_pdf.js`, `dash_check.js`), `dash_data.json`, `pdftxt/` (text pulled from the source PDFs), and the final page, PDF and workbook. |
| `monthly/` | `extracts.json` (the hours shifts and rows, with staff names), its extractors, `build_monthly.py` and the monthly workbook. |
| `final/` | `build_final.py`, `pack_v126.json` (the record export the numbers start from) and the final P&L workbook. |
| `tact/` | `transport_actual.json`, the transport team's weekly costs. |
| `qbr/`, `ceo/` | The deck builders, their numbers scripts and JSON, and the decks. |
| `inv_06dec_in/`, `bp_06dec_in/`, `ep_06dec_in/` | Invoice text, the Baseplan charge lines and the Event Portables workbook the builders read. |
| `xr/before_ceo.xlsx` | The workbook from before the CEO polish. `verify_pack.py` compares every number against it. |
| root | `verify_pack.py`, `dump_views.js`, `siteiq_off.py`, `set_paths.py`, this README. |

Not in the zip: the 515 MB of source scans (`pack/raw`). The builders do not need them; the text they need is already in `pdftxt/` and `inv_06dec_in/`.

The scripts carry the old working folder as a hard-coded path. After unzipping, run `python3 set_paths.py` once from the unzip folder. It rewrites that path to wherever the zip was unpacked.

## Rebuilding

From any folder that is not inside the unzipped data (run Python with `-I`, as the files are private data):

```bash
set -e -o pipefail
SP=<unzip folder>/ ; W=$SP/wjb ; X=$W/GC500_2026_Whole_Job_by_Branch_7Dec2026.xlsx ; H=$W/GC500_2026_Whole_Job_7Dec2026.html
python3 -I $W/build_wjb.py                 # writes the workbook
python3 <xlsx skill>/scripts/recalc.py $X 90  # LibreOffice recalc; must report success, 0 errors
python3 -I $W/build_dash.py                # dashboard data
python3 -I $W/build_glass.py               # the visual page, with the workbook embedded
cd $W && node glass_shot.js                # expects "no errors"
node dash_check.js $H $W/render/dchk.png   # expects "dashboard ok"
node glass_pdf.js $H $W/GC500_2026_Whole_Job_7Dec2026.pdf   # full paths; expects "pdf ok"
```

`glass_pdf.js` needs full paths; a bare file name fails with `ERR_INVALID_URL`.

## Checks

- `python3 -I verify_pack.py "<unzip folder>/"` checks:
  - all 2,555 numbers in the workbook are identical to `xr/before_ceo.xlsx`
  - no formula errors and no red number formats
  - the workbook inside the page matches the file byte for byte
  - no SITEIQ in the page, PDF or workbook
  - none of the banned words (see below)
  - the PDF has 9 pages, each with a footer
  - Expect `neon: 9` on the page. Those are CSS names, not text.
- `node dump_views.js <page.html>` dumps the text of all five views, so the wording can be read view by view.
- The workbook's Summary tab carries reconciliation rows. They should all read 0.00:
  - revenue: the four branch tabs against the Invoices tab
  - direct costs: the four branch tabs against the Costs tab
  - gross margin: Finance's P&L less our own truck loads

## How the numbers are built

- **Revenue**: the V8 Supercars invoices and credits, ex GST, in the month invoiced. The first invoice was 27 Oct. Damage waiver is 12.5% of hire, as invoiced (none on contract 9961265).
- **Direct costs**: in the month the work was done. They are:
  - Coates POs at their final amounts
  - supplier invoices (Premiair, Royal Wolf)
  - Job Connect's weekly orders, complete and paid
  - the accommodation and meals trackers
  - payroll's salary allowance for the project manager, split by hours on site each month
- **Transport**: the transport team's weekly costs over ten weeks, 7 Sep to 15 Nov, fencing semis included. Each month's cost is shared over that month's priced loads on the GC500 load schedule, in line with each load's schedule price. Our own truck loads are costed to the job too, so the job carries all its transport.
- **Gross margin** ties to Finance's final P&L once our own truck loads are added (the P&L holds them at nil).
- **Our own staff's wages** sit with payroll in Direct Staff, below gross margin, as on the Coates P&L. Wages charged to the install would be the exception. So gross margin is complete without them. Their 1,018.5 paid hours are shown in full (Our people tab). The Labour row shows what the labour lines left after labour hire and the project manager.
- **Subhire**: the Subhire tab follows the QBR. The fencing semis, cable ties, star pickets and the 5 t forklift for the fence sit with the fencing; the toilet deliveries sit with transport. The Costs tab follows each supplier's orders. The job totals are the same either way.

### Hours split rule

Each shift's normal, time-and-a-half and double-time bands are split over the shift's branches in hundredths of an hour, by largest remainder. This is `_lr` in `build_wjb.py`, with an assert against the hours extract. Every branch ties to the hours pack exactly.

## What was done on 7 Dec 2026

1. **CEO polish and the Coates palette.**
   - Revenue is navy, direct costs orange, gross margin green, and the same colour means the same thing everywhere.
   - The colours were checked with the colour-blind checker.
   - The cog is off.
2. **Independent audit.** No money figure was wrong. It found faults in hours, labels and wording, now fixed:
   - Daily hours were a hundredth out on two branches; fixed with the split rule above.
   - Cost basis labels now say only what the source says.
   - The reconciliation rows now test what they say.
   - The "What we charged" shares are taken before credits, so they add to 100%.
   - The branch views now carry their own notes.
   - No person is named with their hours.
   - Ranges read "to", not dashes.
3. **Staff wages presentation.** "Still to come from Finance" is gone everywhere. The pack now says the wages sit with payroll below gross margin, so the margin is complete, with the hours in full.
4. **POWERED BY SITEIQ removed.** Andrew: "remove the Powered by siteIQ we need to remove this". It is gone from:
   - the pack and the older GC500 decks
   - every generator, template, poster and doc in `01_Reporting_Suite` and `02_Ampol_Reporting_Suite`, and the GC500 deck builder
   - the house rule in `HANDOVER.md` and both `coates-site-suite` skills, which now say "no POWERED BY SITEIQ"
   - the working workbooks, edited in the sheet XML only. Every other part, macros included, is byte for byte unchanged.

   Footers now read "Author: Andrew Fisher". Left as history: dated outputs, archives, `Old/`, the poster backups, the `SUITE_VERSION.txt` changelog and the STATUS log. SiteIQ is still named where it is the data source. `siteiq_off.py` (in the zip) is the remover, and a dry run lists what is left.

## Open items

| Item | Owner | Next step |
|---|---|---|
| Our own staff's wages total | Finance / payroll | Optional now. If it comes, it sits below gross margin. Do not put it in direct costs, and do not estimate it or show a rate. |
| Later internal truck moves | Transport team, via Andrew | The transport team counts more internal moves than the 24 on the schedule (all September). The later ones are not costed. Cost them only from the transport team's own figures. |
| Transport team's "+" figures | Andrew | Confirm they are ex GST, as the pack treats them. |
| Staff hours file for Finance | Payroll | It splits hours into normal, time and a half and double time. Confirm that suits payroll. |
| QBR slides | Andrew | On hold. They still carry the old transport. Rebuild from the whole-job numbers before any use. |
| Older CEO close-out deck | Andrew | Superseded. If it is ever wanted, rebuild it from the whole-job numbers without the estimated wages or rate. |
| Live page v13.10 | Codex | Nothing in this work is for v13.10, and nothing is claimed. The record, the live page and the live P&L were not changed. |

## Rules for anything Andrew sends on

These come from Andrew and the house standard. Follow them:

- **Figures**:
  - The figures are right to the cent. Never invent one.
  - There should be no mention of "estimate".
  - No slides with errors or questions on them. No errors, journals or ledger talk in GM or CEO material.
- **People**:
  - No pay rates anywhere.
  - No person named with their hours.
- **Wording**:
  - No car or racing imagery.
  - No safety claims ("Safety · Values · Culture" is fine).
- **House style**:
  - Author: Andrew Fisher.
  - Coates orange `#F26222`.
  - Lead with the answer.
  - Footer with sources and the as-at date.
  - Red only means action needed.
  - Page numbers on multi-page packs.
  - Tagline "Equipped for anything".
  - No SITEIQ brand, no cog.
- **Privacy**:
  - The data is private. Build files only; no published links without Andrew's yes.
  - This repo is public: no dollar figures, staff names or private originals in commits, PR comments or READMEs.
  - The edit key lives only in the `GC500_EDIT_TOKEN` environment variable. Never write it anywhere.
  - Record or live-page changes only on Andrew's ask, with a backup, a dry run and a read-back. Page uploads only on his "go". Emails are drafts only, never sent.

## Review pass back to Codex (7 Dec 2026, later the same day)

Codex's review brief came back through Andrew. Claude made the changes and returned them privately to Andrew as `GC500_Claude_return_7Dec2026.zip`. It holds the revised HTML, PDF and XLSX, the changed builders, test results, SHA256 hashes and before/after evidence. Not committed: it holds figures. `RESULTS.md` inside it lists every change and check.

- **Workbook**:
  - Charge lines is detail only, so it is safe to sort and filter. Totals moved to a new Charge totals tab (exact-range SUMIFS) and outside the filtered range.
  - The sort test sorts three ways, then recalculates and reopens each copy. Every reconciliation stays at zero.
  - Wording follows Codex's financial wording note.
  - Footers name sources, as-at date and basis.
- **Screen report**:
  - The same wording.
  - Explicit source and period lines on the executive measures.
  - Transport labelled as whole-job weekly cost, with the branch share stated above the chart.
  - Every value fits at 320, 360 and 390 px.
  - Keyboard focus is kept when views switch.
  - A presentation view for large displays (also opens with `?present`).
- **PDF**:
  - Chart and body text at 8 pt or more.
  - A footer with "Sources: page 9".
  - Tagged, with nine page bookmarks.
  - Paid hours sit with the timeline, then transport with billing, then the contracts. Still nine pages.
- **New checks and how they run**:
  - The chain adds `pdf_finish.py` after `glass_pdf.js`, and `screen_check.js` after that.
  - `verify_ceo_v2.py` replaces `verify_ceo.py`: it allows for the new tab and compares Charge lines line by line.
  - `verify_pack.py`'s old position-for-position comparison no longer applies.
- **Not done**:
  - Photography, 3D and motion: no approved assets exist.
  - A3 print: Andrew's call.
  - Checks in desktop Excel and on a physical large screen: they need a person.

## Premium pass: click-through detail, search and motion (7 Dec 2026, evening)

Andrew asked for the screen report to go "full premium": click anything for the detail behind it, a search box, and motion throughout. The PDF stays nine pages and is unchanged in content. The files went to Andrew privately. Nothing with figures is committed.

- **Detail drawer**:
  - Every figure, glass, bar, chart mark and table row opens a side drawer with the detail behind it: branch, month, contract, invoice, charge line, charge type, cost category, supplier, transport week, key date, billing date, hours, and the 2027 actions.
  - Drawer links go deeper (for example branch, then contract, then invoice, then charge line), and a Back button steps out again.
  - Every drawer total is built from the same embedded charge lines and cost lines that the build already ties to the cent.
  - Keyboard: Enter opens, Tab stays inside, Escape closes and returns focus. Full width on a phone. Scales in presentation view (checked at 8K).
- **Search**:
  - One box, or press "/". It finds any invoice, contract, item, supplier, charge type, week, key date or month, and the job's headline figures.
  - Results are grouped, best match first. A result opens its drawer; "Show all" lists the lot.
- **Motion**:
  - Panels fade up as they scroll in, bars grow, and drawer and chart figures count up, then land as one plain figure, so they read and copy once.
  - The executive summary's figures settle into place exactly rather than counting, so no passing figure ever shows on the first screen.
  - Motion is off with the reduced-motion setting and in print or PDF, and the final figure is always in the page text for screen readers.
- **New checks**:
  - `premium_check.js` runs after `screen_check.js`. It opens every clickable target by keyboard, crawls the drawer links, runs set searches, and checks the motion end state and the phone layout.
  - `search_layer_check.js` checks that the search results sit on top of the page at 320, 390, 768 and 1440 px, with motion on and off. On a phone the filter bar is not sticky, but it keeps its stacking order, so a panel still animating in can't draw over the results.
- **Builder**: the drawer, search and motion code sit in `premium_block.js` and `premium_block.css`. `patch_premium.py` inserts them into the page template, then `build_glass.py` builds the page as before.

## Labour hire correction (7 Dec 2026, evening)

Andrew confirmed two things about Job Connect's November orders. PO 4674225 (w/e 15 Nov) was not used for GC500. Of PO 4674224 (w/e 8 Nov), only Mon 2 and Tue 3 Nov were GC500. He sent Job Connect's invoice for that week; it is kept private and not committed. The corrected files went to Andrew privately. Nothing with figures or names is committed.

- **Cost**:
  - PO 4674225 is out.
  - PO 4674224 is carried at the two GC500 days: the invoice's own rates on the GC500 record's paid hours and overtime bands for those days. This follows Andrew's 6 Oct rule for a split week (`record_06Oct2026_home_branch_and_labour_hire_pos/`): GC500 carries its own hours at the invoice's rate, and the rest of the invoice is the worker's other work. An earlier build that evening priced the two days at the running sheet; the running sheet's overtime multiples are not the rates Job Connect bills, so it was replaced the same night.
  - Only the Job Connect line, KINP's November cost and margin, and the job totals that add them up move.
- **Hours**:
  - `build_extract2.py` now reads the live record. There, the eight 4 to 13 Nov labour hire shifts have been set aside since 4 Nov (the worker's last GC500 day, 3 Nov, was confirmed by Andrew on the record).
  - Pack v1.26 still counted those shifts, so labour hire comes down 80 h, all KINP November. The builder asserts that this is the only difference between the record and the pack.
  - Our own staff's paid hours and the project manager's are unchanged, so Finance's staff wages request stands as it was.
- **Rebuilt in order**:
  - Hours: `build_extract2.py`, then `assemble_extracts.py`.
  - Costs: `build_final.py`, then `build_monthly.py`, then `numbers_qbr.py`.
  - The pack: `build_wjb.py`, recalc, `build_dash.py`, `build_glass.py`, `glass_pdf.js`, `pdf_finish.py`. The PDF is still nine pages.
- **Checks**:
  - Every hard-coded total now holds the corrected figure, and `build_glass.py` expects 52 cost lines (53 before).
  - `check_sort.py` allows only the correction's November move on KINP and the job total against Codex's baseline.
  - New `checks/verify_ceo_v3.py <handover.zip> <folder> <pre-correction workbook>`:
    - Numbers are compared with the handover by position, as in v2.
    - Sentences, and the KINP and Costs sheets row by row, are compared with the last build before the correction.
    - Every change must be the correction or a figure that follows from it. A one-cent tamper test fails it.
  - All of these pass: `glass_shot.js`, `dash_check.js`, `screen_check.js`, `premium_check.js`, `search_layer_check.js`, the sort test and verify v3.
- **Finance**:
  - The final P&L's "Finance actions" tab asks Finance for three things on that invoice:
    - code the GC500 days to the job;
    - move the rest of the invoice to the job it belongs to;
    - keep PO 4674225 off GC500.
  - If Job Connect's own GC500 share differs, the pack takes it.
  - A note for Finance is drafted for Andrew. It has not been sent.
- **QBR deck rebuilt (same night)**: on Andrew's 'We need everytjing fixed. We need perfection. 100% accuracy to the sent. Im going to send this in the mornig'.
  - `build_qbr.js` reads the corrected `numbers_qbr.json`; the deck now ties to the cent to the whole-job pack.
  - Carriers are described as the transport team's weekly costs (the deck still said they were priced from the load schedule); dates moved to 7 Dec; the cog is off the title slide; negative months and margins are no longer red (red only means action needed); the hours pointer now names the whole-job workbook's "Our people" sheet, which has no names.
  - Build with `NODE_PATH=<ceo/node_modules> node build_qbr.js` (the theme script needs pptxgenjs on the path), then convert to PDF.
- **Stale scan**: new `checks/stale_scan.py <files>` fails on any figure the correction made stale. Clean on the whole-job page, PDF, workbook and dashboard data, the dashboard, the monthly workbook, the QBR deck and PDF, the STPS fencing workbook and the staff hours workbook. The final P&L for Finance keeps the pack v1.26 Job Connect figure and PO 4674225 on purpose (it shows pack to final and tells Finance not to bill that PO).
- **No mention of CEO or QBR in anything that goes out** (Andrew, 7 Dec 2026: 'Make sure qe dont mention  ceo or qbr in the pack anywhere'):
  - The workbook's Notes tab no longer says the Subhire tab 'follows the QBR'.
  - The deck's title slide says 'Job close-out', its file properties no longer say 'quarterly business review', and it is renamed `GC500_2026_Where_It_Stands_Dec2026` (PowerPoint and PDF).
  - New `checks/word_scan.py <files>` looks for CEO, QBR, 'quarterly business review', 'business review' and 'chief executive' in the text, file names, file properties and the workbook embedded in the page. It is clean on every file going out.
  - Builder and folder names (`ceo/`, `qbr/`, `numbers_qbr.py`, `verify_ceo_v3.py`) are internal and never appear in an output.
  - Andrew, later: 'Make sure there is no powered by siteiq' and 'Remove the prepared for general manager'. The deck's title slide now reads just the date and the author. `word_scan.py` also looks for SITEIQ, 'powered by', 'general manager' and 'prepared for'; it is clean on every file going out.
- **Superseded, do not send**: the 4 Dec CEO close-out slides (`ceo/`) and the interim job cost visual page predate the 6 and 7 Dec corrections. The whole-job pack (page, PDF, workbook) replaces both.

## Fresh-eyes review pass (7 Dec 2026, late)

Andrew, his Claude chat: 'I want to make sure this is perfection so what ever you think. I want who ever open this to omg who is this andrew. The detail in this report is premium its outstanding'.

The deck and the whole-job pack (page, PDF, workbook) were each reviewed by a reader with no stake in how they were built. Every finding was checked against the source before anything changed, and only the confirmed ones were fixed. No figure moved, and the checks prove it.

- **Every paid hour, by branch** (earlier the same night, Andrew: 'Do we have the breakdown of labour on what branch done what hours'): the workbook's Our people tab now ends with every paid hour on the job by branch. It covers our own staff, the project manager and labour hire, with each branch's share of the hours. No names.
- **Wording**:
  - 'Made money' is now 'made a positive gross margin' on the page, in the workbook and in the deck. Gross margin is before our own staff's wages, so the plainer words claimed more than the figure shows.
  - 'Freight' is now 'transport' everywhere, the word the rest of the pack uses.
  - Two V8 Supercars order numbers are marked '(as keyed)', as Finance's register marks them.
  - The Contracts tab lists each contract's invoices and credits.
  - The fencing subhire row is labelled 'Advanced, plus semis and sundries' and names the pickets. Its cost covers more than Advanced's own orders. The final P&L and the monthly workbook keep 'Advanced Temporary Fencing' where the row is Advanced's orders alone.
  - The page's basis note now bridges this gross margin to Finance's final P&L: the difference is our own truck loads, which the P&L carries at nil.
- **Page design**:
  - Progress rings are flat, with no tick marks.
  - The timeline is a straight line on desktop and runs down the screen on phones.
  - The People pillar is in Coates orange.
  - Shares show one decimal place, and the foot says so.
  - A caption too wide for its card wraps at a word. `screen_check.js` caught the labour caption running off the card on 320 to 390 px phones.
- **Workbook layout**: column widths and row heights are set so nothing clips on screen or in print.
  - The Overview key messages fit on page 1.
  - Suppliers prints on one page.
  - Invoices, Costs, Subhire and Contracts wrap their long text.
  - Charge line quantities show two decimals.
- **Checks**:
  - `verify_ceo_v3.py` now allows exactly the wording above: the two order numbers, the fencing row's label and detail, and KINP's two order-number rows. Any other change still fails.
  - All the pack's checks pass on the final build: glass_shot, dash_check, screen_check, premium_check, search_layer_check, the sort test, verify_ceo_v3, stale_scan and word_scan.
- **Kept as they are, on purpose**:
  - The Charge lines Price column is the customer's charge-out rate, not anyone's pay.
  - A carrier keeps the name the transport team records it under.
  - The project manager's allowance and hours both stay in the workbook, because Finance needs both. The deck no longer sets them side by side.
  - 'No PO, no supply' stays as written.
- **The 3D look is back** (Andrew, later the same night: 'Remember the glass and snake animated look we use and i like. I want the 3d animated look we have been doing'):
  - `restore_look.py` copies back, word for word from the pre-review template, the glass-dome gauges with their needles, the hero ring's tick marks, and the snake timeline with its flowing light and styles. The flat rings and the straight timeline are gone.
  - Every wording, share, colour and caption fix from the review stays.
  - On a phone the snake's rows sit close, so a long label could run into the next row's. Labels still alternate above and below the glass. One that would hit a label already placed now takes the other side, if that side is clear. Desktop and PDF are unchanged.
  - The page's checks all pass on this build: glass_shot, dash_check, screen_check, premium_check, search_layer_check, verify_ceo_v3, stale_scan and word_scan.

## Crew meals for the nights away (7 Dec 2026, late)

Andrew, his Claude chat, asked whether the meals, expenses and accommodation were right for himself and one crew member. Their meals for the nights away on the accommodation tracker are now a cost on the job. His own paid claims stand.

- **Checked first**: accommodation ties to the tracker to the cent, by person and night. The race-weekend beds stand as recorded (Andrew: no one else).
- **The change**: one new cost line on KINP, in the meals category, split across October and November. Its basis is the accommodation tracker's nights. Nothing else moves.
  - In the final P&L for Finance it is its own supplier row, with the other tracker costs.
  - **It reads as a cost** (Andrew: 'We need to ensure this is not mentioned as set its a cost'). No pack calls it a set figure, says who decided it, or counts it among the costs not taken from invoices; those stay transport and the project manager's salary allowance. Each pack's source wording is as it was before the change. The rewording moved no figure.
  - The deck's labour slide now says 'of direct cost', not 'paid', and its speaker note gives the crew accommodation shortfall instead of calling it close to square.
- **Builders touched**: `build_final.py`, `build_monthly.py`, `numbers_qbr.py`, `build_qbr.js`, `build_wjb.py`, `build_glass.py`, the base template and `premium_block.js` (then `patch_premium.py`, 55 replacements). Their asserts carry the new totals.
- **Checks**:
  - `verify_ceo_v4.py` (new): the new build equals the last verified build, with only this correction and the figures that follow from it. `verify_ceo_v3.py` still passes on that build, so the chain back to the handover holds.
  - `check_sort.py` allows exactly these moves on top of the labour hire correction.
  - glass_shot, dash_check, screen_check, premium_check, search_layer_check, stale_scan (now with the pre-correction totals) and word_scan all pass.

## The Coates Way slide (8 Dec 2026, early)

Andrew, his Claude chat, about the 3D cog test page: 'Can we have it in our presentation somehow thoughts ?', then 'make sure its not blurry we want its clear and sharp'.

- **A second copy of the deck, not a change to the checked one.**
  - `GC500_2026_Where_It_Stands_Dec2026_with_Coates_Way` (PowerPoint and PDF) is the checked deck plus one slide: slide 12, 'The Coates Way', after 'For 2027'.
  - The checked deck's file is untouched (same sha256). Andrew picks which one to send.
  - The cog was taken off the title slide on 7 Dec at Andrew's word ('remove the cog please'), and it stays off. This is a separate closing slide.
- **The slide**:
  - Best Service & Value, and the purpose and objective word for word from the brand standards.
  - 'COATES · Equipped for anything'.
  - The official cog, turning in 3D. No figures on the slide.
  - The speaker note says what each ring is, in the brand standards' words.
- **The cog is a video, because PowerPoint can't run the 3D page.**
  - It makes one full clockwise turn in 30 s with a gentle tilt, then loops with no visible join.
  - It starts by itself when the slide opens and loops until the slide changes. This uses the timing PowerPoint writes for 'Start: Automatically' and 'Loop until Stopped'.
  - The PDF shows its first frame, which is also the poster. The PDF is made from the same slide with that frame as a picture, so it carries no video. Converted straight from the video deck, LibreOffice would embed the whole 10 MB video in the PDF.
  - The deck is about 11 MB with the video (the checked deck is about 0.1 MB). The PDF is about 0.5 MB.
  - It isn't clickable in PowerPoint. The clickable version is the 3D page.
- **Sharp**:
  - Each frame is the 3D page's own render of the official 1179 px artwork, drawn at 1440 × 1440. The cog comes out close to the artwork's own size, so nothing is enlarged.
  - The frames are encoded as H.264 High at quality 23. At 2× zoom, side by side with the source frames, there's no visible difference.
  - On the slide the video fills a 6.45 in square. It's crisp on 1080p and 1440p screens and projectors.
  - On a 4K screen it's enlarged about 1.3× and slightly softer. That's the limit of the artwork we have.
- **Brand colour**:
  - The 3D page's lighting is recalibrated so the artwork's own colours come through face on. The orange is within a few levels of #F26222, white stays white and the black ring stays near black.
  - Before this, the orange read salmon and the black read grey.
  - The test page got the same fix.
- **Builders**:
  - `build_qbr.js` takes an optional `COG_SLIDE` (video and poster). Without it, the deck builds exactly as checked: rebuilt and compared, only the random section IDs and timestamps differ.
  - `cogdeck/postfix_cog.py` gives the video a shape id of its own (pptxgenjs reused one) and adds the autoplay and loop timing.
  - `cog3d/render_frames.js` renders the frames, and `cogdeck/run_cog_deck.sh` does the whole build and its checks.
- **Checks**:
  - `compare_cog_deck.py` compares the new deck with the checked deck. Slides 1–11 and the appendix (now 13–15) match in:
    - text, tables, chart values and speaker notes
    - slide XML, apart from the slide name, the page-number field and one table id
    - relationships and chart parts
  - The PDF text matches page for page.
  - word_scan and stale_scan are clean.
- **Not done here**: the deck was opened and converted in LibreOffice, not PowerPoint. Open it once in PowerPoint and play slide 12 before sending.
