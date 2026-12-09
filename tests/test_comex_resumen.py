"""Ronda post-Twitter, Bloque 10d.6: resumen del comercio exterior (comex_resumen.py). Sin red."""
import sys
import unittest
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import comex_resumen as C  # noqa: E402


def historico(meses=("2025-01", "2025-02", "2026-01", "2026-02"), sin=None):
    filas = []
    for m in meses:
        k = 2 if m.startswith("2026") else 1
        vals = {n: 10.0 * k for n in C.RUBROS} | {n: 5.0 * k for n in C.USOS}
        vals["Exportaciones totales"] = sum(vals[n] for n in C.RUBROS)
        vals["Importaciones totales"] = sum(vals[n] for n in C.USOS)
        vals["Saldo comercial"] = vals["Exportaciones totales"] - vals["Importaciones totales"]
        vals["Productos primarios"] *= 2 if k == 2 else 1   # para que el orden por monto se note
        for n, v in vals.items():
            if n != sin:
                filas.append({"fecha": f"{m}-01", "indicador": n, "valor": v})
    return pd.DataFrame(filas)


class TestComex(unittest.TestCase):
    def test_mes_y_acumulado(self):
        p = C.armar(historico())
        self.assertEqual(p["periodo"], "2026-02")
        expo = p["mes"]["totales"][0]
        self.assertEqual(expo["monto"], 80.0)
        self.assertAlmostEqual(expo["ia"], 100.0)
        self.assertEqual(p["mes"]["totales"][2]["dif"], 5.0)          # saldo 10 vs. 5 un año antes
        self.assertEqual(p["mes"]["rubros"][0]["nombre"], "Productos primarios")   # ordenado por monto
        self.assertAlmostEqual(sum(r["pct"] for r in p["mes"]["usos"]), 100.0)
        self.assertEqual(p["acum"]["totales"][1]["monto"], 140.0)    # ene + feb 2026
        self.assertAlmostEqual(p["acum"]["totales"][1]["ia"], 100.0)

    def test_falta_una_serie(self):
        self.assertIsNone(C.armar(historico(sin="Bienes de consumo")))

    def test_html(self):
        h = C.html(C.armar(historico()), {"Exportaciones totales": "../serie/exportaciones-totales/"})
        self.assertIn('id="comex-resumen"', h)
        self.assertIn("Acumulado ene-feb-26", h)
        self.assertIn('href="../serie/exportaciones-totales/"', h)
        self.assertIn('data-en="Year to date (Jan-Feb-26)"', h)
        self.assertIn("no disponible", C.html(None))


if __name__ == "__main__":
    unittest.main()
