"""Panel líder de acciones (acciones.py, Bloque 2.5 de la ronda Twitter). Sin red."""
import json
import sys
import tempfile
import unittest
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import acciones as A  # noqa: E402


def _hist(precios):
    return [{"date": d, "c": c} for d, c in precios]


class TestUniverso(unittest.TestCase):
    def test_byma_y_cache(self):
        with tempfile.TemporaryDirectory() as t:
            cache = Path(t) / "panel_lider.json"
            datos = [{"symbol": "GGAL", "settlementType": "2", "closingPrice": 0, "previousClosingPrice": 4612.5},
                     {"symbol": "GGAL", "settlementType": "1", "closingPrice": 0, "previousClosingPrice": 4590},
                     {"symbol": "ALUA", "settlementType": "2", "closingPrice": 856, "previousClosingPrice": 852}]
            u = A.universo(datos, "2026-12-04", cache)
            self.assertEqual(u["simbolos"], ["ALUA", "GGAL"])
            self.assertEqual(u["byma"]["GGAL"], [4612.5])          # sólo 24 hs, sin ceros
            self.assertEqual(json.loads(cache.read_text(encoding="utf-8"))["simbolos"], ["ALUA", "GGAL"])
            v = A.universo([], "2026-12-05", cache)                   # BYMA vacío: último universo válido
            self.assertEqual((v["fuente"], v["fecha"]), ("cache", "2026-12-04"))
            self.assertIsNone(A.universo([], "2026-12-05", Path(t) / "no.json"))

    def test_cruce(self):
        self.assertAlmostEqual(A.cruzar_byma(4625, [4612.5]), (4625 / 4612.5 - 1) * 100)
        self.assertIsNone(A.cruzar_byma(4625, []))


