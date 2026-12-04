// GC500 2026 job close-out: slides for the National CEO (8 Dec 2026). Private.
// Every figure comes from numbers.json (numbers.py, from the final P&L builder's data). AUD ex GST.
const fs = require("fs");
const path = require("path");
const pptxgen = require("pptxgenjs");
const SKILL = "/root/.claude/skills/synced/46c34c14-8051-424c-b82f-ef812fcaba8f_7ee7594d-a5ed-4ba4-8f7c-4449fed351c7";
const { applyTheme } = require(SKILL + "/pptx/scripts/apply_theme.js");
const COG = SKILL + "/coates-reporting/assets/coates-way-cog.png";

const N = JSON.parse(fs.readFileSync(path.join(__dirname, "numbers.json"), "utf8"));
const OUT = path.join(__dirname, "GC500_2026_CEO_close-out_8Dec2026.pptx");

// ---------- theme: Coates orange (sampled from the cog), charcoal, the cog's pillar colours ----------
const THEME = {
  name: "Coates GC500",
  headFontFace: "Calibri",
  bodyFontFace: "Calibri",
  colors: {
    dk1: "14181D", lt1: "FFFFFF", dk2: "3A3F45", lt2: "F2F2F2",
    accent1: "F26222", // Coates orange
    accent2: "25376A", // Financials (cog)
    accent3: "587735", // Assets (cog)
    accent4: "999999", // Operations (cog)
    accent5: "C44C28", // People (cog)
    accent6: "2E7D32", // RAG green
    hlink: "F26222", folHlink: "C44C28",
  },
};
const HEX = THEME.colors;
const RAG = { RED: "C62828", AMBER: "F2A900", GREEN: "2E7D32" };
const MUTED = "5F656C";

