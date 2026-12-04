"""Futuros de dólar de A3 (futuros.py, Bloque 2.4 de la ronda Twitter). Sin red: fixture real del 03/12/2026."""
import json
import sys
import unittest
from datetime import date
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import futuros as F  # noqa: E402

FIX = json.loads((Path(__file__).resolve().parent / "fixtures" / "a3_dlr_2026-12-03.json").read_text(encoding="utf-8"))


def _get(url, params):
    return FIX["cierres"] if url == F.URL_CIERRES else FIX["spots"]


class TestVencimiento(unittest.TestCase):
    def test_ultimo_habil_sin_31_12(self):
        self.assertEqual(F.vencimiento(2026, 12, set()), date(2026, 12, 30))      # 31/12: sin rueda ni A3500
        self.assertEqual(F.vencimiento(2027, 1, set()), date(2027, 1, 29))        # 31/01 domingo, 30 sábado
        self.assertEqual(F.vencimiento(2027, 4, {date(2027, 4, 30)}), date(2027, 4, 29))

    def test_mes_de(self):
        self.assertEqual(F.mes_de("DLR122026"), (2026, 12))
        self.assertIsNone(F.mes_de("DLR/PF0"))


class TestArmar(unittest.TestCase):
    def setUp(self):
        self.datos = F.bajar(_get, date(2026, 12, 4))
        idx = pd.bdate_range("2026-10-01", "2026-12-03")
        self.a3500 = pd.Series([1500.0 if d.month == 10 else 1600.0 for d in idx], index=idx)

    def test_bajar(self):
        self.assertEqual(self.datos["fecha"], "2026-12-03")
        self.assertEqual(self.datos["spots"]["BCRA"], 1618.8328)

    def test_tasas_y_verificacion_contra_a3(self):
        p = F.armar(self.datos, set(), self.a3500, None)
        f = {x["contrato"]: x for x in p["filas"]}
        dic = f["DLR122026"]
        self.assertEqual((dic["vencimiento"], dic["dias"]), ("2026-12-30", 27))
        d = 1639.0 / 1618.8328 - 1
        self.assertAlmostEqual(dic["directa"], d * 100)
        self.assertAlmostEqual(dic["tna"], d * 365 / 27 * 100)
        self.assertAlmostEqual(dic["tem"], ((1 + d) ** (30 / 27) - 1) * 100)
        # con el spot de A3 la misma fórmula reproduce su impliedRate: confirma días y vencimientos
        self.assertLess(p["verif_max"], F.TOLERANCIA_A3)
        self.assertEqual([x["contrato"] for x in p["filas"]][:2], ["DLR122026", "DLR012027"])

    def test_tramos_vs_rem(self):
        rem = pd.DataFrame({"encuesta": pd.Timestamp("2026-10-30"), "variable": F.VARIABLE_REM_TC, "referencia": "$/USD",
                            "periodo": ["2026-12-01", "2027-01-01"], "valor": [1620.0, 1650.0]})
        p = F.armar(self.datos, set(), self.a3500, rem)
        t = {x["mes"]: x for x in p["tramos"]}
        self.assertAlmostEqual(t["2026-12"]["futuros"], ((1639.0 / 1618.8328) ** (30 / 27) - 1) * 100)
        self.assertAlmostEqual(t["2027-01"]["futuros"], ((1673.0 / 1639.0) ** (30 / 30) - 1) * 100)
        self.assertAlmostEqual(t["2026-12"]["rem"], (1620 / 1600 - 1) * 100)   # noviembre cerrado: promedio observado
        self.assertAlmostEqual(t["2027-01"]["rem"], (1650 / 1620 - 1) * 100)
        self.assertIsNone(t["2027-03"]["rem"])
        self.assertEqual(p["rem_encuesta"], "2026-10-30")

    def test_promedios_sin_mes_en_curso(self):
        pr = F.promedios_a3500(self.a3500)
        self.assertEqual(pr[pd.Period("2026-10", "M")], 1500.0)
        self.assertNotIn(pd.Period("2026-12", "M"), pr)

    def test_html(self):
        h = F.html(F.armar(self.datos, set(), self.a3500, None))
        self.assertIn('id="futuros-a3"', h)
        self.assertIn("DLR122026", h)
        self.assertIn("no disponibles", F.html(None))


if __name__ == "__main__":
    unittest.main()
