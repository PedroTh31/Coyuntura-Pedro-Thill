"""Bloque 4, tanda 4 (Estructural): parsers de ARKLEMS y Penn World Table y frecuencia anual. Sin red."""
import io
import sys
import unittest
from pathlib import Path

import openpyxl
import pandas as pd

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ))

import fuentes_estructural as E  # noqa: E402


def _xlsx(filas):
    wb = openpyxl.Workbook()
    for f in filas:
        wb.active.append(list(f))
    b = io.BytesIO()
    wb.save(b)
    return b.getvalue()


def _base1(filas_datos):
    return _xlsx([(None, "PBI per capita \na p constantes \nARKLEMS+LAND", "PBI \na precios corrientes \nARKLEMS+LAND",
                   "PBI \na p constantes\nARKLEMS+LAND", "BASE ARKLEMS 1 PBI LARGO PLAZO"),
                  (None, "constantes Tornquist Ajuste P \nen millones de pesos a precios de 2004 ", "corrientes",
                   "constantes Tornquist Ajuste P \nen millones de pesos a precios de 2004 ", "Metodologia"),
                  *filas_datos])


def _base2(filas_datos, base="2004=100"):
    return _xlsx([(None, "PATRONES DE LARGO PLAZO ", None, None, None, "BASE ARKLEMS 2 \nFUENTES DEL CRECIMIENTO"),
                  (None, "Fuentes del Crecimiento de la Economia Argentina"),
                  (None, "Y\n", "K\n", "L", "PTF"),
                  (None, "a precios constantes 2004 FormulaTornquist", None, None, base, "www.arklems.org"),
                  *filas_datos])


def _pwt(defs=None):
    defs = defs or E.PWT_VARIABLES
    b = io.BytesIO()
    with pd.ExcelWriter(b) as w:
        pd.DataFrame({"Variable name": list(defs), "Variable definition": list(defs.values())}).to_excel(w, "Legend", index=False)
        pd.DataFrame({"countrycode": ["ARG", "ARG", "BRA"], "year": [2022, 2023, 2023], "rtfpna": [1.04, 0.97, 1.0],
                      "ctfp": [0.85, 0.78, 0.5], "hc": [3.1, 3.2, 2.9], "rgdpo": [1, 2, 3], "pop": [45.4, 45.5, 216.0]}
                     ).to_excel(w, "Data", index=False)
    return b.getvalue()


class Arklems(unittest.TestCase):
    def test_links_de_la_portada_el_mas_nuevo(self):
        html = ('<a href="https://arklems.org/wp-content/uploads/2025/01/basearklems1pbilargoplazo.xlsx">'
                '<a href="https://arklems.org/wp-content/uploads/2026/06/basearklems1pbilargoplazo.xlsx">'
                '<a href="https://arklems.org/wp-content/uploads/2026/06/basearklems2fuentespbiptflargoplazo.xlsx">')
        l = E.links_arklems(html)
        self.assertIn("2026/06/basearklems1", l[1])
        self.assertIn("basearklems2", l[2])

    def test_portada_sin_link_falla(self):
        with self.assertRaises(E.EstructuralError):
            E.links_arklems('<a href="https://arklems.org/x.xlsx">')

    def test_base1(self):
        t = E.parse_arklems1(_base1([(2022, 15757.0, 81312499.8, 717808.6), (2023, 15409.7, 187305586.3, 709464.3)]))
        self.assertEqual(list(t["anio"]), [2022, 2023])
        self.assertAlmostEqual(t["pbi_pc"].iloc[-1], 15409.7)
        self.assertAlmostEqual(t["pbi_constante"].iloc[-1], 709464.3)

    def test_base1_anios_no_consecutivos_falla(self):
        with self.assertRaises(E.EstructuralError):
            E.parse_arklems1(_base1([(2021, 1.0, 1.0, 1.0), (2023, 1.0, 1.0, 1.0)]))

    def test_base2_y_base_de_la_ptf(self):
        t = E.parse_arklems2(_base2([(2023, 709289.0, 1972991.5, 16768338.9, 89.0)]))
        self.assertEqual(t.iloc[0]["PTF"], 89.0)
        with self.assertRaises(E.EstructuralError):
            E.parse_arklems2(_base2([(2023, 1.0, 1.0, 1.0, 89.0)], base="2010=100"))


class Pwt(unittest.TestCase):
    def test_filas_de_argentina(self):
        t = E.parse_pwt(_pwt())
        self.assertEqual(list(t["anio"]), [2022, 2023])
        self.assertEqual(list(t["ctfp"]), [0.85, 0.78])

    def test_definicion_cambiada_falla(self):
        defs = dict(E.PWT_VARIABLES, rtfpna="TFP at constant national prices (2030=1)")
        with self.assertRaises(E.EstructuralError):
            E.parse_pwt(_pwt(defs))


class Anual(unittest.TestCase):
    def test_periodos_y_titular(self):
        import frescura as F
        import titulares as T
        s = pd.Series([1.04, 0.97], index=pd.to_datetime(["2022-01-01", "2023-01-01"]))
        self.assertEqual(T.frecuencia(s.index), "anual")
        self.assertEqual(T.periodo(s.index[-1], "anual", 2026), "2023")
        self.assertEqual(T.cambio(s, "índice", "interanual", "anual")["ref"], "2022")
        p = F.periodo_de(pd.Timestamp("2023-01-01"), "anual")
        self.assertEqual(F.texto_periodo(p), "2023")
        self.assertEqual(F.periodo_desde_str(F.periodo_str(p)), p)

    def test_descarga_con_el_primer_dia_del_anio(self):
        import descargas as D
        df = pd.DataFrame({"fecha": pd.to_datetime(["2022-12-31", "2023-12-31"]), "valor": [1.0, 2.0]})
        self.assertEqual(D.csv_serie(df, "anual"), "fecha,valor\n2022-01-01,1.0\n2023-01-01,2.0\n")


    def test_rotulos_del_eje_con_el_anio(self):
        import dashboard
        sj = {"full_dates": ["1954-01-01T00:00:00", "1955-01-01T00:00:00", "1956-01-01T00:00:00"],
              "full_x": ["01/54", "01/55", "01/56"], "x": ["01/55", "01/56"]}
        r = dashboard._rotulos_anuales(sj)
        self.assertEqual(r["full_x"], ["1954", "1955", "1956"])
        self.assertEqual(r["x"], ["1955", "1956"])
        mensual = {"full_dates": ["2026-01-01", "2026-02-01"], "full_x": ["01/26", "02/26"]}
        self.assertEqual(dashboard._rotulos_anuales(mensual)["full_x"], ["01/26", "02/26"])

if __name__ == "__main__":
    unittest.main()
