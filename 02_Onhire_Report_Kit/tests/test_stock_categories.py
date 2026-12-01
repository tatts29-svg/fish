import sys
import unittest
from pathlib import Path

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from stock_categories import OTHER_TOOL, OTHER_CONS, apply_demand_peaks, apply_pictures, build, consumables, identify_variants
from catalogue import CONS_OTHER
from tooling_activity import stock_summary
from variant_history import snapshot_key


class StockCategories(unittest.TestCase):
    def test_tool_card_peak_matches_variant_and_owner_and_keeps_actually_observed_zero(self):
        assets = [{"owner": "Coates"}, {"owner": "MMG"}]
        groups = [{"history_key": key, "assets": assets, "prior_peak": prior}
                  for key, prior in [("v:HARNESS", 8), ("v:BRUSH", None), ("v:ADAPTOR", 0)]]
        timed = dict(label="July", quality="recorded", variants={"v:HARNESS": {"peak": 7}},
                     variant_owners={"v:HARNESS": {"coates": {"peak": 5}, "mmg": {"peak": 2}}})
        wrong = dict(timed, label="Draft", quality="partial", variants={"v:BRUSH": {"peak": 30}})
        apply_demand_peaks(dict(variants=groups, average_on_hire={"current": wrong, "previous": [timed, wrong]}))
        harness, brush, adaptor = [group["demand_peak"] for group in groups]
        self.assertEqual(harness["all"], {"count": 8, "basis": "Matched tool description", "scope": "Previous shutdowns"})
        self.assertEqual({owner: row["count"] for owner, row in harness["owners"].items()}, {"Coates": 5, "MMG": 2})
        self.assertEqual(harness["owners"]["Coates"]["scope"], "July")
        self.assertNotIn("all", brush)
        self.assertEqual(adaptor["all"]["count"], 0)
        self.assertFalse(adaptor["owners"])

    def test_mixed_ownership_and_conflicting_descriptions_preserve_inventory(self):
        rows=[
            ('A','V1','Coates','EXHAUST FAN - ELECTRIC 300MM', 'Available for Hire',1),
            ('B','V1','MMG','EXHAUST FAN - ELECTRIC 300MM','On Hire',1),
            ('C','V2','Coates','MOTOROLA RADIO','Tagged Out',2),
            ('D','V2','Coates','WELDER MIG','On Hire',3),
            ('E','','MMG','NEW UNCLASSIFIED KIT','On Hire',None)]
        raw, groups, assets = [], {}, []
        for item,code,owner,desc,status,pic in rows:
            r=dict(ITEM_NUMBER=item,PRODUCT_VARIANT=code,OWNER=owner,ITEM_DESCRIPTION=desc,picture=pic)
            raw.append(r)
            g=groups.setdefault(snapshot_key(r),dict(variant=code,history_key=snapshot_key(r),assets=[]))
            g['assets'].append(dict(id=item,owner=owner,status=status,on=status=='On Hire',used=None))
            assets.append(dict(i=item,dk=desc))
        identify_variants(groups.values(),raw,lambda row:row['picture'])
        inputs={k:stock_summary(v['assets'],False) for k,v in groups.items()}
        util=dict(asat='2026-11-29T00:48',variants=list(groups.values()),insights=dict(variants=inputs,total={'used':None}))
        data=dict(utilisation=util,assets=assets,tools={'WELDER MIG':{'pic':3}},clines=[],
                  consumable_usage=dict(as_at='2026-11-29',rows=[]))
        result=build(data)['tooling'];apply_pictures(data)
        self.assertEqual(result['total']['fleet'],5);self.assertEqual(result['total']['variants'],3)
        self.assertEqual(result['total']['coded_variants'],2);self.assertEqual(result['total']['on'],3)
        self.assertEqual(result['total']['available'],1);self.assertEqual(result['total']['other'],1)
        self.assertIsNone(result['total']['used'])
        self.assertEqual(result['total']['owners']['Coates']['variants'],2)
        self.assertEqual(result['total']['owners']['MMG']['variants'],2)
        self.assertEqual({c['name']:c['fleet'] for c in result['categories']},{'Ventilation and extraction':2,OTHER_TOOL:3})
        self.assertEqual(groups['v:V1']['pic'],1);self.assertIsNone(groups['v:V2']['pic'])

    def test_curated_photo_used_only_for_exclusive_description(self):
        groups=[dict(history_key=k,assets=[dict(id=i)]) for k,i in [('v:AA','a'),('v:BB','b'),('v:CC','c')]]
        data=dict(utilisation=dict(variants=groups),assets=[dict(i='a',dk='Battery'),dict(i='b',dk='Battery'),dict(i='c',dk='Brush')],
                  tools={'Battery':{'pic':1},'Brush':{'pic':0}})
        apply_pictures(data)
        self.assertEqual([g['pic'] for g in groups],[None,None,0])

    def test_distinct_skus_and_locations_unclassified_and_unrecorded_quantity(self):
        def stocked(sku, name): return dict(sku=sku,name=name,type=CONS_OTHER,have=42)
        shelf=[stocked('A','Tag - Safety'),stocked('A','Tag - Safety'),stocked('B','Tag - Safety'),
               stocked('','Unknown widget'),stocked('','Unknown widget')]
        def usage(sku,name,available,issued,credit):
            return dict(sku=sku,name=name,unit='',available_for_mmg=available,issued=issued,credited=credit,net=issued-credit)
        sales=dict(as_at='2026-11-29',rows=[usage('A','TAG,SAFETY',8,5,1),usage('B','TAG,SAFETY',0,0,0),
                                           usage('C','NUTSETTER,MAGNETIC',None,6,0)])
        result=consumables(shelf,sales)
        total=result['total'];self.assertEqual((total['lines'],total['products'],total['skus'],total['uncoded']),(5,5,3,2))
        self.assertEqual((total['available'],total['issued'],total['credited'],total['net']),(8,11,1,10))
        self.assertEqual(total['unknown'],{'available':3,'issued':2,'credited':2,'net':2})
        products={r['sku']:r for r in result['products'] if r['sku']}
        self.assertEqual(products['A']['lines'],[0,1]);self.assertEqual(products['B']['lines'],[2])
        self.assertEqual(products['C']['usage_index'],2);self.assertEqual(products['C']['lines'],[])
        other=next(row for row in result['categories'] if row['name']==OTHER_CONS)
        self.assertIsNone(other['available']);self.assertEqual(other['uncoded'],2)
        self.assertEqual(products['B']['available'],0)

    def test_mixed_units_keep_only_compatible_subtotals_and_no_fake_count(self):
        usage={'as_at':'2026-11-29','rows':[
            dict(sku=str(i),name='GLOVES',unit=u,available_for_mmg=n,issued=n,credited=0,net=n)
            for i,(u,n) in enumerate([('pair',3),('box',2),('',4)])]}
        total=consumables([],usage)['total']
        self.assertTrue(total['mixed_units']);self.assertIsNone(total['available'])
        self.assertEqual({r['unit']:r['available'] for r in total['by_unit']},{'pair':3,'box':2,'':4})
