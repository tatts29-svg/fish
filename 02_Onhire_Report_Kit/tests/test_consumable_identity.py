import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from consumable_usage import description_matches, product_description


def product(code, name, barcode="", unit=""):
    return {"sku": code, "name": name, "product_barcode": barcode, "unit": unit}


class ConsumableIdentity(unittest.TestCase):
    def test_unique_names_and_barcode_with_site_tags(self):
        today = [product("new", "Visor,Faceshield,Clear.MMG", "10097538MMG")]
        old = [product("historic", "MMG VISOR, FACESHIELD, CLR", "10097538"),
               product("other", "VISOR,FACESHIELD,INDUST,CLR,230X400MM")]
        alias = description_matches(today, old, {row["sku"] for row in old})["new"]
        self.assertEqual(alias, {"match_method":"barcode", "source_sku":"historic", "source_name": old[0]["name"]})
        old[0]["product_barcode"] = "MMG117"
        self.assertEqual(description_matches(today, old, {"historic","other"})["new"]["match_method"], "description")
        for a,b in [("2XLMMG2025","2XL"), ("252,SIKA 2MMG2025", "252, SIKA 2024MMG")]:
            self.assertEqual(product_description(a), product_description(b))

    def test_conflicting_ambiguous_or_already_counted_stock(self):
        current = [product("new", "A,1.5MM", "2025MMG10000001")]
        old = product("old", "MMG A, 1.5MM", "10000001")
        self.assertFalse(description_matches(current, [old], {"new","old"}))
        self.assertFalse(description_matches(current, [old,{**old, "sku":"other"}], {"old","other"}))
        self.assertFalse(description_matches(current+[dict(current[0], sku="b")], [old], {"old"}))
        self.assertFalse(description_matches(current+[product("old","Different")], [old], {"old"}))
        for extra in [{"product_barcode":"10000099"}, {"unit":"box"}, {"name":"A,15MM"}, {"name":"A,1.5MM BOX/10"}]:
            self.assertFalse(description_matches(current, [{**old, **extra}], {"old"}))
        self.assertNotEqual(product_description(".5mm"), product_description("5mm"))

    def test_equivalent_complete_specs_preserve_material_model_size_pack_and_tpi(self):
        now = product("new","BRUSH,WIRE,4 ROW,SS,WOODEN HNDL")
        old = product("old","Brush, stainless steel, wire, wooden handle, 4 rows")
        self.assertEqual(description_matches([now],[old],{"old"})["new"]["match_method"],"equivalent")
        for name in ("BRUSH,WIRE,4 ROW,WELD", "BRUSH,WIRE,ROT,TWIST KNOT,100X14MM", "BRUSH,WIRE,3 ROW,SS,WOODEN HNDL",
                     "BRUSH,WIRE,4 ROW,SS,WOODEN HNDL,PK/2", "BRUSH,WIRE,4 ROW,MS,WOODEN HNDL"):
            self.assertFalse(description_matches([now], [product("old", name)], {"old"}))
        self.assertFalse(description_matches([now,dict(now,sku="second")],[old],{"old"}))
        self.assertFalse(description_matches([now],[old,dict(old,sku="duplicate")],{"old","duplicate"}))
        self.assertFalse(description_matches([product("new","BLADE,18 TPI")],[product("old","BLADE,24 TPI")],{"old"}))
        self.assertFalse(description_matches([product("new","BUSH,8MM,6MM")],[product("old","BUSH,6MM,8MM")],{"old"}))

    def test_reviewed_changed_description_requires_unique_full_material_number(self):
        short = "MMG GUMBOOTS,PVC,SZ 6"
        new = product("new","GUMBOOTS,PVC STYLE 024,SZ 6,BLUNDSTONE MMG2025","2025MMG10097478")
        old = product("old",short,"10097478MMG")
        self.assertEqual(description_matches([new],[old],{"old"})["new"]["match_method"],"barcode")
        for candidate in (dict(old,name=short.replace("6","7")),dict(old,product_barcode="10097477"),
                          dict(old,unit="pair"),dict(old,product_barcode="MMG010"),dict(old,name=short+",BOX/6")):
            self.assertFalse(description_matches([new],[candidate],{"old"}))
        self.assertFalse(description_matches([new,dict(new,sku="duplicate")],[old],{"old"}))