// ---------- number formats ----------
const k = (x) => "$" + Math.round(x / 1000).toLocaleString("en-AU") + "k";
const k1 = (x) => "$" + (Math.round(x / 100) / 10).toLocaleString("en-AU", { minimumFractionDigits: 1 }) + "k";
const M2 = (x) => "$" + (x / 1e6).toFixed(2) + "M";
const d0 = (x) => Math.round(x).toLocaleString("en-AU");
const d2 = (x) => x.toLocaleString("en-AU", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
const pct = (x) => x.toFixed(1) + "%";

const pres = new pptxgen();
pres.layout = "LAYOUT_WIDE"; // 13.333 x 7.5
pres.theme = { headFontFace: THEME.headFontFace, bodyFontFace: THEME.bodyFontFace };
pres.author = "Andrew Fisher";
pres.company = "Coates";
pres.title = "GC500 2026 job close-out";
pres.subject = "Did GC500 make money? Final P&L for the National CEO";
const C = pres.SchemeColor;

const FOOT_L = "GC500 2026 close-out · AUD ex GST · Source: final POs and V8s invoices to 4 Dec 2026 · Management figures, not yet reconciled to the GL";
const FOOT_R = "Author: Andrew Fisher · POWERED BY SITEIQ";

// ---------- layouts ----------
pres.defineSlideMaster({
  title: "CONTENT",
  background: { color: HEX.lt1 },
  margin: [0.5, 0.6, 0.7, 0.6],
  objects: [
    { placeholder: { options: { name: "title", type: "title", x: 0.6, y: 0.82, w: 12.1, h: 0.72, fontSize: 32, bold: true, color: C.text1, valign: "top", align: "left", margin: 0 }, text: "" } },
    { placeholder: { options: { name: "lede", type: "body", x: 0.6, y: 1.55, w: 12.1, h: 0.45, fontSize: 16, color: C.text2, valign: "top", margin: 0, bullet: false }, text: "" } },
    { text: { text: FOOT_L, options: { x: 0.6, y: 6.98, w: 8.4, h: 0.3, fontSize: 10, color: MUTED, margin: 0, valign: "middle" } } },
    { text: { text: FOOT_R, options: { x: 9.0, y: 6.98, w: 3.25, h: 0.3, fontSize: 10, color: MUTED, margin: 0, valign: "middle", align: "right" } } },
  ],
  slideNumber: { x: 12.33, y: 6.98, w: 0.4, h: 0.3, fontSize: 10, color: MUTED, align: "right", margin: 0 },
});
pres.defineSlideMaster({
  title: "TITLE_DARK",
  background: { color: HEX.dk1 },
  objects: [
    { text: { text: "Source: final POs and V8s invoices to 4 Dec 2026, bridged from P&L pack v1.26 · Management figures, not yet reconciled to the GL", options: { x: 0.7, y: 6.98, w: 11.9, h: 0.3, fontSize: 10, color: "A6A6A6", margin: 0, valign: "middle" } } },
  ],
});
pres.defineSlideMaster({
  title: "CLOSE_DARK",
  background: { color: HEX.dk1 },
  margin: [0.5, 0.6, 0.7, 0.6],
  objects: [
    { placeholder: { options: { name: "title", type: "title", x: 0.6, y: 0.82, w: 12.1, h: 0.72, fontSize: 32, bold: true, color: C.background1, valign: "top", align: "left", margin: 0 }, text: "" } },
    { text: { text: FOOT_L, options: { x: 0.6, y: 6.98, w: 8.4, h: 0.3, fontSize: 10, color: "A6A6A6", margin: 0, valign: "middle" } } },
    { text: { text: FOOT_R, options: { x: 9.0, y: 6.98, w: 3.25, h: 0.3, fontSize: 10, color: "A6A6A6", margin: 0, valign: "middle", align: "right" } } },
  ],
  slideNumber: { x: 12.33, y: 6.98, w: 0.4, h: 0.3, fontSize: 10, color: "A6A6A6", align: "right", margin: 0 },
});

// The Coates Way pillar chip that opens every content slide (the deck's motif).
function chip(slide, label, fill, textColor) {
  const w = 0.32 + label.length * 0.105;
  slide.addText(label, {
    shape: pres.shapes.ROUNDED_RECTANGLE, rectRadius: 0.08, x: 0.6, y: 0.36, w, h: 0.32,
    fill: { color: fill }, color: textColor, fontSize: 11, bold: true, charSpacing: 1.5, align: "center", valign: "middle", margin: 0,
    objectName: "Pillar chip", isTextBox: true,
  });
}
const chartBase = () => ({
  catAxisLabelColor: HEX.dk2, catAxisLabelFontFace: "+mn-lt", catAxisLabelFontSize: 13,
  valAxisLabelColor: HEX.dk2, valAxisLabelFontFace: "+mn-lt", valAxisLabelFontSize: 12,
  dataLabelColor: HEX.dk1, dataLabelFontFace: "+mn-lt", dataLabelFontSize: 13, dataLabelFontBold: true,
  titleColor: HEX.dk1, titleFontFace: "+mn-lt", titleFontSize: 15,
  valGridLine: { style: "none" }, catGridLine: { style: "none" },
  catAxisLineShow: false, valAxisHidden: true, showLegend: false,
});

// =====================================================================================
// 1. Title: the answer
// =====================================================================================
pres.addSection({ title: "The answer" });
let s = pres.addSlide({ masterName: "TITLE_DARK", sectionTitle: "The answer" });
s.addText("GC500 2026 · V8 SUPERCARS GOLD COAST 500 · JOB CLOSE-OUT", { x: 0.7, y: 0.85, w: 7.8, h: 0.4, fontSize: 13, bold: true, color: C.accent1, charSpacing: 2, margin: 0, isTextBox: true, objectName: "Eyebrow" });
s.addText("Did GC500 make money?", { x: 0.7, y: 1.45, w: 7.8, h: 0.8, fontSize: 40, bold: true, color: C.background1, margin: 0, isTextBox: true, objectName: "Question" });
s.addText([
  { text: "Yes. ", options: { color: C.accent1 } },
  { text: k(N.profit) + " profit", options: { color: C.background1 } },
], { x: 0.7, y: 2.35, w: 7.9, h: 1.2, fontSize: 60, bold: true, margin: 0, valign: "middle", isTextBox: true, objectName: "Answer" });
s.addText([
  { text: `on ${M2(N.revenue)} revenue: ${pct(N.margin)}, after our own people's wages.`, options: { breakLine: true } },
  { text: `Even on a cautious view, it's about ${k(N.scenarios[1].profit)}.` },
], { x: 0.7, y: 3.65, w: 7.8, h: 1.0, fontSize: 22, color: C.background2, margin: 0, valign: "top", paraSpaceAfter: 4, isTextBox: true, objectName: "Support" });
s.addText([
  { text: "Prepared for the National CEO · Tuesday 8 Dec 2026", options: { breakLine: true } },
  { text: "Author: Andrew Fisher · POWERED BY SITEIQ", options: { bold: true } },
], { x: 0.7, y: 5.55, w: 7.8, h: 0.75, fontSize: 14, color: C.background2, margin: 0, valign: "top", paraSpaceAfter: 4, isTextBox: true, objectName: "Byline" });
s.addImage({ path: COG, x: 8.85, y: 1.2, w: 3.9, h: 3.9, altText: "The Coates Way cog: Best Service and Value at the centre, the People, Operations, Assets and Financials pillars, and the seven traits", objectName: "Coates Way cog" });
s.addText("The Coates Way: Best Service & Value", { x: 8.85, y: 5.2, w: 3.9, h: 0.35, fontSize: 12, color: "A6A6A6", align: "center", margin: 0, isTextBox: true, objectName: "Cog caption" });
s.addNotes(
  `The short answer is yes. GC500 made ${k(N.profit)} on ${M2(N.revenue)} of revenue, ${pct(N.margin)}, all ex GST. ` +
  `That's after our own staff's wages, about ${k(N.wages)}, which I've estimated at the labour-hire rate until payroll gives the actual; before wages it's ${k(N.profitBeforeWages)}. ` +
  `That's built from the final POs and every V8s invoice to 4 Dec, not estimates on a page. On a cautious view of the open items, it's still about ${k(N.scenarios[1].profit)}. ` +
  `Finance are auditing it this week and still need to reconcile it to the ledger, so treat these as management figures until they sign off.`
);

// =====================================================================================
// 2. The P&L at a glance
// =====================================================================================
s = pres.addSlide({ masterName: "CONTENT", sectionTitle: "The answer" });
chip(s, "FINANCIALS", HEX.accent2, HEX.lt1);
s.addText(`GC500 made ${k(N.profit)} profit on ${M2(N.revenue)}`, { placeholder: "title" });
s.addText(`Revenue less the job's costs, our own staff's wages included (estimated). AUD ex GST, to 4 Dec 2026.`, { placeholder: "lede" });
const tiles = [
  ["Revenue", M2(N.revenue), d2(N.revenue), C.text1],
  ["Costs", k(N.costs), `incl. ${k(N.wages)} our wages (est.)`, C.text1],
  ["Profit", k(N.profit), d2(N.profit), C.accent1],
  ["Margin", pct(N.margin), "profit ÷ revenue", C.accent1],
];
tiles.forEach(([label, big, small, col], i) => {
  const x = 0.6 + (i % 2) * 3.05, y = 2.25 + Math.floor(i / 2) * 1.95;
  s.addShape(pres.shapes.ROUNDED_RECTANGLE, { x, y, w: 2.85, h: 1.75, rectRadius: 0.1, fill: { color: C.background2 }, line: { type: "none" }, objectName: `KPI tile ${label}` });
  s.addText(label, { x: x + 0.25, y: y + 0.2, w: 2.4, h: 0.35, fontSize: 15, color: C.text2, margin: 0, isTextBox: true, objectName: `KPI label ${label}` });
  s.addText(big, { x: x + 0.25, y: y + 0.55, w: 2.4, h: 0.7, fontSize: 36, bold: true, color: col, margin: 0, valign: "middle", isTextBox: true, objectName: `KPI value ${label}` });
  s.addText(small, { x: x + 0.25, y: y + 1.27, w: 2.4, h: 0.3, fontSize: 12, color: MUTED, margin: 0, isTextBox: true, objectName: `KPI detail ${label}` });
});
const shortNames = ["Fencing rehire (Advanced)", "Toilets & water rehire", "Transport (carriers)", "Labour hire, travel, salary", "Our staff wages (est.)", "Other rehire & consumables"];
const cg = N.costGroups.map(([n, a], i) => [`${shortNames[i]} · ${Math.round(a / N.costs * 100)}%`, a]);
s.addChart(pres.charts.BAR, [{ name: "Cost", labels: cg.map((c) => c[0]), values: cg.map((c) => Math.round(c[1] / 100) / 10) }], {
  ...chartBase(), x: 6.95, y: 2.1, w: 5.8, h: 3.75, barDir: "bar", catAxisOrientation: "maxMin", barGapWidthPct: 45,
  chartColors: [HEX.accent1], showValue: true, dataLabelPosition: "outEnd", dataLabelFormatCode: '"$"#,##0"k"',
  showTitle: true, title: `Where the ${k(N.costs)} of cost went`, valAxisMaxVal: 400,
  objectName: "Chart cost mix", altText: "Bar chart of direct costs by type: " + cg.map((c) => `${c[0]} ${k(c[1])}`).join("; "),
});
s.addText(
  `Our staff wages: ${N.wageHours.paid.toLocaleString("en-AU")} paid hours (${N.wageHours.people.length} people) at the labour-hire rate, $${N.wageRate.toFixed(2)}/h plus overtime, until payroll gives the actual. Before them, profit is ${k(N.profitBeforeWages)} (${pct(N.marginBeforeWages)}). Not in: our fleet's ownership costs and overheads, so it isn't an EBIT figure.`,
  { x: 0.6, y: 6.15, w: 12.1, h: 0.6, fontSize: 12, color: MUTED, margin: 0, valign: "top", isTextBox: true, objectName: "Basis note" }
);
s.addNotes(
  `Revenue is every invoice and contract to V8 Supercars: ${d2(N.revenue)}. Direct costs are ${d2(N.costs)}, profit ${d2(N.profit)}. ` +
  `Rehire is the big cost: fencing from Advanced at ${d0(N.costGroups[0][1])} and toilets from Event Portables at ${d0(N.costGroups[1][1])}, about 69% of the cost between them. Transport is next at ${k(N.costGroups[2][1])}. ` +
  `Our own people's wages are in: ${N.wageHours.paid} paid hours priced at the labour-hire rate, about ${k(N.wages)}, until payroll gives the real figure. What's still not in is our fleet's ownership cost and overheads, so it's not an EBIT number.`
);

// =====================================================================================
// 3. By branch
// =====================================================================================
pres.addSection({ title: "Where it came from" });
s = pres.addSlide({ masterName: "CONTENT", sectionTitle: "Where it came from" });
chip(s, "FINANCIALS", HEX.accent2, HEX.lt1);
const B = N.branches;
const big2Rev = (B[0].rev + B[1].rev) / N.revenue * 100, big2Prof = (B[0].profit + B[1].profit) / N.profit * 100;
s.addText("Every branch made money on GC500", { placeholder: "title" });
s.addText(`KINP and STPS carried the job: ${Math.round(big2Rev)}% of the revenue and ${Math.round(big2Prof)}% of the profit.`, { placeholder: "lede" });
const bName = (b) => (b === "TBC" ? "To confirm" : b);
s.addChart(pres.charts.BAR, [{ name: "Profit", labels: B.map((b) => bName(b.b)), values: B.map((b) => Math.round(b.profit / 100) / 10) }], {
  ...chartBase(), x: 0.6, y: 2.15, w: 5.6, h: 4.0, barDir: "col", barGapWidthPct: 55,
  chartColors: [HEX.accent2], showValue: true, dataLabelPosition: "outEnd", dataLabelFormatCode: '"$"#,##0"k"',
  showTitle: true, title: "Profit by branch", valAxisMaxVal: 260,
  objectName: "Chart profit by branch", altText: "Column chart of profit by branch: " + B.map((b) => `${bName(b.b)} ${k(b.profit)}`).join("; "),
});
const th = (t, al) => ({ text: t, options: { bold: true, color: HEX.lt1, fill: { color: HEX.dk1 }, align: al || "right" } });
const rows = [[th("Branch", "left"), th("Revenue"), th("Costs"), th("Profit"), th("Margin")]];
B.forEach((b) => rows.push([
  { text: bName(b.b), options: { align: "left", bold: true } },
  { text: d0(b.rev) }, { text: b.cost ? d0(b.cost) : "—" }, { text: d0(b.profit) },
  { text: b.b === "TBC" ? "—" : pct(b.margin) },
]));
const tot = { bold: true, fill: { color: HEX.lt2 } };
rows.push([
  { text: "GC500", options: { ...tot, align: "left" } }, { text: d0(N.revenue), options: tot }, { text: d0(N.costs), options: tot },
  { text: d0(N.profit), options: { ...tot, color: HEX.accent1 } }, { text: pct(N.margin), options: { ...tot, color: HEX.accent1 } },
]);
s.addTable(rows, {
  x: 6.6, y: 2.25, w: 6.1, colW: [1.5, 1.25, 1.15, 1.2, 1.0], rowH: 0.42, fontSize: 14, color: HEX.dk1, align: "right", valign: "middle",
  border: { type: "solid", pt: 0.75, color: "D9D9D9" }, margin: [0, 0.08, 0, 0.08], objectName: "Table by branch",
});
s.addText(
  "Our staff wages sit on the branch each shift was worked for. Labour hire, accommodation, meals and the salary allowance sit mostly on KINP. To confirm: two contracts (crane; diesel and labour), invoices and branch not yet confirmed.",
  { x: 6.6, y: 5.35, w: 6.1, h: 0.85, fontSize: 12, color: MUTED, margin: 0, valign: "top", isTextBox: true, objectName: "Branch note" }
);
s.addNotes(
  `KINP made ${k(B[0].profit)} at ${pct(B[0].margin)}: buildings, toilets and generators, and it carries most of the people costs. ` +
  `STPS made ${k(B[1].profit)} at ${pct(B[1].margin)}, held down by the hired-in fencing (next slide). NVAC made ${k(B[2].profit)} and MEAD ${k(B[3].profit)}, both small but at high margins on our own gear. ` +
  `${k(N.tbcContracts)} sits in "to confirm": the crane and the diesel-and-labour contracts. We've seen the contracts but not the invoices yet.`
);

// =====================================================================================
// 4. Fencing vs everything else
// =====================================================================================
s = pres.addSlide({ masterName: "CONTENT", sectionTitle: "Where it came from" });
chip(s, "ASSETS", HEX.accent3, HEX.lt1);
const F = N.fence, R = N.rest, SH = N.shares;
s.addText(`Fencing: ${Math.round(SH.fenceRevShare)}% of revenue, ${Math.round(SH.fenceProfitShare)}% of profit`, { placeholder: "title" });
s.addText(`Hired-in fencing ran thin at ${pct(F.margin)}. The rest of the job earned ${pct(R.margin)}.`, { placeholder: "lede" });
s.addChart(pres.charts.BAR, [
  { name: "Fencing (hired in)", labels: ["Revenue", "Profit"], values: [SH.fenceRevShare, SH.fenceProfitShare] },
  { name: "Everything else", labels: ["Revenue", "Profit"], values: [Math.round((100 - SH.fenceRevShare) * 10) / 10, Math.round((100 - SH.fenceProfitShare) * 10) / 10] },
], {
  ...chartBase(), x: 0.6, y: 2.15, w: 6.0, h: 2.75, barDir: "bar", barGrouping: "percentStacked", barGapWidthPct: 40, catAxisOrientation: "maxMin",
  chartColors: [HEX.accent1, HEX.dk2], showValue: true, dataLabelPosition: "ctr", dataLabelFormatCode: '0"%"', dataLabelColor: HEX.lt1,
  showLegend: true, legendPos: "b", legendFontSize: 13, legendFontFace: "+mn-lt", legendColor: HEX.dk2,
  showTitle: true, title: "Fencing's share of GC500", catAxisLabelFontSize: 14,
  objectName: "Chart fencing share", altText: `Fencing is ${pct(SH.fenceRevShare)} of revenue but ${pct(SH.fenceProfitShare)} of profit`,
});
const card = (x, head, sub, rowsC, marg, col) => {
  s.addShape(pres.shapes.ROUNDED_RECTANGLE, { x, y: 2.2, w: 2.85, h: 3.05, rectRadius: 0.1, fill: { color: C.background2 }, line: { type: "none" }, objectName: `Card ${head}` });
  s.addText(head, { x: x + 0.22, y: 2.36, w: 2.45, h: 0.38, fontSize: 17, bold: true, color: C.text1, margin: 0, isTextBox: true, objectName: `Card head ${head}` });
  s.addText(sub, { x: x + 0.22, y: 2.74, w: 2.45, h: 0.62, fontSize: 12, color: MUTED, margin: 0, valign: "top", isTextBox: true, objectName: `Card sub ${head}` });
  s.addText(rowsC.map(([l, v], i) => ({ text: `${l}  ${v}`, options: { breakLine: i < rowsC.length - 1 } })),
    { x: x + 0.22, y: 3.4, w: 2.45, h: 0.95, fontSize: 14, color: C.text2, margin: 0, valign: "top", paraSpaceAfter: 2, isTextBox: true, objectName: `Card figures ${head}` });
  s.addText([{ text: marg, options: { bold: true, fontSize: 32, color: col, breakLine: true } }, { text: "margin", options: { fontSize: 12, color: MUTED } }],
    { x: x + 0.22, y: 4.35, w: 2.45, h: 0.8, margin: 0, valign: "top", isTextBox: true, objectName: `Card margin ${head}` });
};
card(6.95, "Fencing", "Hired in from Advanced (STPS)", [["Revenue", k(F.rev)], ["Costs", k(F.cost)], ["Profit", k(F.profit)]], pct(F.margin), C.accent1);
card(9.95, "Everything else", "Our own gear, plus the toilet rehire", [["Revenue", k(R.rev)], ["Costs", k(R.cost)], ["Profit", k(R.profit)]], pct(R.margin), C.text1);
s.addShape(pres.shapes.ROUNDED_RECTANGLE, { x: 0.6, y: 5.5, w: 12.1, h: 0.95, rectRadius: 0.1, fill: { color: "FDE8DC" }, line: { type: "none" }, objectName: "Callout box" });
s.addText([
  { text: `Our ${k(N.variation)} fencing correction to the V8s carried it. `, options: { bold: true } },
  { text: `Without it, fencing would have made about ${k(F.profitWithoutVariation)} (${pct(F.marginWithoutVariation)}). Within STPS, the gear that isn't fencing (VMS boards, water barriers, scrim) made ${k(N.stpsRest.profit)} at ${pct(N.stpsRest.margin)}.` },
], { x: 0.85, y: 5.58, w: 11.6, h: 0.8, fontSize: 15, color: C.text1, margin: 0, valign: "middle", isTextBox: true, objectName: "Callout text" });
s.addNotes(
  `Fencing was the biggest line on the job: ${k(F.rev)} of revenue. But we hired it all in from Advanced at ${d0(N.advancedTotal)}, plus semis, ties and a forklift, so it only made ${k(F.profit)}, ${pct(F.margin)}. ` +
  `The ${d2(N.variation)} correction we billed the V8s in November is what kept it in the black at a decent number; without it fencing made about ${k(F.profitWithoutVariation)}. ` +
  `Where we used our own fleet, the margins are strong. That's the Assets pillar working: our own gear earning its return. It shapes how we should quote fencing next year.`
);

// =====================================================================================
// 5. How firm is the number
// =====================================================================================
pres.addSection({ title: "Risks and actions" });
s = pres.addSlide({ masterName: "CONTENT", sectionTitle: "Risks and actions" });
chip(s, "FINANCIALS", HEX.accent2, HEX.lt1);
const SC = N.scenarios;
s.addText(`Even on a cautious view, about ${k(SC[1].profit)}`, { placeholder: "title" });
s.addText(`${pct(N.firmPct)} of the cost is backed by final orders, supplier invoices or POs. Transport and our own wages are the big estimates.`, { placeholder: "lede" });
const scLabels = [`As it stands (${pct(SC[0].margin)})`, `Cautious (${pct(SC[1].margin)})`, `Estimates +20% (${pct(SC[2].margin)})`];
s.addChart(pres.charts.BAR, [{ name: "Profit", labels: scLabels, values: SC.map((x) => Math.round(x.profit / 100) / 10) }], {
  ...chartBase(), x: 0.6, y: 2.15, w: 6.1, h: 4.1, barDir: "col", barGapWidthPct: 60,
  chartColors: [HEX.accent1], showValue: true, dataLabelPosition: "outEnd", dataLabelFormatCode: '"$"#,##0"k"',
  showTitle: true, title: "GC500 profit under three views", valAxisMinVal: 0, valAxisMaxVal: 500, catAxisLabelFontSize: 12,
  objectName: "Chart scenarios", altText: "Column chart: " + SC.map((x, i) => `${scLabels[i]} ${k(x.profit)}`).join("; "),
});
s.addText("How the cautious view is built", { x: 7.1, y: 2.2, w: 5.6, h: 0.4, fontSize: 17, bold: true, color: C.text1, margin: 0, isTextBox: true, objectName: "Cautious head" });
const stepRows = [[{ text: "As it stands", options: { align: "left", bold: true } }, { text: k(SC[0].profit), options: { align: "right", bold: true } }]].concat(N.cautiousSteps.map(([l, a]) => [
  { text: "Less: " + l.charAt(0).toLowerCase() + l.slice(1), options: { align: "left" } }, { text: "−" + k1(-a), options: { align: "right", bold: true } },
]));
stepRows.push([{ text: "Cautious view", options: { align: "left", bold: true, fill: { color: HEX.lt2 } } }, { text: k(SC[1].profit), options: { align: "right", bold: true, color: HEX.accent1, fill: { color: HEX.lt2 } } }]);
s.addTable(stepRows, { x: 7.1, y: 2.65, w: 5.6, colW: [4.4, 1.2], rowH: 0.4, fontSize: 14, color: HEX.dk1, valign: "middle", border: { type: "solid", pt: 0.75, color: "D9D9D9" }, margin: [0, 0.08, 0, 0.08], objectName: "Table cautious steps" });
s.addText([
  { text: "Stress test: ", options: { bold: true } },
  { text: `if every estimate, tracker and allocation, our wages included (${k(N.soft)}), came in 20% higher, profit would still be ${k(SC[2].profit)}.`, options: { breakLine: true } },
  { text: "Not counted: ", options: { bold: true } },
  { text: `${k(N.notInvoiced)} on the job record that isn't on a V8s invoice yet. We'll bill it or drop it, with a reason.` },
], { x: 7.1, y: 4.85, w: 5.6, h: 1.4, fontSize: 14, color: C.text2, margin: 0, valign: "top", paraSpaceAfter: 8, isTextBox: true, objectName: "Stress and upside" });
s.addNotes(
  `How sure are we? ${k(N.firm)} of the ${k(N.costs)} cost is final: orders completed and invoiced, supplier invoices or POs. The other ${k(N.soft)} is estimate, tracker or allocation; the biggest pieces are our own wages, about ${k(N.wages)} at the labour-hire rate, and transport, ${k(N.transportEstimate)} with no carrier invoices yet. ` +
  `The cautious view assumes the carriers charge 25% over their minimums on the event and demob runs, adds the suppliers' gear we moved on our trucks, and assumes the pit-lane toilet trailer was supplied. That's about ${k(SC[1].profit)}. ` +
  `Even a blanket 20% blow-out on every estimate leaves ${k(SC[2].profit)}. There's also up to ${k(N.notInvoiced)} we may still be able to bill.`
);

// =====================================================================================
// 6. Open items: owner and date
// =====================================================================================
s = pres.addSlide({ masterName: "CONTENT", sectionTitle: "Risks and actions" });
chip(s, "OPERATIONS", HEX.accent4, HEX.dk1);
s.addText("What's left to close before the audit", { placeholder: "title" });
s.addText(`Each item has an owner and a date. None of them changes the answer. Done: all 11 Advanced orders match, ${k(N.advancedTotal)}.`, { placeholder: "lede" });
const ragCell = (r) => ({ text: r, options: { bold: true, align: "center", color: r === "AMBER" ? HEX.dk1 : HEX.lt1, fill: { color: RAG[r] }, fontSize: 12 } });
const hd = (t) => ({ text: t, options: { bold: true, color: HEX.lt1, fill: { color: HEX.dk1 } } });
const items = [
  ["RED", `About ${k1(N.journalAccrual)} fencing journal into STPS (Nov). Likely October's accrual not reversed`,
    "Ledger may count fencing twice. This P&L isn't affected", "Finance, with Andrew", "11 Dec"],
  ["AMBER", `Transport: ${k(N.transportEstimate)} is estimate; no carrier invoices yet (SFL, Irwins)`, `Cost could rise about ${k1(-N.cautiousSteps[0][1])}`, "Andrew, with Finance", "11 Dec"],
  ["AMBER", `${k(N.notInvoiced)} on the job record but on no V8s invoice`, `Upside, up to ${k(N.notInvoiced)}`, "Andrew", "11 Dec"],
  ["AMBER", `Two contracts, ${k(N.tbcContracts)} (crane; diesel and labour): invoices not seen, branch to confirm`, "Revenue at risk until invoiced", "Andrew", "11 Dec"],
  ["AMBER", `Our staff wages: ${k(N.wages)} estimated at the labour-hire rate; PM's ${k1(N.salaryAllowance)} salary allowance to confirm`, `About ${k1(N.wageHours.equivalent * 5)} per $5/h off the rate`, "Finance (payroll)", "11 Dec"],
  ["AMBER", `Smaller items: Job Connect invoices (${k(N.jobConnectEstimate)}), Premiair query (${k1(N.premiairQuery)}), pit-lane trailer (${k1(N.trailer)}), WAU aircons (cost unknown)`, "A few thousand either way", "Andrew", "18 Dec"],
];
const t6 = [[hd("Status"), hd("Item"), hd("What it could do"), hd("Owner"), hd("Due")]];
items.forEach(([r, a, b, o, d]) => t6.push([ragCell(r), { text: a }, { text: b }, { text: o }, { text: d }]));
s.addTable(t6, {
  x: 0.6, y: 2.15, w: 12.1, colW: [1.0, 5.2, 3.0, 2.05, 0.85], fontSize: 14, color: HEX.dk1, valign: "middle",
  rowH: [0.4, 0.58, 0.45, 0.45, 0.58, 0.58, 0.58],
  border: { type: "solid", pt: 0.75, color: "D9D9D9" }, margin: [0.03, 0.08, 0.03, 0.08], objectName: "Table open items",
});
s.addShape(pres.shapes.ROUNDED_RECTANGLE, { x: 0.6, y: 6.12, w: 12.1, h: 0.7, rectRadius: 0.1, fill: { color: "FDE8DC" }, line: { type: "none" }, objectName: "Journal test box" });
s.addText([
  { text: "The one test for the journal: ", options: { bold: true } },
  { text: `STPS fencing cost from Advanced, all months, should total $${d0(N.advancedTotal)} ex GST. If it's around ${k(N.advancedTotal + N.journalAccrual)}, it's counted twice and the journal should be reversed.` },
], { x: 0.85, y: 6.15, w: 11.6, h: 0.64, fontSize: 14, color: C.text1, margin: 0, valign: "middle", isTextBox: true, objectName: "Journal test text" });
s.addNotes(
  `The red one is the ledger, not the job. Finance are looking at about $34k of fencing cost journalled into STPS in November. If STPS's Advanced cost totals more than ${d0(N.advancedTotal)}, it's counted twice, most likely October's accrual not reversed, and it needs reversing. ` +
  `The ambers are paperwork to finish: carrier invoices, a few lines to bill or drop, two contracts to confirm, payroll's real cost for our own people, and some small items. ` +
  `The dates are what I'm working to so Finance has it all for the audit.`
);

// =====================================================================================
// 7. For 2027
// =====================================================================================
s = pres.addSlide({ masterName: "CLOSE_DARK", sectionTitle: "Risks and actions" });
s.addText("For 2027: three changes that protect the margin", { placeholder: "title" });
const asks = [
  ["Price fencing off Advanced's rates",
    `Build our margin into the quote and agree the variation process with the V8s up front. Fencing made ${pct(F.margin)} this year, ${pct(F.marginWithoutVariation)} before the correction.`,
    "PERFORMANCE-LED RESULTS"],
  ["No PO, no supply",
    "Raise every rehire and carrier order before the gear moves. The pit-lane trailer, Premiair and the carriers had no PO at close.",
    "RESILIENT PROCESSES"],
  ["Match carrier invoices weekly",
    `Tick carriers' invoices off the load schedule each week, so transport isn't a ${k(N.transportEstimate)} estimate at close.`,
    "EASE OF DOING BUSINESS"],
];
asks.forEach(([h, b, tag], i) => {
  const x = 0.6 + i * 4.13, y = 1.85;
  s.addShape(pres.shapes.ROUNDED_RECTANGLE, { x, y, w: 3.83, h: 3.95, rectRadius: 0.12, fill: { color: C.text2 }, line: { type: "none" }, objectName: `Change card ${i + 1}` });
  s.addText(String(i + 1), { shape: pres.shapes.OVAL, x: x + 0.3, y: y + 0.3, w: 0.6, h: 0.6, fill: { color: C.accent1 }, color: C.background1, fontSize: 22, bold: true, align: "center", valign: "middle", margin: 0, isTextBox: true, objectName: `Change number ${i + 1}` });
  s.addText(h, { x: x + 0.3, y: y + 1.05, w: 3.25, h: 0.85, fontSize: 20, bold: true, color: C.background1, margin: 0, valign: "top", isTextBox: true, objectName: `Change head ${i + 1}` });
  s.addText(b, { x: x + 0.3, y: y + 1.95, w: 3.25, h: 1.4, fontSize: 14, color: C.background2, margin: 0, valign: "top", isTextBox: true, objectName: `Change body ${i + 1}` });
  s.addText("COATES WAY · " + tag, { x: x + 0.3, y: y + 3.42, w: 3.25, h: 0.3, fontSize: 11, bold: true, color: C.accent1, charSpacing: 1, margin: 0, isTextBox: true, objectName: `Change trait ${i + 1}` });
});
s.addText([
  { text: "Bottom line: ", options: { bold: true, color: C.accent1 } },
  { text: `GC500 made ${k(N.profit)} at ${pct(N.margin)}. Fix the fencing price and the paperwork, and 2027 is worth more.`, options: { color: C.background1 } },
], { x: 0.6, y: 6.0, w: 12.1, h: 0.7, fontSize: 18, margin: 0, valign: "middle", isTextBox: true, objectName: "Bottom line" });
s.addNotes(
  `Three things I'd change for next year. First, price the fencing off Advanced's actual rates with our margin in it, and agree how variations work with the V8s before we start, so we're not relying on a correction invoice. ` +
  `Second, no PO, no supply: every rehire and every carrier ordered before the gear moves. Third, match the carriers' invoices to the load schedule every week, so we close out on actuals. ` +
  `None of that is about whether GC500 is worth doing. It clearly is.`
);

(async () => {
  await pres.writeFile({ fileName: OUT });
  await applyTheme(OUT, THEME);
  console.log("wrote", OUT);
})();
