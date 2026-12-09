"""Bloque 5: página Coyuntura, mapa de calor (coyuntura.py). Sin red."""
import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np
import pandas as pd
import yaml

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ))

import coyuntura as C  # noqa: E402


def hist(nombre, valores, desde="2017-01-01"):
    f = pd.date_range(desde, periods=len(valores), freq="MS")
    return pd.DataFrame({"indicador": nombre, "fecha": f, "valor": np.asarray(valores, dtype=float)})


def estacional(n=118, ruido=0.0, semilla=1):
    t = np.arange(n)
    r = np.random.default_rng(semilla).normal(0, ruido, n)
    return 100 * 1.005 ** t * (1 + 0.08 * np.sin(t * 2 * np.pi / 12)) * (1 + r)


class Fila(unittest.TestCase):
    def test_oficial_usa_la_serie_tal_cual(self):
        h = hist("X", [100 * 1.01 ** i for i in range(60)])
        f = C.fila(h, {"serie": "X", "oficial": True})
        self.assertAlmostEqual(f["mm"][f["ultimo"]], 1.0)
        self.assertAlmostEqual(f["t3"][f["ultimo"]], 3.0301, places=3)
        self.assertTrue(f["oficial"])

    def test_propia_desestacionaliza(self):
        h = hist("X", estacional(ruido=0.002))
        f = C.fila(h, {"serie": "X"})
        ultimos = [f["mm"][p] for p in sorted(f["mm"])[-24:]]
        self.assertLess(max(abs(v - 0.5) for v in ultimos), 1.0)   # sin el patrón de ±8%
        self.assertFalse(f["oficial"])

    def test_ceros_usa_el_ultimo_tramo_positivo(self):
        v = estacional(130)
        v[30] = 0   # ej. producción automotriz de abr-2020
        f = C.fila(hist("X", v), {"serie": "X"})
        self.assertIsNotNone(f)
        self.assertGreater(min(f["mm"]), pd.Period("2019-07", "M"))

    def test_sin_historia_suficiente(self):
        self.assertIsNone(C.fila(hist("X", estacional(40)), {"serie": "X"}))
        self.assertIsNone(C.fila(hist("X", estacional(20)), {"serie": "X", "oficial": True}))


class Escala(unittest.TestCase):
    def test_desvio_robusto_ignora_atipicos(self):
        v = pd.Series([1.0, -1.0] * 30 + [40.0, -35.0])
        self.assertAlmostEqual(C.desvio_robusto(v), 1.4826, places=3)
        self.assertIsNone(C.desvio_robusto(pd.Series([0.0] * 10)))

    def test_intensidad(self):
        self.assertEqual(C.intensidad(10, 2), 1.0)
        self.assertEqual(C.intensidad(-2, 2), -0.5)
        self.assertIsNone(C.intensidad(None, 2))
        self.assertIsNone(C.intensidad(1, None))

    def test_numero(self):
        self.assertEqual(C._num(-0.04), "0,0")
        self.assertEqual(C._num(-1.25), "−1,2")
        self.assertEqual(C._num(None), "")


class Pagina(unittest.TestCase):
    def test_genera_la_pagina(self):
        h = pd.concat([hist("A", estacional()), hist("B", [100 * 1.01 ** i for i in range(118)])])
        cfg = [{"grupo": "G1", "serie": "A", "etiqueta": "Serie A", "card": "serie-a"},
               {"grupo": "G2", "serie": "B", "oficial": True},
               {"grupo": "G2", "serie": "No existe"}]
        with tempfile.TemporaryDirectory() as d:
            filas = C.generar(h, cfg, "07/12/2026 08:00", None, Path(d))
            html = (Path(d) / "coyuntura" / "index.html").read_text(encoding="utf-8")
        self.assertEqual([f["serie"] for f in filas], ["A", "B"])
        self.assertIn('href="../serie/serie-a/"', html)
        self.assertEqual(html.count('class="hm"'), 3)          # m/m, 3m/3m e i.a. (Bloque 10d.4)
        self.assertEqual(html.count("hm-propia"), 2 + 1)       # A en m/m y 3m/3m (la i.a. no se desestacionaliza) + el CSS
        self.assertAlmostEqual(list(filas[1]["ia"].values())[-1], (1.01 ** 12 - 1) * 100, places=6)
        self.assertIn("<th>oct<br>26</th>", html)


class Interanual(unittest.TestCase):
    def test_ia_sobre_la_serie_original(self):
        """`ia_serie`: la i.a. sale de la serie original aunque la fila use la desestacionalizada oficial."""
        h = pd.concat([hist("D", [100 * 1.01 ** i for i in range(60)]), hist("O", [100 * 1.02 ** i for i in range(60)])])
        f = C.fila(h, {"serie": "D", "oficial": True, "ia_serie": "O"})
        self.assertAlmostEqual(list(f["ia"].values())[-1], (1.02 ** 12 - 1) * 100, places=6)
        self.assertAlmostEqual(list(f["mm"].values())[-1], 1.0, places=6)


class Yaml(unittest.TestCase):
    def test_filas_del_yaml_existen(self):
        cfg = yaml.safe_load((RAIZ / "indicadores.yaml").read_text(encoding="utf-8"))
        nombres = {i["nombre"] for k in ("indicadores", "indicadores_financiera") for i in cfg.get(k) or []}
        self.assertTrue(cfg["coyuntura"])
        for f in cfg["coyuntura"]:
            self.assertIn(f["serie"], nombres)
            if f.get("oficial"):
                self.assertRegex(f["serie"].lower(), "desestacionaliz|sipa")
            if f.get("ia_serie"):
                self.assertIn(f["ia_serie"], nombres)
                self.assertNotRegex(f["ia_serie"].lower(), "desestacionaliz")


if __name__ == "__main__":
    unittest.main()
