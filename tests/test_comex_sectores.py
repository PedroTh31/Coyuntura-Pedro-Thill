"""Mejoras de Norberto, Bloque 2: exportaciones por sector (comex_sectores.py) y remuneración por rama del OEDE
(fuentes_oede.py). Sin red: el Excel del OEDE se arma acá con el mismo formato que el real (verificado el 21/12/2026)."""
import datetime as dt
import io
import sys
import unittest
from pathlib import Path
from unittest import mock

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import comex_sectores as cs  # noqa: E402
import fuentes_oede as fo  # noqa: E402


def _hist(series: dict[str, dict[str, float]]) -> pd.DataFrame:
    filas = [{"fecha": pd.Timestamp(f), "indicador": n, "valor": v} for n, d in series.items() for f, v in d.items()]
    return pd.DataFrame(filas)


def _meses(desde: str, n: int, f) -> dict:
    return {str(p.to_timestamp().date()): f(k) for k, p in enumerate(pd.period_range(desde, periods=n, freq="M"))}


CFG = {"total": "Expo total", "salario_total": "W total",
       "sectores": [{"clave": "a", "es": "Sector A", "en": "Sector A", "series": ["A1", "A2"], "salario": "W a",
                     "rama_es": "rama a", "rama_en": "branch a"},
                    {"clave": "b", "es": "Sector B", "en": "Sector B", "series": ["B1"], "salario": "W b"}]}


class TestArmar(unittest.TestCase):
    def setUp(self):
        n = 36   # ene-2024 a dic-2026
        self.h = _hist({
            "Expo total": _meses("2024-01", n, lambda k: 1000.0 + k),
            "A1": _meses("2024-01", n, lambda k: 100.0 + k), "A2": _meses("2024-01", n, lambda k: 50.0),
            "B1": _meses("2024-01", n - 1, lambda k: 200.0),          # B llega un mes menos: manda el mes común
            "W total": _meses("2024-01", n, lambda k: 1000.0 * 1.02 ** k),
            "W a": _meses("2024-01", n, lambda k: 3000.0 * 1.02 ** k),
            "IPC nivel general (índice)": _meses("2024-01", n, lambda k: 100.0 * 1.01 ** k),
            "Dólar mayorista (A3500)": {"2026-11-03": 1000.0, "2026-11-04": 1200.0},
        })

    def test_mes_comun_suma_y_variaciones(self):
        p = cs.armar(self.h, CFG)
        self.assertEqual(p["periodo"], "2026-11")
        a = next(s for s in p["sectores"] if s["clave"] == "a")
        # nov-2026 = k 34: A1 134 + A2 50 = 184; nov-2025 = k 22: 172; oct-2026: 183
        self.assertAlmostEqual(a["monto"], 184.0)
        self.assertAlmostEqual(a["ia"], (184 / 172 - 1) * 100)
        self.assertAlmostEqual(a["mm"], (184 / 183 - 1) * 100)
        acum = sum(150 + k for k in range(24, 35)); acum_ant = sum(150 + k for k in range(12, 23))
        self.assertAlmostEqual(a["acum_ia"], (acum / acum_ant - 1) * 100)
        self.assertAlmostEqual(a["pct"], 184 / 1034 * 100)
        self.assertAlmostEqual(p["otros"], 1034 - 184 - 200)
        # los arrays del gráfico arrancan 12 meses antes de DESDE (para el acumulado del primer año)
        self.assertEqual(p["meses"][0], str(pd.Period(cs.DESDE, "M") - 12))

    def test_salario_real_usd_y_veces(self):
        p = cs.armar(self.h, CFG)
        s = next(x for x in p["sectores"] if x["clave"] == "a")["salario"]
        self.assertEqual(s["mes"], "2026-12")
        self.assertAlmostEqual(s["veces"], 3.0)
        self.assertAlmostEqual(s["real_ia"], (1.02 ** 12 / 1.01 ** 12 - 1) * 100)
        self.assertIsNone(s["usd"])   # sin A3500 en dic-2026
        self.assertIsNone(next(x for x in p["sectores"] if x["clave"] == "b")["salario"])
        self.assertAlmostEqual(cs._salario(self.h, "W a", cs._mensual(self.h, "W total"),
                                           cs._mensual(self.h, cs.IPC),
                                           cs._mensual(self.h, cs.A3500, media=True))["veces"], 3.0)

    def test_usd_con_promedio_del_mes(self):
        h = self.h[pd.to_datetime(self.h["fecha"]) < "2026-12-01"]
        s = next(x for x in cs.armar(h, CFG)["sectores"] if x["clave"] == "a")["salario"]
        self.assertAlmostEqual(s["usd"], 3000.0 * 1.02 ** 34 / 1100.0)

    def test_sin_un_subrubro_no_hay_panel(self):
        self.assertIsNone(cs.armar(self.h[self.h["indicador"] != "A2"], CFG))
        self.assertIsNone(cs.armar(self.h, None))

    def test_html(self):
        out = cs.html(cs.armar(self.h, CFG))
        self.assertIn('id="comex-sectores"', out)
        self.assertIn('data-cs="a"', out)
        self.assertIn("Acumulado del año", out)
        self.assertIn('data-en=', out)
        self.assertIn("no disponibles", cs.html(None))


