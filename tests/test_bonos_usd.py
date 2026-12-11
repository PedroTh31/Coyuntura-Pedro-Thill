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
        self.assertEqual(sorted(of), ["AN29", "AO27", "AO28", "AO29", "BPOA8", "BPOB8"])
        for t, c in of.items():
            fl = B.flujos_oficiales(c)
            self.assertEqual(fl[-1][0], pd.Timestamp(c["vencimiento"]), t)
            oficiales = ("https://www.argentina.gob.ar/noticias/", "https://www.boletinoficial.gob.ar/",
                         "https://www.bcra.gob.ar/")
            self.assertTrue(c["fuente"].startswith(oficiales), t)
            # Último cupón = TNA × días 30E/360 / 360; el último pago incluye la amortización.
            self.assertAlmostEqual(fl[-1][1] - 100, c["tna"] * B._dias_30e_360(fl[-2][0], fl[-1][0]) / 360, places=6)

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
    def test_flujos_nuevos(self):
        of = B.cargar_oficiales()
        an = B.flujos_oficiales(of["AN29"])
        self.assertAlmostEqual(an[0][1], 6.5 * 168 / 360)      # período irregular 12/12/2025 -> 30/05/2026
        self.assertEqual([round(c, 4) for _, c in an[1:-1]], [3.25] * 6)
        self.assertAlmostEqual(an[-1][1], 103.25)
        bp = B.flujos_oficiales(of["BPOB8"])
        self.assertAlmostEqual(bp[0][1], 3.0 * 126 / 360)      # 24/06/2025 -> 31/10/2025
        self.assertAlmostEqual(bp[-1][1], 101.5)

    def test_yaml(self):
        u = CFG["bonos_usd"]
        ts = [b["ticker"] for b in u]
        self.assertEqual(len(ts), len(set(ts)))
        oficiales = B.cargar_oficiales()
        for t in ("AN29", "BPOA8", "BPOB8"):     # 11/12/2026: con flujo oficial (Res. Conj. 62/2025, Com. "B" 13014)
            self.assertIn(t, ts)
            self.assertIn(t, oficiales)
        pares = {}
        for b in u:
            if b.get("par"):
                pares.setdefault(b["par"], set()).add(b["ley"])
        self.assertTrue(all(v == {"ARG", "NY"} for v in pares.values()), pares)


FIX = Path(__file__).resolve().parent / "fixtures" / "mae_flujos_soberanos.json"


class TestCondiciones2020(unittest.TestCase):
    """Flujo reconstruido desde el Decreto 676/2020 contra el flujo del MAE guardado el 02/12/2026 (pagos futuros)."""

    def test_coincide_con_el_mae(self):
        import json
        mae = json.loads(FIX.read_text(encoding="utf-8"))
        c20 = B.cargar_condiciones_2020()
        self.assertEqual(sorted(c20), sorted(["AL29", "AL30", "AL35", "AE38", "AL41",
                                              "GD29", "GD30", "GD35", "GD38", "GD41", "GD46"]))
        for t in c20:
            self.assertEqual(B.diferencias_mae(B.flujos_2020(c20[t]), mae[t], pd.Timestamp("2026-12-02")), [], t)

    def test_pagos_pasados_del_gd30(self):
        fl = dict(B.flujos_2020(B.cargar_condiciones_2020()["GD30"]))
        self.assertAlmostEqual(fl[pd.Timestamp("2021-07-09")], 0.125 * 305 / 360)     # desde la emisión, 4/9/2020
        self.assertAlmostEqual(fl[pd.Timestamp("2022-01-09")], 0.25)
        self.assertAlmostEqual(fl[pd.Timestamp("2024-07-09")], 4 + 0.375)            # primera cuota, 4%
        self.assertAlmostEqual(fl[pd.Timestamp("2025-01-09")], 8 + 96 * 0.0075 / 2)  # saldo 96 al 0,75%
        self.assertAlmostEqual(sum(1 for _ in fl), 19)

    def test_fuente_oficial(self):
        for t, c in B.cargar_condiciones_2020().items():
            self.assertTrue(c["fuente"].startswith("https://www.argentina.gob.ar/normativa/341150_"), t)


class TestHistoria(unittest.TestCase):
    """data912 no ajusta los cierres: el precio cae el día hábil anterior al pago, cuando T+1 deja de incluirlo."""

    def test_sin_salto_en_el_pago(self):
        fl = B.flujos_2020(B.cargar_condiciones_2020()["GD30"])
        # Cierres reales de GD30D en data912 alrededor del pago del 09/07/2026 (feriado; se paga el 10/07).
        precios = pd.DataFrame({"fecha": pd.to_datetime(["2026-07-06", "2026-07-07", "2026-07-08", "2026-07-10"]),
                                "precio": [66.19, 66.12, 57.43, 57.90]})
        h = B.historia(precios, fl, {pd.Timestamp("2026-07-09").date()}, pd.Timestamp("2021-09-01"),
                       pd.Timestamp("2026-07-10"))
        self.assertEqual(len(h), 4)
        self.assertLess(h["tir"].diff().abs().max(), 1.0)

    def test_fuera_de_rango_y_fin_de_semana(self):
        fl = B.flujos_2020(B.cargar_condiciones_2020()["GD30"])
        precios = pd.DataFrame({"fecha": pd.to_datetime(["2026-07-11", "2026-07-13", "2026-07-14"]),
                                "precio": [57.9, 0, None]})
        self.assertTrue(B.historia(precios, fl, set(), pd.Timestamp("2021-09-01"), pd.Timestamp("2026-08-01")).empty)


if __name__ == "__main__":
    unittest.main()
