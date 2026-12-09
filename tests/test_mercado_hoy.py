"""Portada de Mercado (mercado_hoy.py, Bloque 2.1 de la ronda Twitter). Sin red."""
import sys
import unittest
from pathlib import Path

import pandas as pd
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import mercado_hoy as M  # noqa: E402

RAIZ = Path(__file__).resolve().parent.parent
CFG = yaml.safe_load((RAIZ / "indicadores.yaml").read_text(encoding="utf-8"))
T = pd.Timestamp


def _hist(nombre, fechas, valores):
    return pd.DataFrame({"fecha": pd.to_datetime(fechas), "indicador": nombre, "valor": valores})


class TestReferencia(unittest.TestCase):
    s = pd.Series([10.0, 11, 12, 13, 14, 15, 16], index=pd.to_datetime(
        ["2025-12-30", "2026-09-01", "2026-10-30", "2026-11-25", "2026-11-26", "2026-11-27", "2026-12-01"]))

    def test_ruedas(self):
        self.assertEqual(M.referencia(self.s, "r1")[1], 15)
        self.assertEqual(M.referencia(self.s, "r5")[1], 11)

    def test_meses_y_anio(self):
        self.assertEqual(M.referencia(self.s, "m1")[0], T("2026-10-30"))   # último dato <= 01/11
        self.assertEqual(M.referencia(self.s, "m3")[0], T("2026-09-01"))   # último dato <= 01/09
        self.assertEqual(M.referencia(self.s, "ytd")[0], T("2025-12-30"))

    def test_sin_historia(self):
        self.assertIsNone(M.referencia(self.s.iloc[-2:], "r5"))
        self.assertIsNone(M.referencia(pd.Series(dtype=float), "r1"))


class TestFamilias(unittest.TestCase):
    def test_retorno_suma_el_pago(self):
        precios = pd.Series([66.12, 57.43], index=pd.to_datetime(["2026-07-07", "2026-07-08"]))
        flujos = [(T("2026-07-09"), 8.375)]
        r = M.retorno_bono(precios, flujos, T("2026-07-07"), T("2026-07-08"), {T("2026-07-09").date()})
        self.assertAlmostEqual(r, ((57.43 + 8.375) / 66.12 - 1) * 100)   # sin el pago, sería una caída de 13%

    def test_mediana_por_familia(self):
        idx = pd.to_datetime(["2026-11-28", "2026-12-01"])
        bonos = [{"ticker": t, "familia": f, "flujos": [], "precios": pd.Series(p, index=idx),
                  "tir": pd.Series(y, index=idx)}
                 for t, f, p, y in (("A", "Globales", [50, 51], [15.0, 14.8]), ("B", "Globales", [60, 60.6], [14.0, 13.9]),
                                    ("C", "Bonares", [40, 39.6], [17.0, 17.3]))]
        f = {x["familia"]: x for x in M.familias(bonos, set())["r1"]}
        self.assertAlmostEqual(f["Globales"]["precio"], 1.5)    # mediana de 2% y 1%
        self.assertEqual(f["Globales"]["tir"], -15)            # mediana de -20 y -10 pb
        self.assertEqual(f["Bonares"]["n"], 1)
        self.assertEqual(M.familias(bonos, set())["r5"], [])   # con 2 ruedas no hay referencia a 5: sin fila


