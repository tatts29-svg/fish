"""GC500 2026 final P&L for Finance: pack v1.26 (live page, 3 Nov) bridged to the final orders and invoices (4 Dec 2026).
Private. Reads pack_v126.json (extracted from the live page v13.09, sha f3eea79f...). All figures AUD ex GST."""
import json, sys
from pathlib import Path
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
from openpyxl.utils import get_column_letter

HERE = Path(__file__).parent
D = json.load(open(HERE / 'pack_v126.json'))
OUT = HERE / 'GC500_Final_PL_for_Finance_4Dec2026.xlsx'

# ---------- changes since pack v1.26, each with its document ----------
REV = [  # (document, date/kind, contract, branch, amount, status, note)
    ('25181858', 'Invoice (variation)', '9990776', 'STPS', 34248.43, 'Invoiced',
     'Fencing correction 30,443.05 + damage waiver 3,805.38. Fencing invoiced in all now 405,229.90 (370,981.47 + 34,248.43). '
     '1,810.97 above the correction pack: part is the waiver on the whole line; the rest cannot be seen on a one-line invoice.'),
    ('25181010', 'Invoice (final)', '9968955', 'KINP', 14073.33, 'Invoiced',
     'L143 cleaning 6,246.00 + L168 pump-outs 7,827.33.'),
    ('25181010 (L143)', 'Already in v1.26', '9968955', 'KINP', -6246.00, 'Taken out',
     'L143 6,246.00 was in pack v1.26 as November forecast; taken out so it is not counted twice.'),
    ('25181747', 'Invoice (final)', '9968862', 'KINP', 718.54, 'Invoiced',
     'Fridges 93.68 + labour L144 613.14 + waiver 11.72.'),
    ('25156777', 'Invoice', '9987005', 'MEAD', 500.00, 'Invoiced', 'Transport.'),
    ('10015862', 'Contract', '10015862', 'to confirm', 5345.55, 'Contract: invoice not seen', 'Crane.'),
    ('10015831', 'Contract', '10015831', 'to confirm', 5821.73, 'Contract: invoice not seen', 'Diesel and labour.'),
    ('25165030', 'Credit', '9994954', 'KINP', -1187.75, 'Credited',
     'Labour credited (wrong PO). Open: was it billed again elsewhere? If so, +1,187.75 back.'),
    ('25165209', 'Credit', '10001927', 'STPS', -244.08, 'Credited', ''),
    ('25181731', 'Credit (adjusts 25125589)', '9961265', 'STPS', -668.00, 'Credited',
     "Event labour charge (invoice line 26) credited: 'Event Labour to high'."),
]
COST = [  # (supplier, v1.26 figure, final figure, branch, evidence, confidence)
    ('Advanced Temporary Fencing', 308037.00, 328422.00, 'STPS',
     '11 POs, all completed and fully invoiced on Coates’ screens (4 Dec): event week 80,762.00, demob weeks 1–3 17,035.00 + 7,600.00 + 8,800.00 '
     'replace v1.26’s accruals and forecasts (93,812.00).', 'Final orders'),
    ('Event Portables', 101747.00, 107856.00, 'KINP',
     'Final POs 4674402 42,175.00 · 4674406 56,366.00 · 4674399 2,975.00 · 4663406 6,340.00 (after-event pump-outs), all completed and '
     'fully invoiced; replace the 101,747.00 quote estimate. Q6847 trailer 3,350.00 has no order.', 'Final orders'),
    ('Premiair Services', 2522.50, 4085.97, 'KINP',
     'Supplier invoice 6870961: 4,085.97 ex GST in total (rejected, user hold, no PO). Only 2,268.75 matches VMS lines; 1,817.22 under query. '
     'Booked at the full invoice to be safe.', 'Invoice under query'),
    ('United Rentals (Royal Wolf)', 1364.23, 1364.23, 'STPS', 'Supplier invoice 6870112, 1,364.23: confirms the estimate (open, user hold, no PO).', 'Supplier invoice'),
    ('Carriers (transport)', 94568.72, 94568.72, 'by load',
     'Unchanged: 37,490.09 from Schedule 17 (carriers’ minimums); 57,078.63 estimate or forecast. No carrier invoices on the record.', 'Largely estimate'),
    ('Job Connect (labour hire)', 37466.31, 37466.31, 'KINP',
     'Unchanged: 27,525.74 invoiced; 9,940.57 at the running sheet (w/e 1, 8, 15 Nov) until the invoices come.', 'Part estimate'),
    ('Accommodation (tracker)', 22918.48, 22918.48, 'KINP/NVAC', 'Unchanged: tracker, with 894.52 November forecast.', 'Tracker'),
    ('Meals and expenses (tracker)', 5664.32, 5664.32, 'KINP', 'Unchanged: tracker, with 400.00 forecast.', 'Tracker'),
    ('Salary allowance', 14700.00, 14700.00, 'KINP', 'Unchanged: allocated at job end.', 'Allocated'),
    ('BSF Mobile Cranes', 2896.00, 5091.00, 'KINP', 'Adds PO 4675281, GC500 demob crane, 2,195.00 (completed 6 Nov, fully invoiced).', 'Final orders'),
    ('Queensland Forklifts', 3770.00, 6004.00, 'STPS/MEAD/NVAC',
     'Adds PO 4676389 forklift buggy 2,090.00 (NVAC, received) and PO 4666580 144.00 (MEAD, completed, fully invoiced).', 'Final orders'),
    ('CCI Supplies', 2538.64, 2538.64, 'STPS', 'Unchanged: PO 4663216.', 'PO'),
    ('Bunnings', 322.33, 322.33, 'STPS/KINP/NVAC', 'Unchanged: POs 4655573, 4670876, 4669481.', 'PO'),
    ('Event Elec', 579.68, 579.68, 'NVAC', 'Unchanged: PO 4670270.', 'PO'),
]
ADV = [('4647508', 'Construction week 6', 8992.00, '28 Oct'), ('4647509', 'Construction week 5', 33670.50, '28 Sep'),
       ('4647515', 'Construction week 3 (reference says Week 4)', 50154.00, '13 Oct'), ('4647517', 'Construction week 4 (reference says Week 3)', 26695.00, '8 Oct'),
       ('4647519', 'Construction week 2', 28246.50, '28 Oct'), ('4647520', 'Construction week 1', 66272.00, '23 Oct'),
       ('4647522', 'Event week', 80762.00, '9 Nov'), ('4647523', 'Demob week 1', 17035.00, '19 Nov'),
       ('4647525', 'Demob week 2', 7600.00, '19 Nov'), ('4647527', 'Demob week 3', 8800.00, '3 Dec'),
       ('4658850', 'Partial collection', 195.00, 'screen not seen')]