def _xlsx_oede() -> bytes:
    import openpyxl
    wb = openpyxl.Workbook()
    wb.remove(wb.active)
    meses = [dt.datetime(2025, m, 1) for m in range(1, 13)] + [dt.datetime(2026, m, 1) for m in range(1, 13)]
    for hoja, filas in (("C 7", [("01", "Agricultura"), ("13", "Minerales metalíferos"), (None, "Total")]),
                        ("C 8", [(111, "Extracción de petróleo")]),
                        ("C 9", [(111, "Cultivo de cereales"), (1110, "Extracción de petróleo crudo"),
                                 (1320, "Metalíferos no ferrosos")])):
        ws = wb.create_sheet(hoja)
        ws.append([f"Cuadro: Remuneración según rama de actividad ({hoja})"])
        ws.append(["En pesos"])
        ws.append([None, "Rama de actividad"] + meses[:1] + meses[1:] + ["Var interanual (%)"])
        for k, (cod, nom) in enumerate(filas):
            vals = ["s.d"] * 24 if cod == 1320 else [int(hoja[-1]) * 10000.0 + 1000.0 * k + j for j in range(24)]
            ws.append([cod, nom] + vals + [12.3])
    b = io.BytesIO()
    wb.save(b)
    return b.getvalue()


class TestOede(unittest.TestCase):
    def test_parseo_con_ceros_y_total(self):
        r = fo.parsear_excel(_xlsx_oede())
        self.assertIn("0111", r)                      # C 9: 111 es 0111 (cultivo)
        self.assertIn("111", r)                       # C 8: 111 es otra rama (petróleo)
        self.assertNotEqual(r["0111"].iloc[0], r["111"].iloc[0])
        self.assertIn("TOTAL", r)
        self.assertNotIn("1320", r)                   # todo "s.d": sin dato
        self.assertEqual(len(r["01"]), 24)
        self.assertEqual(r["01"].index[-1], pd.Timestamp("2026-12-01"))
        self.assertEqual(r["01"].iloc[-1], 70023.0)    # la columna de variación no entra

    def test_meses_no_consecutivos(self):
        import openpyxl
        wb = openpyxl.load_workbook(io.BytesIO(_xlsx_oede()))
        wb["C 7"].cell(row=3, column=5).value = dt.datetime(2030, 1, 1)
        b = io.BytesIO(); wb.save(b)
        with self.assertRaises(fo.OedeFormatoError):
            fo.parsear_excel(b.getvalue())

    def test_link_de_la_pagina(self):
        html = ('<a href="blank:#/sites/default/files/nacional_serie_remuneraciones_mensual_12.xlsx">x</a>'
                '<a href="/sites/default/files/nacional_serie_remuneraciones_anual_2.xlsx">y</a>')
        self.assertEqual(fo.link_excel(html),
                         "https://www.argentina.gob.ar/sites/default/files/nacional_serie_remuneraciones_mensual_12.xlsx")
        with self.assertRaises(fo.OedeFormatoError):
            fo.link_excel("<p>sin link</p>")

    def test_serie_baja_una_vez_y_cachea(self):
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            html = b'<a href="blank:#/sites/default/files/nacional_serie_remuneraciones_mensual_12.xlsx">x</a>'
            resp = {fo.URL_PAGINA: html}
            xlsx = _xlsx_oede()
            llamadas = []

            def get(url, *a, **k):
                llamadas.append(url)
                return mock.Mock(content=resp.get(url, xlsx))
            with mock.patch.object(fo, "CACHE_CSV", Path(d) / "c.csv"), \
                    mock.patch.object(fo, "CACHE_META", Path(d) / "m.json"), \
                    mock.patch.dict(fo._MEMO, clear=True), mock.patch("fetchers._get", side_effect=get):
                a = fo.serie("0111")
                b = fo.serie("TOTAL")
                self.assertEqual(len(a), 24)
                self.assertEqual(len(b), 24)
                self.assertEqual(sum(1 for u in llamadas if u.endswith(".xlsx")), 1)
                fo._MEMO.clear()
                fo.serie("0111")   # misma página y misma rama: sólo la página, el Excel sale de la caché
                self.assertEqual(sum(1 for u in llamadas if u.endswith(".xlsx")), 1)
                with self.assertRaises(fo.OedeFormatoError):
                    fo._MEMO.clear()
                    fo.serie("9999")


if __name__ == "__main__":
    unittest.main()
