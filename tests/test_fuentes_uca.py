"""Ronda post-Twitter, Bloque 10d.5: pobreza e indigencia de la UCA (fuentes_uca.py) y la franja del intervalo de
confianza en los overlays (`banda:`). Sin red: texto real de las figuras 2.2 y 2.4 del documento estadístico."""
import sys
import unittest
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import dashboard  # noqa: E402
import fuentes_uca as U  # noqa: E402

FIX = Path(__file__).parent / "fixtures"


def texto(medida):
    return (FIX / f"uca_figura_{medida}.txt").read_text(encoding="utf-8")


class TestParseo(unittest.TestCase):
    def test_pobreza(self):
        t = U.parsear_pagina(texto("pobreza"), "pobreza")
        self.assertEqual((t.index[0], t.index[-1], len(t)), (2010, 2025, 16))
        self.assertEqual(t.loc[2025].tolist(), [32.9, 36.3, 39.7])   # inferior, estadístico, superior
        self.assertEqual(t.at[2024, "pobreza"], 45.0)
        self.assertEqual(t.at[2010, "pobreza"], 31.8)

    def test_indigencia(self):
        t = U.parsear_pagina(texto("indigencia"), "indigencia")
        self.assertEqual(t.loc[2025].tolist(), [4.9, 6.8, 8.8])
        self.assertEqual(t.at[2024, "indigencia_sup"], 15.2)

    def test_falla_ruidosa(self):
        with self.assertRaises(U.UcaFormatoError):
            U.parsear_pagina(texto("pobreza").replace("TOTALES", "TOTAL"), "pobreza")
        with self.assertRaises(U.UcaFormatoError):   # falta un valor
            U.parsear_pagina(texto("pobreza").replace("Estadístico 31,8 ", "Estadístico "), "pobreza")
        with self.assertRaises(U.UcaFormatoError):   # estadístico fuera del intervalo
            U.parsear_pagina(texto("pobreza").replace("Estadístico 31,8", "Estadístico 39,8"), "pobreza")
        with self.assertRaises(U.UcaFormatoError):
            U.serie("desempleo")


class TestBanda(unittest.TestCase):
    def test_overlay_con_banda(self):
        f = lambda a: pd.Timestamp(f"{a}-07-01")   # noqa: E731
        filas = []
        for a, (lo, v, hi, indec) in {2024: (40.7, 45.0, 49.2, 38.1), 2025: (32.9, 36.3, 39.7, 31.6)}.items():
            filas += [{"fecha": f(a), "indicador": n, "valor": x} for n, x in
                      (("P UCA", v), ("P inf", lo), ("P sup", hi), ("P INDEC", indec))]
        h = pd.DataFrame(filas)
        ind = {"nombre": "P", "bloque": "social", "vista": "overlay", "series": ["P UCA", "P INDEC"],
               "banda": ["P inf", "P sup"], "banda_texto": "Franja", "unidad": "%", "desde": "2024-01-01"}
        card, sj = dashboard._serie_overlay(0, ind, h)
        self.assertEqual([d["label"] for d in sj["datasets"]], ["P UCA", "P INDEC", "P inf", "P sup"])
        self.assertEqual([bool(d.get("banda")) for d in sj["datasets"]], [False, False, True, True])
        self.assertEqual(sj["datasets"][3]["full_y"], [49.2, 39.7])
        self.assertEqual(sj["banda_texto"], "Franja")
        self.assertEqual(card["valor"], dashboard._fmt_num(31.6))   # la card resume la ÚLTIMA serie (INDEC)


if __name__ == "__main__":
    unittest.main()