OPEN = [  # (item, amount at risk, direction, owner, action)
    ('Transport: 57,078.63 of the 94,568.72 is estimate or forecast; no carrier invoices on the record', 57078.63, 'cost could move', 'Andrew / Finance',
     'Pull the carriers’ invoices or the internal transport charges for GC500 from the ledger and replace the estimates.'),
    ('Job Connect: 3 weeks at the running sheet (w/e 1, 8, 15 Nov); 6 weekly POs show no amount', 9940.57, 'cost could move', 'Andrew',
     'Get Job Connect’s invoices for those weeks.'),
    ('On the page but on no invoice (KINP 5,268.23, STPS 20,206.68, NVAC 943.55, MEAD 2,769.70), from pack v1.26', 29188.16, 'revenue not billed',
     'Andrew', 'Check each against the final invoices: bill it or drop it, and say why.'),
    ('Premiair 6870961: 1,817.22 ex GST not matched to any VMS line (invoice rejected)', 1817.22, 'cost could fall', 'Andrew / Premiair',
     'Ask Premiair what the extra is for. VMS19 and VMS20 are billed to the V8s at 0.00 on 9961265 (L25, L26), so their 580.00 cost is not recovered.'),
    ('Q6847 pit-lane trailer 3,350.00: quoted, no order', 3350.00, 'cost could rise', 'Andrew', 'Was it supplied? If yes, raise the PO.'),
    ('Diesel: contract 10015831 bills diesel and labour 5,821.73; no fuel cost found', None, 'cost could rise', 'Andrew', 'Find the fuel PO or invoice.'),
    ('Credit 25165030 (1,187.75 labour, wrong PO): billed again elsewhere?', 1187.75, 'revenue could rise', 'Andrew', 'Confirm where it was re-billed.'),
    ('9961976 L61 pick-up charge 839.07: November forecast in v1.26', 839.07, 'revenue to confirm', 'Andrew', 'Check it was invoiced.'),
    ('Contracts 10015862 (crane) and 10015831 (diesel and labour): contracts seen, invoices not', 11167.28, 'revenue to confirm', 'Andrew',
     'Confirm they are invoiced; confirm their branch.'),
    ('Other contracts: only the October invoices seen (14 contracts)', None, 'revenue to confirm', 'Finance',
     'Confirm no further invoices or credits on them since 30 Oct.'),
    ('Consumables sold to the V8s carry no cost in the P&L (10000506 6,724.40; 10000475 and 10000484 scrim)', None, 'cost could rise', 'Finance',
     'Book the stock cost if Finance wants it in the job.'),
    ('Advanced: event week and demob weeks 1–3 show ‘fully received’ in Coates but not yet on the GC500 record', None, 'record only', 'Andrew',
     'Mark received on the record (no money moves).'),
]