class TestTilesYCierre(unittest.TestCase):
    def setUp(self):
        f = ["2026-11-27", "2026-11-30", "2026-12-01"]
        self.h = pd.concat([
            _hist("Dólar MEP", f, [1650.0, 1662, 1668.4]),
            _hist("Dólar CCL", f, [1750.0, 1751.4, 1752.6]),
            _hist("Brecha cambiaria (CCL/oficial)", f, [7.0, 7.4, 7.52]),
            _hist("Riesgo país (EMBI)", f[:2], [950.0, 985]),
            _hist("CER (Coeficiente de Estabilización de Referencia)", f + ["2026-12-20"], [870.0, 875, 881, 999]),
            _hist("S&P MERVAL", f, [80000.0, 82000, 83894]),
            _hist("Dólar mayorista (A3500)", f, [1600.0, 1610, 1617.59]),
            _hist("Banda cambiaria: límite superior", f, [1985.0, 1988, 1991.91]),
            _hist("Banda cambiaria: límite inferior", f, [700.0, 699, 697.44])])
        self.ind = CFG["indicadores"] + CFG["indicadores_financiera"]
        self.p = M.armar(CFG["mercado_hoy"], self.h, self.ind, T("2026-12-02"), [], set())

    def test_tiles(self):
        t = {x["etiqueta"]: x for x in self.p["tiles"]}
        self.assertEqual(t["CER"]["puntos"][-1][0], "2026-12-01")        # nunca un dato con fecha futura
        self.assertTrue(t["MERVAL"]["revision"])                           # aviso en el yaml
        self.assertFalse(t["MEP"]["revision"])
        self.assertAlmostEqual(t["Distancia al techo de la banda"]["puntos"][-1][1], (1991.91 / 1617.59 - 1) * 100, places=3)
        self.assertEqual(t["A3500"]["href"], "serie/dolar-mayorista-y-banda-cambiaria/")
        self.assertNotIn("Caución 1 día", t)                               # sin datos: no hay tile

    def test_cierre(self):
        es = [x["es"] for x in self.p["cierre"]]
        self.assertTrue(es[0].startswith("Dólar: el MEP sube 0,39% a $ 1.668,40 y el CCL sube 0,07%"), es[0])
        self.assertIn("el techo de la banda ($ 1.991,91) está 23,1% por encima", es[1])
        self.assertEqual(es[2], "Riesgo país: sube 35 pb a 985 pb. (dato del 30/11)")
        self.assertTrue(es[-1].startswith("Acciones: el S&P MERVAL está en revisión"))
        self.assertEqual(self.p["fecha"], "2026-12-01")

    def test_ultima_rueda(self):
        import datetime as dt
        fer = {dt.date(2026, 12, 7), dt.date(2026, 12, 8)}
        self.assertEqual(M.ultima_rueda(T("2026-12-09 13:34"), fer), T("2026-12-04"))   # rueda en curso: no cuenta
        self.assertEqual(M.ultima_rueda(T("2026-12-09 17:30"), fer), T("2026-12-09"))
        self.assertEqual(M.ultima_rueda(T("2026-12-06 06:30"), fer), T("2026-12-04"))   # domingo

    def test_referencia_y_marcas(self):
        """Bloque 10d.2: con datos de la rueda en curso, la referencia es la última rueda cerrada y la línea del dato
        nuevo dice "en rueda"; la del dato viejo, "dato del"."""
        h = pd.concat([self.h, _hist("Dólar MEP", ["2026-12-02"], [1670.0]), _hist("Dólar CCL", ["2026-12-02"], [1755.0]),
                       _hist("Brecha cambiaria (CCL/oficial)", ["2026-12-02"], [7.6])])
        p = M.armar(CFG["mercado_hoy"], h, self.ind, T("2026-12-02"), [], set(), ahora=T("2026-12-02 13:00"))
        self.assertEqual(p["fecha"], "2026-12-01")
        es = [x["es"] for x in p["cierre"]]
        self.assertTrue(es[0].endswith("(en rueda, 02/12)"), es[0])
        self.assertEqual(es[2], "Riesgo país: sube 35 pb a 985 pb. (dato del 30/11)")
        p = M.armar(CFG["mercado_hoy"], h, self.ind, T("2026-12-02"), [], set(), ahora=T("2026-12-02 17:30"))
        self.assertEqual(p["fecha"], "2026-12-02")

    def test_plural_y_sin_cambios(self):
        self.assertEqual(M._verbo(0.65, "pct", False, plural=True), "suben 0,65%")
        self.assertEqual(M._verbo(-21, "pb", True), "falls 21 bp")
        self.assertEqual(M._verbo(0.001, "pp", False), "no cambia")

    def test_html(self):
        h = M.html(self.p)
        self.assertIn('id="mercado-hoy"', h)
        self.assertIn('data-en="The close · 01/12/2026"', h)
        self.assertIn('data-per="ytd"', h)
        self.assertEqual(M.html(None), "")

    def test_etiquetas_traducidas(self):
        import i18n
        for t in CFG["mercado_hoy"]["tiles"]:
            self.assertIsNotNone(i18n.traducir(t["etiqueta"]), t["etiqueta"])


if __name__ == "__main__":
    unittest.main()
