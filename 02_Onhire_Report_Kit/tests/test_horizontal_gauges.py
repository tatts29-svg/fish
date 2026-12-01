"""Execute the gauge builders in actual generated client-report HTML."""
from pathlib import Path
import colorsys
import re
import shutil
import subprocess
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from build_showcase import render


@unittest.skipUnless(shutil.which("node"), "Node.js required for client-side gauge checks")
class HorizontalGaugeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.page = render({}, {})
        start = cls.page.index('function horizontalStreams(')
        end = cls.page.index('const stats=', start)
        fraction = cls.page.split('function measuredFraction(', 1)[1].split('\n}', 1)[0]
        digits = cls.page[cls.page.index("function gaugeDigits("):cls.page.index("const esc=")]
        cls.builders = digits + 'function measuredFraction(' + fraction + '\n}\n' + cls.page[start:end]
        cls.env = """
const assert=require('node:assert/strict');
const fmt=n=>n.toLocaleString('en-AU'), f1=fmt, esc=String, STATIC=false;
const target={innerHTML:'',classList:{add(){}}};
const fills=html=>[...html.matchAll(/class="(fb|fl)" style="--w:([0-9.e+-]+)%"/g)].map(x=>[x[1],Number(x[2])]);
"""

    stock_row_checks = r"""
// Mark only the output returned by the report's real glass renderer. This lets
// us verify each row's visible caption independently from its instrument.
const originalGauge = markedGauge;
markedGauge = (...args) => '<!--glass-->'+originalGauge(...args)+'<!--/glass-->';
function checkRows(html, expected) {
  const rows = html.split(/(?=data-measure=")/).slice(1);
  assert.equal(rows.length, expected.length);
  rows.forEach((row, index) => {
    const [label, reading] = expected[index];
    const glasses = [...row.matchAll(/<!--glass-->([\s\S]*?)<!--\/glass-->/g)];
    assert.equal(glasses.length, 1, label+' must use one shared glass gauge');
    assert.equal(glasses[0][1].replace(/<[^>]+>/g,'').trim(), '', label+' inside the glass');
    const caption = row.replace(glasses[0][0], '');
    assert.equal(caption.split('>'+label+'<').length - 1, 1, label+' must appear once outside the glass');
    assert.equal(caption.split('>'+reading+'<').length - 1, 1, label+' needs one external reading');
  });
}
"""

    def run_js(self, body):
        result = subprocess.run([shutil.which("node")], encoding="utf-8", input=self.env+self.builders+body,
                                capture_output=True)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_company_is_a_share_of_all_items_and_remains_clickable(self):
        self.run_js("""
companyBars(target,[{name:'Crew A',n:6},{name:'Crew B',n:4}],10);
assert.deepEqual(fills(target.innerHTML),[['fl',60],['fl',40]]);
assert.ok(target.innerHTML.includes('data-open="co:Crew A"')&&target.innerHTML.includes('of 10'));
""")

    def test_per_type_fleet_and_observed_peak(self):
        self.run_js("""
function row(on,site,best){return toolHoldingRow({name:'Pump',on,site,best},'pump',true)}
bars(target,[row(1,4,8),row(2,10,null),row(0,20,0),row(4,2,1)]);
assert.deepEqual(fills(target.innerHTML),[['fb',100],['fl',25],['fl',20],['fb',0],['fl',0],['fb',50]]);
for(const label of ['peak 8 (above current fleet)','peak unavailable','peak 0','verify fleet count','data-open="t:pump"']){
  assert.ok(target.innerHTML.includes(label)||target.innerHTML.replace(/<[^>]+>/g,'').includes(label),label)
}
bars(target,[row(0,0,null),row(0,null,null)]);
assert.deepEqual(fills(target.innerHTML),[]);
assert.ok(target.innerHTML.includes('no current fleet')&&target.innerHTML.includes('fleet size unavailable'));
""")

    def test_measured_width_extremes_and_reference_marks(self):
        self.run_js("""
assert.equal(horizontalPercent(0,100),0);
assert.equal(horizontalPercent(1,30000),100/30000);
assert.equal(horizontalPercent(999999,1000000),99.9999);
assert.equal(horizontalPercent(100,100),100);
assert.equal(horizontalPercent(101,100),100);
for(const v of [null,-1,'3',NaN,Infinity])assert.equal(horizontalPercent(v,4),null);
for(const d of [null,0,-1,NaN])assert.equal(horizontalFill('fl',1,d),'');
assert.ok(!horizontalFill('fl',0,10).includes('tube-stream'));
assert.ok(horizontalFill('fl',1,10).includes('tube-stream'));
assert.ok(markedGauge(50,150,100).includes('calc(100% - 2px)'));
assert.ok(!markedGauge(1,1,0).includes('class="tick"'));
""")

    def test_ranked_counts_explain_the_scale_and_empty_pulls(self):
        self.run_js("""
bars(target,[{name:'A',n:5.5},{name:'B',n:2.75}],{dec:1,rankUnit:'units per shift day'});
assert.ok(target.innerHTML.includes('5.5 units per shift day'));
assert.deepEqual(fills(target.innerHTML),[['fl',100],['fl',50]]);
bars(target,[],{max:0}); assert.ok(target.innerHTML.includes('Nothing to show'));
""")

    def test_catalogues_use_the_total_and_preserve_empty_data(self):
        browser = self.page.split('function catalogueQuantity(', 1)[1].split('function initQrGrid', 1)[0]
        self.run_js('function catalogueQuantity(' + browser + """
const panel={innerHTML:''}, $=()=>panel, $$=()=>[], plural=(n,s)=>n+' '+s+(n===1?'':'s');
const D={cat:{cons:[{name:'A',n:4,kinds:[]},{name:'B',n:12,kinds:[]}],tools:[]}};
browser(target,'cons');
assert.ok(target.innerHTML.includes('Share of 16 units'));
assert.ok(target.innerHTML.includes('--w:25%')&&target.innerHTML.includes('--w:75%'));
assert.ok(panel.innerHTML.includes('<h4>A</h4>'));
browser(target,'tools');assert.ok(target.innerHTML.includes('No categories'));
D.cat.cons.forEach(c=>{c.n=0}); browser(target,'cons');
assert.ok(!target.innerHTML.includes('NaN'));assert.ok(!target.innerHTML.includes('tube-stream'));
D.cat.cons[0].unknown=2;D.cat.cons[0].n=4;
browser(target,'cons');assert.ok(target.innerHTML.includes('4 confirmed · 2 lines pending'));
assert.ok(!target.innerHTML.includes('--w:')&&target.innerHTML.includes('all stock balances are known'));
assert.equal(catalogueQuantity({n:0,unknown:1},'units'),'Quantity unknown · 1 line pending');
""")

    def test_tooling_stock_uses_one_shared_gauge_and_external_reading_per_measure(self):
        catalogue = Path(__file__).resolve().parents[1] / "tooling_catalogue.js"
        self.run_js(self.stock_row_checks + "const window={matchMedia:()=>({matches:false,addEventListener(){}})};" +
                    catalogue.read_text(encoding="utf-8") + r"""
const fields = new Map();
function field(name) {
  if (!fields.has(name)) fields.set(name, {
    value:'', innerHTML:'', querySelector:field, addEventListener(){}, setAttribute(){}
  });
  return fields.get(name);
}
const stock = {fleet:14, available:14, on:0};
const owners = {Coates:stock};
function card(peak) {
  const variant = {name:'Harness', variant:'HARN', history_key:'h', assets:[],
    demand_peak:{all:peak, owners:{}}};
  const data = {utilisation:{variants:[variant], insights:{owners, variants:{h:{total:stock, owners}}}},
    stock_categories:{tooling:{categories:[]}}};
  assert.ok(window.MMGToolingCatalogue.mount(field('root'), data));
  return field('#tool-stock-results').innerHTML;
}
function measures(html) {
  return [...html.matchAll(/data-measure="([^"]+)"/g)].map(match=>match[1]);
}
const html = card({count:8});
assert.deepEqual(measures(html), ['fleet','available','on','peak']);
const current = [['Fleet',14],['Available',14],['On hire',0]];
checkRows(html, [...current, ['Recorded peak',8]]);
assert.equal((html.match(/>On hire(?: now)?</gi) || []).length, 1);
assert.deepEqual(fills(html), [['fl',100],['fl',100],['fl',0],['fl',100*(8/14)]]);
const owner = field('.catalogue-owners').innerHTML;
assert.deepEqual(measures(owner), ['fleet','available','on']);
checkRows(owner, current);
assert.deepEqual(fills(owner), [['fl',100],['fl',100],['fl',0]]);
const zero = card({count:0}), missing = card(null);
checkRows(zero, [...current, ['Recorded peak',0]]);
checkRows(missing, [...current, ['Recorded peak','—']]);
assert.deepEqual(fills(zero).map(([, value])=>value),[100,100,0,0]);
assert.deepEqual(fills(missing).map(([, value])=>value),[100,100,0]);
assert.ok(!zero.includes('no-reading') && missing.includes('no-reading'));
""")

    def test_consumable_stock_gauges_keep_signed_unknown_and_zero_readings(self):
        catalogue = Path(__file__).resolve().parents[1] / "consumables_catalogue.js"
        self.run_js(self.stock_row_checks + r"""
const window={addEventListener(){},matchMedia:()=>({matches:false,addEventListener(){}})};
const Option=class {};
""" + catalogue.read_text(encoding="utf-8") + r"""
const fields=new Map();
function field(id) {
  if (!fields.has(id)) fields.set(id,{
    value:'', add(){}, addEventListener(type,listener){this[type]=listener;}, focus(){}, scrollIntoView(){}
  });
  return fields.get(id);
}
const host={querySelector:field,ownerDocument:{querySelector:()=>null}};
const item={sku:'QA',name:'Wire brush',category:'Brushes',unit:'units',lines:[0],usage_index:0,
  available:null,issued:5,credited:8,net:-3};
const history=[
  {id:'previous',issued:5,credited:8,net:-3,qualified:true},
  {id:'missing-net',issued:6,credited:null,net:null,qualified:true},
  {id:'unfinished',issued:10,credited:0,net:10,qualified:false},
];
const data={clines:[{name:item.name}],consumable_usage:{rows:[{history,average_net:-3,net_shuts:1}]}};
const stock={products:[item],annual:{periods:history.map(row=>({
  id:row.id,label:row.id,year:2025,complete:row.id!=='unfinished'
}))}};
assert.ok(window.MMGConsumablesCatalogue.mount(host,stock,data,[]));
function metricSection() {
  const html=field('#cn-catalogue-list').innerHTML;
  assert.match(html,/data-open="stockline:0"/);
  assert.doesNotMatch(html,/data-(?:measure|metric)="credited"|>Credited(?: back)?</i);
  assert.doesNotMatch(html,/<table data-product-history/);
  let table='';
  const detail={open:true,dataset:{historyProduct:'0'},matches:()=>true,querySelector:()=>table,
    insertAdjacentHTML(position,markup){table+=markup;}};
  field('#cn-catalogue-list').toggle({target:detail});
  assert.match(table,/<th scope="col">Shutdown<\/th><th scope="col">Quantity issued<\/th><th scope="col">Net usage<\/th>/);
  const historyRows=new Map([...table.matchAll(/<tr data-period="([^"]+)">(.*?)<\/tr>/g)]
    .map(([,id,cells])=>[id,cells]));
  assert.match(historyRows.get('previous'),/data-metric="issued">5<\/td><td data-metric="net">-3 <small>net returns<\/small><\/td>/);
  assert.match(historyRows.get('missing-net'),/data-metric="issued">6<\/td><td data-metric="net">—<\/td>/);
  assert.ok(!historyRows.has('unfinished'));
  const product=html.slice(html.indexOf('<article'));
  return product.slice(product.indexOf('class="catalogue-readings'),
    product.indexOf('class="catalogue-planning"'));
}
let html=metricSection();
const initial=field('#cn-catalogue-list').innerHTML;
assert.match(initial,/Usage by shutdown<small>1 of 2 completed shutdowns with net usage/);
assert.doesNotMatch(initial,/catalogue-history-value/);
checkRows(html,[['Available stock','Unknown'],['Quantity issued',5],['Net usage this shutdown',-3],['Average usage per shutdown',-3]]);
assert.deepEqual(fills(html),[['fl',100],['fl',60],['fl',60]]);
assert.match(html,/data-measure="previous-average"[^>]*data-negative/);
assert.match(html,/data-measure="net"[^>]*data-negative|data-negative[^>]*data-measure="net"/);
assert.ok(html.includes('no-reading'));
assert.ok(html.includes('Net returns for this period'));
Object.assign(item,{available:.125,issued:2,credited:2,net:0});
const usage=data.consumable_usage.rows[0];
usage.average_net=5;
stock.categories=[{name:item.category,mixed_units:true,by_unit:[
  {unit:'units',available:2,issued:1,credited:0,net:1,unknown:{available:1}},
  {unit:'litres',available:null,issued:0,credited:0,net:0,unknown:{available:2}}
]}];
assert.ok(window.MMGConsumablesCatalogue.mount(host,stock,data,[]));
html=metricSection();
checkRows(html,[['Available stock','0.125'],['Quantity issued',2],['Net usage this shutdown',0],['Average usage per shutdown',5]]);
assert.deepEqual(fills(html),[['fl',2.5],['fl',40],['fl',0],['fl',100]]);
assert.ok(!html.includes('data-negative') && !html.includes('no-reading'));
const family=field('#cn-catalogue-list').innerHTML.split('<article')[0];
assert.ok(family.includes('units') && family.includes('litres'));
assert.deepEqual(fills(family),[['fl',100],['fl',50],['fl',50],['fl',0],['fl',0]]);
assert.ok(family.includes('1 product unknown') && family.includes('2 products unknown'));
assert.ok(!family.includes('previous-average') && !family.includes('Net usage this shutdown'));
assert.ok(family.includes('>Quantity issued<') && family.includes('>Net usage<'));
for (const [average, count, expected, widths] of [
  [0,1,0,[6.25,100,0,0]],
  [6,0,'—',[6.25,100,0]],
  [null,1,'—',[6.25,100,0]]
]) {
  usage.average_net=average;
  usage.net_shuts=count;
  assert.ok(window.MMGConsumablesCatalogue.mount(host,stock,data,[]));
  const section=metricSection();
  checkRows(section,[['Available stock','0.125'],['Quantity issued',2],['Net usage this shutdown',0],['Average usage per shutdown',expected]]);
  assert.deepEqual(fills(section).map(([,value])=>value),widths);
  assert.equal(section.includes('no-reading'),expected==='—');
}
Object.assign(data.clines[0],{min:6,max:7});
for (const [available, order] of [[2,5],[6,0],[8,0]]) {
  item.available=available;
  assert.ok(window.MMGConsumablesCatalogue.mount(host,stock,data,[]));
  const product=field('#cn-catalogue-list').innerHTML;
  assert.match(product,/data-planning="target"><dt>[^<]+<\/dt><dd>7<\/dd>/);
  const suggestion=product.match(/data-planning="order"><dt>[^<]+<\/dt><dd>(\d+)<\/dd>/);
  assert.equal(Number(suggestion[1]),order);
}
""")

    def test_stock_palette_keeps_each_measure_distinct_in_both_themes(self):
        palette = (Path(__file__).resolve().parents[1] / "stock_palette.css").read_text(encoding="utf-8")
        self.assertIn(palette.strip(), self.page)
        hue_ranges = {
            "fleet": (195, 235), "available": (75, 145), "issued": (5, 35),
            "returned": (155, 190), "peak": (245, 295), "net": (305, 350),
        }
        for theme in (":root", "html[data-theme=light]"):
            with self.subTest(theme=theme):
                rule = re.search(re.escape(theme) + r"\s*\{([^}]+)\}", palette)
                self.assertIsNotNone(rule)
                for measure, (low, high) in hue_ranges.items():
                    value = re.search(r"--stock-" + measure + r":\s*#([0-9a-fA-F]{6});", rule[1])
                    self.assertIsNotNone(value, measure)
                    rgb = [int(value[1][i:i + 2], 16) / 255 for i in (0, 2, 4)]
                    hue = colorsys.rgb_to_hls(*rgb)[0] * 360
                    self.assertTrue(low <= hue <= high, f"{measure}: {value[1]}")

    def test_main_report_routes_use_the_measured_series(self):
        for entry in [
            "companyBars($('#cos'),C,K.on)",
            "companyBars($('#oh-cos'),D.companies,K.on)",
            "kinds.slice(6).map(([k,t])=>toolHoldingRow(t,k))",
            "return toolHoldingRow(t,D.tools[k]?k:null,true)",
            "bars($('#cn-draws'),src[k](),{max:dr.units})",
        ]:
            with self.subTest(entry=entry):
                self.assertIn(entry, self.page)