# ---------- totals ----------
rev26 = D['revenue']['total']; cost26 = D['costs']['total']
drev = round(sum(r[4] for r in REV), 2)
dcost = round(sum(c[2] - c[1] for c in COST), 2)
assert abs(sum(c[1] for c in COST) - cost26) < 0.005, 'v1.26 suppliers must add to its cost total'
assert abs(sum(a for _, _, a, _ in ADV) - 328422.00) < 0.005
revF, costF = round(rev26 + drev, 2), round(cost26 + dcost, 2)
profF = round(revF - costF, 2)
firm = sum(c[2] for c in COST if c[5] in ('Final orders', 'Supplier invoice', 'PO', 'Invoice under query'))

# ---------- workbook ----------
wb = Workbook()
H = Font(bold=True, color='FFFFFF'); HF = PatternFill('solid', fgColor='14181D'); B = Font(bold=True)
TOT = PatternFill('solid', fgColor='F1EEEC'); ORA = PatternFill('solid', fgColor='FFE8D9')
thin = Side(style='thin', color='D9D4CF'); BOX = Border(bottom=thin)
M = '#,##0.00;[Red]-#,##0.00'

def sheet(ws, title, headers, widths):
    ws.title = title
    ws.append(headers)
    for i, w in enumerate(widths, 1):
        ws.column_dimensions[get_column_letter(i)].width = w
        c = ws.cell(1, i); c.font = H; c.fill = HF; c.alignment = Alignment(wrap_text=True, vertical='top')
    ws.freeze_panes = 'A2'

def money(ws, cols):
    for row in ws.iter_rows(min_row=2):
        for c in row:
            if c.column in cols: c.number_format = M
            c.alignment = Alignment(wrap_text=True, vertical='top')

# Summary
ws = wb.active; sheet(ws, 'Summary', ['GC500 2026 — final P&L for Finance (AUD ex GST)', 'Pack v1.26 (3 Nov)', 'Change since', 'Final (4 Dec)'], [54, 18, 16, 18])
ws.append(['Revenue (invoices and contracts to V8 Supercars)', rev26, "='Revenue changes'!E%d" % (len(REV) + 2), '=B2+C2'])
ws.append(['Direct costs', cost26, "='Costs by supplier'!D%d" % (len(COST) + 2), '=B3+C3'])
ws.append(['Profit (revenue less direct costs)', '=B2-B3', '=C2-C3', '=D2-D3'])
ws.append(['Margin', '=B4/B2', None, '=D4/D2'])
for r in (4, 5):
    for c in range(1, 5): ws.cell(r, c).font = B; ws.cell(r, c).fill = TOT
for c in 'BD': ws[f'{c}5'].number_format = '0.0%'
ws.append([])
ws.append(['Final costs backed by final orders, supplier invoices or POs', None, None, round(firm, 2)])
ws.append(['Final costs still estimate, tracker or allocation', None, None, round(costF - firm, 2)])
ws.append(['Open items that could move the result: see "Open items"', None, None, None])
ws.append([])
notes = [
    'Basis: pack v1.26 as carried on the live GC500 page (v13.09, record 12749; 604 checks passed on 3 Nov), bridged line by line to the final POs and V8s invoices Andrew supplied on 4 Dec 2026.',
    'Costs are the pack’s direct job costs: rehire, transport, labour hire, salary allowance, accommodation, meals and consumable POs. The pack’s treatment of Coates staff labour (branch journals) is unchanged.',
    'Nothing from 2025 and nothing from other branches’ jobs is included.',
    'These are management figures from source documents, not the general ledger. Finance to reconcile to the GL.',
]
for n in notes:
    ws.append([n]); ws.merge_cells(start_row=ws.max_row, start_column=1, end_row=ws.max_row, end_column=4); ws.row_dimensions[ws.max_row].height = 32
