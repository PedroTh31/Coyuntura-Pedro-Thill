"""Bloque 10b post-Twitter: PBI real (empalme de bases y contribución al crecimiento). Sin red."""
import os
import sys
import unittest

import pandas as pd
import yaml

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import run  # noqa: E402

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _q(desde, valores):
    return pd.DataFrame({"fecha": pd.date_range(desde, periods=len(valores), freq="QS"), "valor": valores})


class TestEmpalme(unittest.TestCase):
    def test_conserva_variaciones_y_no_salta(self):
        vieja = _q("2003-01-01", [100, 110, 120, 130, 140, 150, 160, 170])      # 2003 y 2004
        nueva = _q("2004-01-01", [280, 300, 320, 340, 360])                     # 2004 y 1T-2005
        r = run.empalmar(nueva, vieja, 2004).set_index("fecha")["valor"]
        k = (280 + 300 + 320 + 340) / 4 / ((140 + 150 + 160 + 170) / 4)
        self.assertAlmostEqual(r[pd.Timestamp("2003-01-01")], 100 * k)
        self.assertAlmostEqual(r[pd.Timestamp("2003-04-01")] / r[pd.Timestamp("2003-01-01")], 1.1)   # variación vieja
        self.assertEqual(r[pd.Timestamp("2004-01-01")], 280)                                         # desde el enlace, la nueva
        self.assertEqual(len(r), 9)

    def test_anio_de_enlace_incompleto_falla(self):
        with self.assertRaises(ValueError):
            run.empalmar(_q("2004-01-01", [1, 2, 3, 4]), _q("2003-01-01", [1, 2, 3, 4, 5, 6]), 2004)


class TestContribucion(unittest.TestCase):
    def test_suman_el_crecimiento(self):
        c = _q("2024-01-01", [60, 60, 60, 60, 66])
        x = _q("2024-01-01", [20, 20, 20, 20, 21])
        m = _q("2024-01-01", [10, 10, 10, 10, 12])
        pbi = _q("2024-01-01", [100, 100, 100, 100, 106])
        partes = [(c, 1), (x, 1), (m, -1)]
        tot = sum(run.contribucion_ia([p], pbi)["valor"].iloc[-1] for p in partes)
        resto = run.contribucion_ia(partes, pbi, resto=True)["valor"].iloc[-1]
        self.assertAlmostEqual(run.contribucion_ia([(c, 1)], pbi)["valor"].iloc[-1], 6.0)
        self.assertAlmostEqual(run.contribucion_ia([(m, -1)], pbi)["valor"].iloc[-1], -2.0)
        self.assertAlmostEqual(tot + resto, 6.0)          # el PBI creció 6%


class TestYaml(unittest.TestCase):
    def test_pbi_real_en_actividad_y_en_la_publicacion(self):
        cfg = yaml.safe_load(open(os.path.join(RAIZ, "indicadores.yaml"), encoding="utf-8"))
        act = next(t for t in cfg["temas"] if t["slug"] == "actividad")
        items = [i for s in act["secciones"] for i in s["items"]]
        self.assertIn("PBI real (precios constantes)", items)
        cal = yaml.safe_load(open(os.path.join(RAIZ, "calendario.yaml"), encoding="utf-8"))
        pub = next(p for p in cal["publicaciones"] if p["id"] == "informe_avance")
        self.assertIn("PBI real (serie original)", pub["indicadores"])


if __name__ == "__main__":
    unittest.main()
