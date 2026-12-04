"""Cruces macro-finanzas (cruces.py y la tasa real de Fisher, Bloque 2.7 de la ronda Twitter). Sin red."""
import sys
import unittest
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import cruces as X  # noqa: E402
import fetchers  # noqa: E402


class TestInterpolar(unittest.TestCase):
    def test_lineal_sin_extrapolar(self):
        pts = [(20, 2.0), (60, 2.4), (200, 2.1)]
        self.assertAlmostEqual(X.interpolar(pts, 30), 2.1)
        self.assertAlmostEqual(X.interpolar(pts, 60), 2.4)
        self.assertIsNone(X.interpolar(pts, 10))
        self.assertIsNone(X.interpolar(pts, 365))
        self.assertIsNone(X.interpolar([], 30))


class TestArmar(unittest.TestCase):
    def test_breakeven_devaluacion_y_carry(self):
        filas = ([{"clase": "tasa_fija", "dias": d, "tem": 2.0, "ticker": f"F{d}"} for d in (20, 400)]
                 + [{"clase": "cer", "dias": d, "tem": 0.5} for d in (20, 400)]
                 + [{"clase": "dl", "dias": d, "tem": 0.2} for d in (20, 400)])
        fut = {"fecha": "2026-12-03", "filas": [{"contrato": "DLR122026", "dias": 27, "directa": 1.25},
                                                {"contrato": "DLR012027", "dias": 57, "directa": 3.35}]}
        hoy = pd.Timestamp("2026-12-04")
        m = hoy.to_period("M")
        inf = {m + i: 1.5 for i in range(12)}
        tc = {m + i: 1600 * 1.02 ** i for i in range(13)}
        p = X.armar({"fecha": "2026-12-04", "filas": filas, "rem_encuesta": "2026-10-30"}, fut, inf, tc, {},
                    ("10/2026", 2.3), hoy)
        uno = p["plazos"][0]
        self.assertAlmostEqual(uno["breakeven"], (1.02 / 1.005 - 1) * 100)
        self.assertAlmostEqual(uno["rem_inflacion"], 1.5)
        self.assertAlmostEqual(uno["dev_bonos"], (1.02 / 1.002 - 1) * 100)
        self.assertAlmostEqual(uno["rem_dev"], 2.0)
        self.assertAlmostEqual(p["plazos"][2]["rem_dev"], 2.0)           # 6 meses, promedio geométrico
        tf = (1.0125 ** (30 / 27) - 1) * 100
        c = p["carry"][0]
        self.assertAlmostEqual(c["tem_futuro"], tf)
        self.assertAlmostEqual(c["carry_mensual"], (1.02 / (1 + tf / 100) - 1) * 100)
        self.assertAlmostEqual(c["carry_total"], (1.02 ** (27 / 30) / 1.0125 - 1) * 100)
        self.assertEqual(p["poca_liquidez"], [])
        self.assertIn('id="cruces-dia"', X.html(p, "../serie/x/"))
        filas[0]["ops"] = 12
        q = X.armar({"fecha": "2026-12-04", "filas": filas, "min_ops": 50}, fut, inf, tc, {}, None, hoy)
        self.assertEqual(q["poca_liquidez"], ["F20"])
        self.assertIn("hoy: ", X.html(q))
        q2 = X.armar({"fecha": "2026-12-04", "hora": "12:00", "filas": filas, "min_ops": 50}, fut, inf, tc, {}, None, hoy)
        self.assertEqual(q2["poca_liquidez"], [])          # rueda en curso: no se marca
        self.assertIsNone(X.armar(None, None, {}, {}, {}, None, hoy))


class TestRem12m(unittest.TestCase):
    def test_proximos_12_meses(self):
        df = pd.DataFrame({"encuesta": ["2026-09-30", "2026-09-30", "2026-10-30"],
                           "variable": ["Precios minoristas (IPC nivel general; INDEC)"] * 3,
                           "referencia": ["var. % mensual", "var. % i.a.; sep-27", "var. % i.a.; oct-27"],
                           "periodo": ["2026-10-01", "Próx. 12 meses", "Próx. 12 meses"], "mediana": [1.8, 21.05, 21.8]})
        r = fetchers.rem_proximos_12m(df, "Precios minoristas (IPC nivel general; INDEC)")
        self.assertEqual(list(r["fecha"]), [pd.Timestamp("2026-09-30"), pd.Timestamp("2026-10-31")])
        self.assertEqual(list(r["valor"]), [21.05, 21.8])


if __name__ == "__main__":
    unittest.main()