money(ws, {2, 3, 4})
for c in 'BD': ws[f'{c}5'].number_format = '0.0%'

# Revenue v1.26
w2 = wb.create_sheet(); sheet(w2, 'Revenue v1.26', ['Invoice', 'Date', 'Contract', 'Customer PO', 'Branch', 'Ex GST'], [12, 12, 12, 26, 9, 14])
for i in D['invoices']: w2.append([i['inv'], i['date'], i['contract'], i.get('customerPO', ''), i['branch'], i['ex']])
for l in D['novForecastLines']: w2.append([f"{l['line']} (Nov forecast)", '', l['contract'], '', l['branch'], l['amount']])
n = w2.max_row; w2.append(['Total', '', '', '', '', f'=SUM(F2:F{n})']); w2.cell(n + 1, 1).font = B; w2.cell(n + 1, 6).font = B
money(w2, {6})

# Revenue changes
w3 = wb.create_sheet(); sheet(w3, 'Revenue changes', ['Document', 'Kind', 'Contract', 'Branch', 'Ex GST', 'Status', 'Note'], [18, 22, 11, 11, 13, 24, 80])
for r in REV: w3.append(list(r))
n = w3.max_row; w3.append(['Total change', '', '', '', f'=SUM(E2:E{n})']); w3.cell(n + 1, 1).font = B; w3.cell(n + 1, 5).font = B
money(w3, {5})

# Costs by supplier
w4 = wb.create_sheet(); sheet(w4, 'Costs by supplier', ['Supplier', 'Pack v1.26', 'Final', 'Change', 'Branch', 'Basis', 'Evidence'], [28, 14, 14, 13, 14, 18, 90])
for i, c in enumerate(COST, 2):
    w4.append([c[0], c[1], c[2], f'=C{i}-B{i}', c[3], c[5], c[4]])
    if c[5] in ('Largely estimate', 'Part estimate', 'Invoice under query'): w4.cell(i, 6).fill = ORA
n = w4.max_row; w4.append(['Total', f'=SUM(B2:B{n})', f'=SUM(C2:C{n})', f'=SUM(D2:D{n})'])
for c in range(1, 5): w4.cell(n + 1, c).font = B
money(w4, {2, 3, 4})

# Advanced POs
w5 = wb.create_sheet(); sheet(w5, 'Advanced POs', ['PO', 'What', 'Ex GST', 'Inc GST', 'Completed (Coates)', 'On the GC500 record'], [10, 42, 13, 13, 16, 22])
for i, (po, what, ex, done) in enumerate(ADV, 2): w5.append([po, what, ex, f'=ROUND(C{i}*1.1,2)', done, 'Yes, same amount'])
n = w5.max_row; w5.append(['Total', '', f'=SUM(C2:C{n})', f'=SUM(D2:D{n})']); w5.cell(n + 1, 1).font = B
money(w5, {3, 4})

# Open items
w6 = wb.create_sheet(); sheet(w6, 'Open items', ['#', 'Item', 'Amount', 'Effect', 'Owner', 'Action'], [4, 60, 13, 18, 16, 70])
for i, o in enumerate(OPEN, 1): w6.append([i, *o])
money(w6, {3})

# v1.26 cost lines (for tracing)
w7 = wb.create_sheet(); sheet(w7, 'Cost lines v1.26', ['Supplier', 'Branch', 'Account', 'Sep', 'Oct', 'Nov', 'State', 'What'], [26, 10, 14, 12, 12, 12, 22, 90])
for l in D['lines']: w7.append([l['supplier'], l['branch'], l.get('account'), l.get('sep', 0), l.get('oct', 0), l.get('nov', 0), l.get('state'), l['what']])
money(w7, {4, 5, 6})

for w in wb.worksheets:
    w.page_setup.orientation = 'landscape'; w.page_setup.paperSize = 9; w.page_setup.fitToWidth = 1; w.page_setup.fitToHeight = 0
    w.sheet_properties.pageSetUpPr.fitToPage = True; w.print_title_rows = '1:1'
wb.save(OUT)
print(json.dumps({'rev26': rev26, 'drev': drev, 'revF': revF, 'cost26': cost26, 'dcost': dcost, 'costF': costF, 'profit': profF,
                  'margin': round(profF / revF * 100, 1), 'firm': round(firm, 2), 'soft': round(costF - firm, 2), 'out': str(OUT)}, indent=1))
