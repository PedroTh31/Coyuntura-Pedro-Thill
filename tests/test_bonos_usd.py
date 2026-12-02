"""Bonos en dólares (bonos_usd.py, Bloque 2.2 de la ronda Twitter). Sin red."""
import sys
import unittest
from pathlib import Path

import pandas as pd
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import bonos_usd as B  # noqa: E402

CFG = yaml.safe_load((Path(__file__).resolve().parent.parent / "indicadores.yaml").read_text(encoding="utf-8"))


def _ff(pagos):
    return {"detalle": [{"fechaPago": f + "T00:00:00", "cashFlow": cf} for f, cf in pagos]}


class TestFlujosOficiales(unittest.TestCase):
    def test_ao_del_yaml(self):
        of = B.cargar_oficiales()
        self.assertEqual(sorted(of), ["AO27", "AO28", "AO29"])
        for t, c in of.items():
            fl = B.flujos_oficiales(c)
            self.assertEqual(fl[-1][0], pd.Timestamp(c["vencimiento"]), t)
            self.assertTrue(c["fuente"].startswith("https://www.argentina.gob.ar/noticias/"), t)
            # Cupón mensual de un 6% anual 30/360: 0,5 por mes completo; el último incluye la amortización.
            self.assertAlmostEqual(fl[-1][1] - 100, 0.5 * B._dias_30e_360(fl[-2][0], fl[-1][0]) / 30, places=6)

    def test_primer_cupon_desde_la_emision(self):
        fl = B.flujos_oficiales(B.cargar_oficiales()["AO27"])
        self.assertAlmostEqual(fl[0][1], 6 * 33 / 360)   # 27/02 -> 31/03 = 33 días 30E/360

    def test_condiciones_no_soportadas(self):
        with self.assertRaises(ValueError):
            B.flujos_oficiales({"amortizacion": "cuotas", "base": "30/360"})
        with self.assertRaises(ValueError):
            B.flujos_oficiales({"amortizacion": "integra_al_vencimiento", "base": "30/360", "emision": "2026-01-01",
                                "vencimiento": "2027-01-01", "tna": 6, "fechas_interes": ["2026-07-01"]})


class TestMetricas(unittest.TestCase):
    liq = pd.Timestamp("2026-01-01")
    fl = [(pd.Timestamp("2027-01-01"), 105.0)]

    def test_cupon_cero_a_un_anio(self):
        m = B.metricas(100.0, self.liq, self.fl)
        self.assertAlmostEqual(m["tir"], 5.0, places=3)
        self.assertAlmostEqual(m["md"], 1 / 1.025, places=3)       # Macaulay / (1 + TIR/2), convención del MAE
        self.assertAlmostEqual(m["cvx"], 2 / 1.05 ** 2, places=3)  # t·(t+1)/(1+y)^2 con t = 1

    def test_sin_precio(self):
        self.assertIsNone(B.metricas(None, self.liq, self.fl))
        self.assertIsNone(B.metricas(0, self.liq, self.fl))

    def test_nelson_siegel(self):
        self.assertIsNone(B.nelson_siegel([1, 2, 3], [10, 11, 12]))
        md = [0.5, 1, 2, 3, 5, 7]
        c = B.nelson_siegel(md, [8, 9, 10, 10.5, 11, 11.2])
        self.assertEqual(len(c["x"]), 40)
        self.assertLess(c["rmse"], 0.3)
        self.assertAlmostEqual(c["x"][0], 0.5)


class TestPanel(unittest.TestCase):
    def setUp(self):
        self.universo = [{"ticker": "AL30", "familia": "Bonares", "ley": "ARG", "par": "2030"},
                         {"ticker": "GD30", "familia": "Globales", "ley": "NY", "par": "2030"},
                         {"ticker": "BPOA7", "familia": "Bopreales", "simbolo": "BPA7"},
                         {"ticker": "XX99", "familia": "Globales", "ley": "NY"}]
        flujos = {"AL30": _ff([("2027-07-09", 60), ("2028-07-09", 60)]),
                  "GD30": _ff([("2027-07-09", 60), ("2028-07-09", 60)]),
                  "BPOA7": _ff([("2027-04-30", 52.5), ("2027-10-30", 51.25)])}
        self.vivo = {"AL30D": {"c": 100, "pct_change": 1}, "GD30D": {"c": 102, "pct_change": -0.5},
                     "GD30C": {"c": 101}, "AL30": {"c": 168000}, "BPA7D": {"c": 103}, "XX99D": {"c": 50}}
        self.panel = B.armar(self.universo, self.vivo, pd.Timestamp("2026-12-01"), set(), 1680.0, flujos.get, {},
                             {"AL30": 100.5, "GD30": 105.0})

    def test_filas_y_faltantes(self):
        p = self.panel
        self.assertEqual([f["ticker"] for f in p["filas"]], ["AL30", "GD30", "BPOA7"])
        self.assertEqual(p["faltan"], [{"ticker": "XX99", "motivo": "sin flujo de fondos"}])
        self.assertEqual(p["liquidacion"], "2026-12-02")
        al30 = p["filas"][0]
        self.assertIsNone(al30["ccl"])
        self.assertAlmostEqual(al30["ars"]["tir"], B.metricas(100, pd.Timestamp("2026-12-02"),
                                                              [(pd.Timestamp("2027-07-09"), 60),
                                                               (pd.Timestamp("2028-07-09"), 60)])["tir"], places=3)

    def test_cruce_byma(self):
        self.assertEqual([c["ticker"] for c in self.panel["cruces"]], ["GD30"])   # 102 vs 105: > 1%

    def test_spread_y_tramos(self):
        sp = self.panel["spreads"]["mep"]
        self.assertEqual(len(sp), 1)
        a, g = self.panel["filas"][0]["mep"]["tir"], self.panel["filas"][1]["mep"]["tir"]
        self.assertAlmostEqual(sp[0]["pb"], round((a - g) * 100, 1))
        bop = next(t for t in self.panel["tramos"]["mep"] if t["familia"] == "Bopreales")
        self.assertEqual(bop["corte"], 1.5)
        self.assertIsNone(bop["largo"])

    def test_html(self):
        h = B.html(self.panel)
        self.assertIn('data-en="Close of 01/12/2026"', h)
        self.assertIn("data-en-html=", h)
        self.assertIn("GD30", h)
        h2 = B.html(dict(self.panel, hora="12:30"))
        self.assertIn("rueda en curso", h2)
        self.assertIn("no disponible", B.html(None))


class TestUniverso(unittest.TestCase):
    def test_yaml(self):
        u = CFG["bonos_usd"]
        ts = [b["ticker"] for b in u]
        self.assertEqual(len(ts), len(set(ts)))
        for no in ("AN29", "BPOA8", "BPOB8"):     # NO VERIFICADOS
            self.assertNotIn(no, ts)
        pares = {}
        for b in u:
            if b.get("par"):
                pares.setdefault(b["par"], set()).add(b["ley"])
        self.assertTrue(all(v == {"ARG", "NY"} for v in pares.values()), pares)


if __name__ == "__main__":
    unittest.main()
