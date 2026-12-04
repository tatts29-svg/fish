"""GC500 2026 CEO slides: every figure on the slides, worked out from the final P&L builder's own data
(final/build_final.py + final/pack_v126.json). Writes numbers.json for build_deck.js. Private."""
import json
from pathlib import Path

HERE = Path(__file__).parent
FINAL = HERE.parent / 'review_04Dec2026_final_pl'  # build_final.py; pack_v126.json is private and goes beside it
src = (FINAL / 'build_final.py').read_text()
data_part = src.split('# ---------- totals ----------')[0].split('# ---------- changes since pack v1.26')[1]
ns = {}
exec('REV = None\n' + data_part.split('\n', 1)[1], ns)
REV, COST, ADV, OPEN = ns['REV'], ns['COST'], ns['ADV'], ns['OPEN']
D = json.load(open(FINAL / 'pack_v126.json'))

r2 = lambda x: round(x + 0.0, 2)
rev26, cost26 = D['revenue']['total'], D['costs']['total']
revF = r2(rev26 + sum(r[4] for r in REV))
costF = r2(cost26 + sum(c[2] - c[1] for c in COST))
prof = r2(revF - costF)
firm = r2(sum(c[2] for c in COST if c[5] in ('Final orders', 'Supplier invoice', 'PO', 'Invoice under query')))
soft = r2(costF - firm)

# ---- our own staff wages (Andrew, 4 Dec: "what about labour costs") ----
# Coates wages are hours only on the record (no pay rates). Estimate: the pack's paid hours (running sheet, 14 Sep-13 Nov,
# split by the run rules) priced at Job Connect's ordinary rate on this job, 55.70, with the same overtime bands
# (x1.5, x2). The same method reproduces Job Connect's own labour-hire cost to the cent. Proxy until payroll gives the actual.
WAGE_RATE = 55.70
W = [x for x in D['labourJournal'] if x['kind'] == 'Coates wages']
eqh = lambda x: x['normal'] + 1.5 * x['x15'] + 2 * x['x2']
wagesBy = {b: r2(sum(eqh(x) for x in W if x['branch'] == b) * WAGE_RATE) for b in sorted({x['branch'] for x in W})}
wages = r2(sum(wagesBy.values()))
wageHours = {'paid': round(sum(x['normal'] + x['x15'] + x['x2'] for x in W), 1), 'equivalent': round(sum(eqh(x) for x in W), 1),
             'people': sorted({x['who'] for x in W})}
LH = [x for x in D['labourJournal'] if x['kind'] == 'Labour hire']
assert abs(sum(eqh(x) * (55.70 if '55.70' in x['type'] else 53.05) for x in LH) - sum(x['labourHire'] for x in LH)) < 2.0, 'method check'
profBefore, costBefore = prof, costF
costF = r2(costF + wages); prof = r2(revF - costF); soft = r2(soft + wages)

# ---- by branch: v1.26 branch figures + each change on its own branch ----
br = {b['b']: {'rev': b['revenue'], 'cost': b['costs']} for b in D['branches']}
br['TBC'] = {'rev': 0.0, 'cost': 0.0}
for r in REV:
    br['TBC' if r[3] == 'to confirm' else r[3]]['rev'] += r[4]
COST_BRANCH_DELTA = {  # where each supplier's change lands (build_final.py evidence column)
    'Advanced Temporary Fencing': {'STPS': 20385.00},
    'Event Portables': {'KINP': 6109.00},
    'Premiair Services': {'KINP': 1563.47},
    'BSF Mobile Cranes': {'KINP': 2195.00},
    'Queensland Forklifts': {'NVAC': 2090.00, 'MEAD': 144.00},
}
for c in COST:
    d = r2(c[2] - c[1])
    if d:
        split = COST_BRANCH_DELTA[c[0]]
        assert abs(sum(split.values()) - d) < 0.005, c[0]
        for b, a in split.items(): br[b]['cost'] += a
branches = []
for b, a in wagesBy.items(): br[b]['cost'] += a
for b in ('KINP', 'STPS', 'NVAC', 'MEAD', 'TBC'):
    v = br[b]; v['rev'], v['cost'] = r2(v['rev']), r2(v['cost'])
    p = r2(v['rev'] - v['cost'])
    branches.append({'b': b, 'rev': v['rev'], 'cost': v['cost'], 'profit': p, 'margin': round(p / v['rev'] * 100, 1)})
assert abs(sum(x['rev'] for x in branches) - revF) < 0.005 and abs(sum(x['cost'] for x in branches) - costF) < 0.005

