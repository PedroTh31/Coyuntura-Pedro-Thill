"""Titulares en inglés (titulares.titular_en, etapa 2 de la versión en inglés): mismas reglas que el español,
otra redacción. Y que todo sujeto y titular fijo del yaml tenga su traducción en i18n/en.json. Sin red."""
import sys
import unittest
from pathlib import Path

import pandas as pd
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import i18n  # noqa: E402
import titulares as T  # noqa: E402

ANIO = 2026
RAIZ = Path(__file__).resolve().parent.parent


def mensual(valores, fin="2026-09-01"):
    idx = pd.date_range(end=pd.Timestamp(fin), periods=len(valores), freq="MS")
    return pd.Series(valores, index=idx)


def trimestral(valores, fin="2026-04-01"):
    idx = pd.date_range(end=pd.Timestamp(fin), periods=len(valores), freq="QS")
    return pd.Series(valores, index=idx)


def cfg(sujeto_es, sujeto_en, **kw):
    return {"titular_sujeto": sujeto_es, "_sujeto_en": sujeto_en, **kw}


IPC = cfg("La inflación mensual", "Monthly inflation", titular_regla="direccion", comparar="anterior")


class TestTitularEn(unittest.TestCase):

    def test_sube_y_mismo_periodo_que_el_espanol(self):
        s = mensual([2.1, 1.7, 1.9])
        self.assertEqual(T.titular(IPC, s, "% mensual", ANIO), "La inflación mensual sube a 1,9% en septiembre")
        self.assertEqual(T.titular_en(IPC, s, "% mensual", ANIO), "Monthly inflation rises to 1.9% in September")

    def test_se_mantiene(self):
        self.assertEqual(T.titular_en(IPC, mensual([2.0, 1.94, 1.9]), "% mensual", ANIO),
                         "Monthly inflation holds at 1.9% in September")

    def test_racha_de_baja(self):
        self.assertEqual(T.titular_en(IPC, mensual([2.5, 2.4, 2.3, 2.2]), "% mensual", ANIO),
                         "Monthly inflation falls to 2.2% in September · 3rd straight month of declines")

    def test_interanual_pp_plural_y_trimestre(self):
        c = cfg("Las tasas", "Rates", titular_regla="direccion")
        s = trimestral([7.6, 7.0, 7.1, 7.2, 7.9])
        self.assertEqual(T.titular_en(c, s, "%", ANIO), "Rates in Q2 2026 were 7.9%, 0.3 pp higher than a year earlier")

    def test_interanual_nivel_con_miles(self):
        c = cfg("Las exportaciones", "Exports", titular_regla="direccion", titular_formato="USD {} M")
        s = mensual([1000] + [1100] * 11 + [1235.0])
        self.assertEqual(T.titular_en(c, s, "millones de USD", ANIO),
                         "Exports in September are 23.5% above a year earlier")

    def test_signo_negativo_con_racha(self):
        c = cfg("La tasa real", "The real interest rate", titular_regla="signo")
        self.assertEqual(T.titular_en(c, mensual([-1.0, -2.0, -9.5]), "%", ANIO),
                         "The real interest rate remains negative: −9.5% in September (3rd straight month)")

    def test_saldo(self):
        c = cfg("comercial", "trade", titular_regla="saldo", titular_formato="USD {} M")
        self.assertEqual(T.titular_en(c, mensual([10, 20, 2976.0]), "millones de USD", ANIO),
                         "Trade surplus of USD 2,976 M in September: 3rd straight month")

    def test_diaria(self):
        c = cfg("El dólar oficial", "The official dollar", titular_regla="direccion", titular_formato="$ {}")
        idx = pd.date_range(end="2026-11-30", periods=3, freq="D")
        self.assertEqual(T.titular_en(c, pd.Series([1600.0, 1610.0, 1625.0], index=idx), "$/USD (venta)", ANIO),
                         "The official dollar rises to ARS 1,625 on 30/11")

    def test_puntos(self):
        c = cfg("El riesgo país", "Country risk", titular_regla="direccion", titular_formato="{} puntos")
        idx = pd.date_range(end="2026-11-27", periods=2, freq="D")
        self.assertEqual(T.titular_en(c, pd.Series([1000.0, 960.0], index=idx), "puntos básicos", ANIO),
                         "Country risk falls to 960 points on 27/11")

    def test_aporte(self):
        c = cfg("de la inflación", "to inflation", titular_regla="aporte")
        self.assertEqual(T.titular_aporte_en(c, "Food and non-alcoholic beverages", 0.531, "2026-10-01", ANIO),
                         "Food and non-alcoholic beverages contributed 0.53 pp to inflation in October")

    def test_sin_sujeto_en_ingles_no_inventa(self):
        c = {"titular_regla": "direccion", "titular_sujeto": "La inflación mensual", "comparar": "anterior"}
        self.assertIsNone(T.titular_en(c, mensual([2.1, 1.7, 1.9]), "% mensual", ANIO))

    def test_ordinales(self):
        self.assertEqual([T.ordinal(n) for n in (1, 2, 3, 4, 11, 12, 13, 21, 22, 34)],
                         ["1st", "2nd", "3rd", "4th", "11th", "12th", "13th", "21st", "22nd", "34th"])


class TestCobertura(unittest.TestCase):

    def test_todo_sujeto_y_titular_fijo_tiene_traduccion(self):
        y = yaml.safe_load((RAIZ / "indicadores.yaml").read_text(encoding="utf-8"))
        faltan = []
        for ind in y.get("indicadores", []) + y.get("indicadores_financiera", []):
            for campo in ("titular_sujeto", "titular"):
                if ind.get(campo) and not i18n.traducir(ind[campo]):
                    faltan.append(f"{ind['nombre']}: {campo} {ind[campo]!r}")
        self.assertEqual(faltan, [], "agregar a i18n/es.json y en.json")


if __name__ == "__main__":
    unittest.main()
