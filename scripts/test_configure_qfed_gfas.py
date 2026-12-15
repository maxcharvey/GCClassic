import re
import unittest

from configure_qfed_gfas import NATIVE, render, source_columns


HEADER = """    --> QFED2                  : true
    --> QFED2_GFAS_PROFILE     : true
### END SECTION EXTENSION SWITCHES ###
(((QFED2
(((.not.QFED2_GFAS_PROFILE
0 QFED_CO_PBL $ROOT/QFED/v2018-07/$YYYY/$MM/qfed2.emis_co.006.$YYYY$MM$DD.nc4 biomass 2000-2022/1-12/1-31/0/+12hour EFY xyL=1:PBL kg/m2/s CO 54/75/311 5 2
0 QFED_PFE_PBL - - - - - - pFe 66/75/311 5 2
0 QFED_CO_FT $ROOT/QFED/v2018-07/$YYYY/$MM/qfed2.emis_co.006.$YYYY$MM$DD.nc4 biomass 2000-2022/1-12/1-31/0/+12hour EFY xyL=PBL:5500m kg/m2/s CO 54/75/312 5 2
0 QFED_SOAP_PBL 0 - 2000-2100/1-12/1-31/0 C xy kg/m2/s SOAP - 5 2
0 QFED_SOAP_FT 0 - 2000-2100/1-12/1-31/0 C xy kg/m2/s SOAP - 5 2
))).not.QFED2_GFAS_PROFILE
)))QFED2
311 QFED_PBL_FRAC 0.65 - - - xy 1 1
312 QFED_FT_FRAC 0.35 - - - xy 1 1
"""
IMPORTS = """PrimaryExports%%
QFED_CO_PBL kg/m2/s N Y native CO
FINNV25_INJECT_CO kg/m2/s N Y wrong CO
FINNV25_GFAS_REFERENCE kg/m2/s N Y duplicate
%%
FINNV25_GFAS_REFERENCE kg/m2/s N Y duplicate
"""


class ConfigureQfedGfas(unittest.TestCase):
    def test_combines_only_complementary_rows(self):
        rows = {row[8]: row for row in source_columns(HEADER)}
        self.assertEqual(rows["CO"][9], "54/75")
        self.assertEqual(rows["pFe"][9], "66/75/311")
        self.assertEqual(rows["pFe"][2], rows["CO"][2])
        self.assertEqual(rows["SOAP"][2:7], ["0", "-", "2000-2100/1-12/1-31/0", "C", "xy"])

    def test_refuses_incompatible_pairs(self):
        with self.assertRaisesRegex(ValueError, "Incompatible QFED placement pair"):
            source_columns(HEADER.replace("54/75/312", "75/312"))

    def test_profiles_are_exclusive_and_imports_unique(self):
        hemco, imports = render(HEADER, IMPORTS)
        self.assertEqual(NATIVE.search(hemco)[0], NATIVE.search(HEADER)[0])
        self.assertEqual(render(hemco, imports), (hemco, imports))
        self.assertIn("FINNv25_profile_fallback : surface", hemco)
        self.assertIn("QFED_CO_PBL kg/m2/s N Y native CO", imports)
        self.assertEqual(len(re.findall(r"^FINNV25_INJECT_CO ", imports, re.M)), 1)
        self.assertEqual(len(re.findall(r"^FINNV25_GFAS_REFERENCE ", imports, re.M)), 1)
        self.assertNotIn("FINNV25_INJECT_SOAP", imports)
        self.assertIn("biomass ./HcoDir/QFED/", imports)


if __name__ == "__main__":
    unittest.main()
