"""Bloque 5: botones de transformación (transformaciones.py) y desestacionalización propia (desest.py). Sin red."""
import sys
import unittest
from pathlib import Path

import numpy as np
import pandas as pd

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ))

import desest  # noqa: E402
import transformaciones as T  # noqa: E402


def mensual(valores, desde="2019-01-01"):
    return pd.Series(valores, index=pd.date_range(desde, periods=len(valores), freq="MS"), dtype=float)


def estacional(n=96, tendencia=0.02):
    t = np.arange(n)
    return mensual(100 * (1 + tendencia) ** t * (1 + 0.1 * np.sin(t * 2 * np.pi / 12)))


class Desest(unittest.TestCase):
    def test_recupera_la_tendencia_de_una_serie_estacional(self):
        sa = desest.desestacionalizar(estacional())
        mm = desest.variacion_mensual(sa).dropna()
        self.assertAlmostEqual(mm.tail(36).mean(), 2.0, delta=0.05)
        self.assertLess(mm.tail(36).std(), 0.2)

    def test_no_aplica_a_series_cortas_con_huecos_o_no_positivas(self):
        self.assertFalse(desest.aplicable(estacional(48)))
        self.assertFalse(desest.aplicable(estacional().drop(estacional().index[30])))
        neg = estacional(); neg.iloc[10] = -1
        self.assertFalse(desest.aplicable(neg))
        with self.assertRaises(ValueError):
            desest.desestacionalizar(estacional(48))

    def test_validar_contra_si_misma(self):
        s = estacional()
        r = desest.validar(s, desest.desestacionalizar(s))
        self.assertEqual(r["corr_mm"], 1.0)
        self.assertEqual(r["dif_abs_media_pp"], 0.0)


class Transformaciones(unittest.TestCase):
    def test_variaciones_contra_el_periodo_exacto(self):
        s = mensual([100, 110, 121] + [130] * 10)
        self.assertAlmostEqual(T.variacion(s, "mensual", 1).iloc[1], 10.0)
        ia = T.variacion(s, "mensual", 12)
        self.assertTrue(ia.iloc[:12].isna().all())
        self.assertAlmostEqual(ia.iloc[12], 30.0)
        hueco = s.drop(s.index[1])   # sin febrero: marzo no tiene m/m
        self.assertTrue(np.isnan(T.variacion(hueco, "mensual", 1).loc["2019-03-01"]))

    def test_fechas_a_fin_de_mes(self):
        s = pd.Series([100.0, 102.0], index=pd.to_datetime(["2026-09-30", "2026-10-31"]))
        r = T.variacion(s, "mensual", 1)
        self.assertEqual(list(r.index), list(s.index))
        self.assertAlmostEqual(r.iloc[1], 2.0)

    def test_acumulado_en_el_anio(self):
        s = mensual([100, 100, 100, 110, 120, 130], desde="2025-01-01").reindex(
            pd.date_range("2025-01-01", periods=15, freq="MS"))
        s.iloc[3:12] = 100
        s.iloc[12:15] = [110, 120, 130]
        a = T.acumulado_anio(s.dropna(), "mensual")
        self.assertAlmostEqual(a.loc["2026-03-01"], (360 / 300 - 1) * 100)
        self.assertAlmostEqual(a.loc["2026-01-01"], 10.0)
        self.assertTrue(np.isnan(a.loc["2025-06-01"]))   # sin el año anterior

    def test_trimestral(self):
        q = pd.Series([100, 102, 104, 106, 108.0], index=pd.date_range("2024-01-01", periods=5, freq="QS"))
        self.assertEqual(T.opciones({}, "millones", "trimestral", [q], False), ["tt", "ia", "acum"])
        self.assertAlmostEqual(T.calcular("ia", q, "trimestral", "millones")[0].iloc[-1], 8.0)

    def test_media_movil(self):
        r = T.media_movil(mensual([1, 2, 3, 4]), "mensual")
        self.assertTrue(np.isnan(r.iloc[1]))
        self.assertEqual(list(r.iloc[2:]), [2.0, 3.0])

    def test_real_en_pesos_del_ultimo_mes(self):
        s = mensual([100, 110, 121])
        ipc = mensual([200, 220, 242])
        r, base = T.real(s, "mensual", ipc)
        self.assertEqual(base, "mar-19")
        self.assertEqual([round(v, 6) for v in r], [121.0, 121.0, 121.0])

    def test_opciones_segun_la_serie(self):
        s = estacional()
        self.assertEqual(T.opciones({"nombre": "x"}, "% mensual", "mensual", [s], True), ["mm3"])
        self.assertEqual(T.opciones({"nombre": "x"}, "%", "diaria", [s], True), [])
        o = T.opciones({"nombre": "Ventas"}, "índice", "mensual", [s], True)
        self.assertEqual(o, ["mm", "ia", "acum", "mm3", "desest", "mm_desest", "t3_desest"])
        self.assertNotIn("desest", T.opciones({"nombre": "IPI (desestacionalizado)"}, "índice", "mensual", [s], True))
        self.assertNotIn("desest", T.opciones({"nombre": "x"}, "índice", "mensual", [s, s], True))   # overlay
        self.assertIn("real", T.opciones({"nombre": "x", "nominal_pesos": True}, "millones de $", "mensual", [s], True))
        con_neg = s.copy(); con_neg.iloc[5] = -3
        o = T.opciones({"nombre": "Resultado", "nominal_pesos": True}, "millones de $", "mensual", [con_neg], True)
        self.assertEqual(o, ["mm3", "real"])

    def test_unidades(self):
        s = estacional()
        self.assertEqual(T.calcular("ia", s, "mensual", "índice")[1], "% i.a.")
        self.assertEqual(T.calcular("desest", s, "mensual", "índice")[1], "índice (desest. propia)")
        self.assertEqual(T.calcular("real", s, "mensual", "millones de $", estacional())[1], "millones de $ de dic-26")


class EnElDashboard(unittest.TestCase):
    def test_alineado_con_full_dates(self):
        import dashboard
        s = estacional(72)
        hist = pd.DataFrame({"indicador": "Ventas", "fecha": s.index, "valor": s.to_numpy()})
        sj = {"kind": "line", "unidad": "índice", "full_dates": [d.isoformat() for d in s.index] + ["2025-01-01T00:00:00"]}
        datos = dashboard._transformaciones_card({"nombre": "Ventas"}, sj, hist)
        self.assertEqual(set(datos), {"mm", "ia", "acum", "mm3", "desest", "mm_desest", "t3_desest"})
        self.assertEqual(len(datos["mm"]["y"][0]), len(sj["full_dates"]))
        self.assertIsNone(datos["mm"]["y"][0][0])
        self.assertIsNone(datos["mm"]["y"][0][-1])   # fecha extendida sin dato
        self.assertEqual(datos["ia"]["unidad"], "% i.a.")

    def test_diaria_sin_selector(self):
        import dashboard
        f = pd.date_range("2026-01-01", periods=30, freq="D")
        hist = pd.DataFrame({"indicador": "Dólar", "fecha": f, "valor": np.arange(30.0) + 1})
        sj = {"kind": "line", "unidad": "$", "full_dates": [d.isoformat() for d in f]}
        self.assertIsNone(dashboard._transformaciones_card({"nombre": "Dólar"}, sj, hist))


if __name__ == "__main__":
    unittest.main()