class TestCalculo(unittest.TestCase):
    def setUp(self):
        dias = pd.bdate_range("2025-12-29", "2026-12-03")
        self.hist = _hist([(d.strftime("%Y-%m-%d"), 100.0 + i) for i, d in enumerate(dias)])
        self.s = A.serie_de(self.hist)
        self.fx = {"mep": pd.Series(1000.0, index=dias), "ccl": pd.Series(2000.0, index=dias[:-1])}

    def test_variaciones(self):
        f = A.fila("X", self.s, self.fx)
        u = float(self.s.iloc[-1])
        self.assertAlmostEqual(f["var"]["ars"]["d"], (u / (u - 1) - 1) * 100)
        self.assertAlmostEqual(f["var"]["ars"]["s"], (u / (u - 5) - 1) * 100)
        base_m = float(self.s[self.s.index <= pd.Timestamp("2026-11-03")].iloc[-1])
        self.assertAlmostEqual(f["var"]["ars"]["m"], (u / base_m - 1) * 100)
        self.assertAlmostEqual(f["var"]["ars"]["a"], (u / 102.0 - 1) * 100)   # cierre del 31/12/2025 (29/12 = 100)
        self.assertAlmostEqual(f["precio"]["mep"], u / 1000)
        self.assertAlmostEqual(f["precio"]["ccl"], u / 2000)               # sin dato del día: el anterior

    def test_salto_sin_ajustar(self):
        # YPFD el 03/08/2026: 83.000 -> 8.105 en los cierres de data912 (posible desdoblamiento, no verificado)
        dias = pd.bdate_range("2025-12-29", "2026-08-07")
        precios = [83000.0 if d < pd.Timestamp("2026-08-03") else 8105.0 for d in dias]
        s = A.serie_de(_hist([(d.strftime("%Y-%m-%d"), c) for d, c in zip(dias, precios)]))
        f = A.fila("YPFD", s, self.fx)
        self.assertIsNone(f["var"]["ars"]["a"])        # el año cruza el salto
        self.assertIsNone(f["var"]["ars"]["s"])        # 5 ruedas también
        self.assertAlmostEqual(f["var"]["ars"]["d"], 0.0)
        self.assertEqual(f["saltos"], [("2026-08-03", -90.2)])
        h = A.html(A.armar({"simbolos": ["YPFD"], "fecha": "2026-08-07", "fuente": "byma", "byma": {}},
                           {"YPFD": _hist([(d.strftime("%Y-%m-%d"), c) for d, c in zip(dias, precios)])}, self.fx))
        self.assertIn("posible desdoblamiento", h)

    def _ypfd(self):
        # Cierres reales del 20/07 al 07/08/2026: data912 sin ajustar, BYMA ajustado hacia atrás (consultados el 07/12/2026)
        byma = {"2026-07-20": 7920, "2026-07-21": 8062.5, "2026-07-22": 8250, "2026-07-23": 8247.5, "2026-07-24": 8200,
                "2026-07-27": 8122.5, "2026-07-28": 7952.5, "2026-07-29": 7977.5, "2026-07-30": 8132.5,
                "2026-07-31": 8290, "2026-08-03": 8105, "2026-08-04": 7840, "2026-08-05": 7685, "2026-08-06": 7835}
        d912 = {k: (v * 10.01 if k < "2026-08-03" else v) for k, v in byma.items()}
        d912.update({"2026-07-28": 79500, "2026-07-29": 79775, "2026-07-30": 81400, "2026-07-31": 83000,
                     "2026-08-04": 7855, "2026-08-06": 7840})
        s = A.serie_de(_hist(sorted(d912.items())))
        b = A.serie_byma({"s": "ok", "t": [int(pd.Timestamp(k).timestamp()) for k in byma], "c": list(byma.values())})
        return s, b

    def test_ajuste_verificado_con_byma(self):
        s, b = self._ypfd()
        aj, aplicados = A.ajustar(s, b)
        self.assertEqual(len(aplicados), 1)
        self.assertEqual(aplicados[0][0], "2026-08-03")
        self.assertAlmostEqual(aplicados[0][1], 10.01, places=2)
        self.assertEqual(A.saltos(aj), [])
        self.assertAlmostEqual(float(aj.iloc[-1]), 7840.0)            # lo posterior no se toca
        f = A.fila("YPFD", aj, self.fx)
        self.assertIsNotNone(f["var"]["ars"]["s"])
        self.assertEqual(f["saltos"], [])

    def test_ajuste_no_verificable(self):
        s, b = self._ypfd()
        self.assertEqual(A.ajustar(s, None)[1], [])                    # sin BYMA: queda sin ajustar
        b2 = b.copy()
        b2[b2.index >= pd.Timestamp("2026-08-03")] *= 1.2               # después del evento no coinciden
        self.assertEqual(A.ajustar(s, b2)[1], [])
        b3 = b.copy()
        b3[pd.Timestamp("2026-07-28")] *= 1.05                          # cociente disparejo antes del salto
        self.assertEqual(A.ajustar(s, b3)[1], [])
        p = A.armar({"simbolos": ["YPFD"], "fecha": "2026-08-06", "fuente": "byma", "byma": {}},
                    {"YPFD": _hist([(d.strftime("%Y-%m-%d"), v) for d, v in s.items()])}, self.fx, {"YPFD": b})
        self.assertIn("divididos por 10,01", A.html(p))
        self.assertEqual(A.con_saltos({"YPFD": _hist([(d.strftime("%Y-%m-%d"), v) for d, v in s.items()])},
                                      pd.Timestamp("2026-01-01")), ["YPFD"])

    def test_data912_sin_simbolo(self):
        self.assertTrue(A.serie_de({"Error": "no tengo ese ticker"}).empty)
        p = A.armar({"simbolos": ["X", "ECOG"], "fecha": "2026-12-04", "fuente": "byma", "byma": {"X": [999.0]}},
                    {"X": self.hist, "ECOG": {"Error": "x"}}, self.fx)
        self.assertEqual(p["faltan"], ["ECOG"])
        self.assertEqual(p["fuera_tolerancia"], ["X"])
        h = A.html(p)
        self.assertIn('id="panel-lider"', h)
        self.assertIn("ECOG", h)


if __name__ == "__main__":
    unittest.main()
