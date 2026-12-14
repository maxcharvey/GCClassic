import unittest

from configure_gfed_gfas import configure


HEMCO = """    --> QFED2 : false
111     GFED : on   CO
112     GFAS : off  CO
165     FINNv25_Inject : off CO
(((GFED4
111 GFED_TEMP input.nc DM_TEMP 2010-2023/1-12/1/0 RF xy kgDM/m2/s * - 1 1
)))GFED4
"""


class GFEDGFASSetupTest(unittest.TestCase):
    def test_classic_and_gchp(self):
        for extdata in (None, "PrimaryExports%%\n# Existing MAPL exports\n%%\nDerivedExports%%\n%%\n"):
            with self.subTest(extdata=extdata):
                result = configure(HEMCO, extdata)
                self.assertEqual(result, configure(*result))
                self.assertIn("GFED_GFAS_PROFILE : true", result[0])
                self.assertIn("111 GFED_GFAS_REFERENCE", result[0])
                self.assertIn("112     GFAS : off", result[0])
                if extdata is not None:
                    self.assertLess(result[1].index("GFED_GFAS_REFERENCE kg/m2/s"),
                                    result[1].index("\n%%"))

    def test_refuse_multiple_inventories_and_fixed_injection(self):
        for conflicting in (
            HEMCO.replace("QFED2 : false", "QFED2 : true"),
            HEMCO.replace("GFAS : off", "GFAS : on"),
            HEMCO + "    --> GFED_vertical_injection_fraction : 0.35\n",
        ):
            with self.subTest(conflicting=conflicting), self.assertRaises(ValueError):
                configure(conflicting, None)