# ---- where the cost went ----
f = {c[0]: c[2] for c in COST}
groups = [
    ('Fencing rehire (Advanced)', f['Advanced Temporary Fencing']),
    ('Toilets and water rehire (Event Portables)', f['Event Portables']),
    ('Transport (carriers)', f['Carriers (transport)']),
    ('People: labour hire, salary allowance, accommodation, meals',
     f['Job Connect (labour hire)'] + f['Salary allowance'] + f['Accommodation (tracker)'] + f['Meals and expenses (tracker)']),
    ('Our own staff wages (estimate)', wages),
    ('Other rehire, cranes and consumables',
     f['Premiair Services'] + f['United Rentals (Royal Wolf)'] + f['Queensland Forklifts'] + f['BSF Mobile Cranes']
     + f['CCI Supplies'] + f['Bunnings'] + f['Event Elec']),
]
groups = [(n, r2(a)) for n, a in groups]
assert abs(sum(a for _, a in groups) - costF) < 0.005

# ---- fencing vs everything else (STPS fencing, contract 9990776) ----
FENCE_REV = 370981.47 + 34248.43            # 9990776 invoiced + variation 25181858
FENCE_COST = 328422.00 + 12095.01 + 2638.64 + 2820.00  # Advanced + semis in + ties/pickets + forklift
assert abs(D['contracts'][[c['contract'] for c in D['contracts']].index('9990776')]['revenue'] - 370981.47) < 0.005
fence = {'rev': r2(FENCE_REV), 'cost': r2(FENCE_COST)}
fence['profit'] = r2(fence['rev'] - fence['cost']); fence['margin'] = round(fence['profit'] / fence['rev'] * 100, 1)
noVar = r2(fence['profit'] - 34248.43)
fence['profitWithoutVariation'] = noVar; fence['marginWithoutVariation'] = round(noVar / (fence['rev'] - 34248.43) * 100, 1)
rest = {'rev': r2(revF - fence['rev']), 'cost': r2(costF - fence['cost'])}
rest['profit'] = r2(rest['rev'] - rest['cost']); rest['margin'] = round(rest['profit'] / rest['rev'] * 100, 1)
assert not any(x['contract'] == '9990776' for x in W)
stps = next(x for x in branches if x['b'] == 'STPS')
stpsRest = {'rev': r2(stps['rev'] - fence['rev']), 'cost': r2(stps['cost'] - fence['cost'])}
stpsRest['profit'] = r2(stpsRest['rev'] - stpsRest['cost']); stpsRest['margin'] = round(stpsRest['profit'] / stpsRest['rev'] * 100, 1)
shares = {'fenceRevShare': round(fence['rev'] / revF * 100, 1), 'fenceProfitShare': round(fence['profit'] / prof * 100, 1)}

# ---- how firm: scenarios ----
SCHED_RUNS = 45870.00   # 121 unpriced event/demob runs at the schedule's own rates (STATUS, 4 Dec)
cautiousSteps = [('Carriers charge 25% over their minimums', r2(-0.25 * SCHED_RUNS)),
                 ("Suppliers' gear moved on our trucks", -2220.44),
                 ('Pit-lane toilet trailer, if it was supplied', -3350.00)]
cautious = r2(prof + sum(a for _, a in cautiousSteps))
stress = r2(prof - 0.20 * soft)
scen = [{'name': 'As it stands', 'profit': prof, 'margin': round(prof / revF * 100, 1)},
        {'name': 'Cautious view', 'profit': cautious, 'margin': round(cautious / revF * 100, 1)},
        {'name': 'Stress test: every estimate 20% higher', 'profit': stress, 'margin': round(stress / revF * 100, 1)}]

out = {
    'revenue': revF, 'costs': costF, 'profit': prof, 'margin': round(prof / revF * 100, 1),
    'rev26': rev26, 'cost26': cost26, 'firm': firm, 'soft': soft,
    'firmPct': round(firm / costF * 100, 1), 'softPct': round(soft / costF * 100, 1),
    'transportEstimate': 57078.63, 'notInvoiced': 29188.16, 'tbcContracts': 11167.28,
    'jobConnectEstimate': 9940.57, 'premiairQuery': 1817.22, 'trailer': 3350.00, 'advancedTotal': 328422.00,
    'journalAccrual': 34568.70, 'variation': 34248.43,
    'branches': branches, 'costGroups': groups, 'fence': fence, 'rest': rest, 'stpsRest': stpsRest, 'shares': shares,
    'cautiousSteps': cautiousSteps, 'scenarios': scen,
    'wages': wages, 'wagesBy': wagesBy, 'wageRate': WAGE_RATE, 'wageHours': wageHours, 'salaryAllowance': 14700.00,
    'profitBeforeWages': profBefore, 'costsBeforeWages': costBefore, 'marginBeforeWages': round(profBefore / revF * 100, 1),
}
(HERE / 'numbers.json').write_text(json.dumps(out, indent=1))
print(json.dumps(out, indent=1))
