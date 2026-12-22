"""Vencimientos en dólares con monto total y deuda por acreedor (mejoras de Norberto, Bloque 3). Sin red."""
import io
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import deuda_tenedores as D  # noqa: E402
import pagos as P  # noqa: E402

# Texto real del informe del 2.º trimestre de 2026 (presentacion_grafica_2do_trim_26.pdf), recortado: el índice
# (donde "por Acreedor" aparece primero, sin fechas) y el cuadro.
TEXTO = (
    "Índice\n2 Evolución de la Deuda Bruta\n3 Deuda Bruta por Acreedor y Residencia\n4 Deuda Bruta por Moneda\n"
    "Notas Metodológicas\n del último día hábil (Com. 3500 del BCRA) del período 31-12-2025 \n"
    "Deuda Bruta por\nAcreedor y Residencia\nDeuda Bruta de la Administración Central por acreedor\n3\n"
    "31-12-2025 30-06-2026\nCapítulo 3\n(título)\n"
    "Agencias del Sector Público 200.249 44,0% 34,4% 29,3% 197.213 41,6% 29,7% 28,0% -3.036 -1,5%\n"
    "Sector Privado 155.468 34,2% 26,7% 22,8% 177.738 37,5% 26,8% 25,2% 22.270 14,3%\n"
    "99.360 21,8% 17,1% 14,5% 99.247 20,9% 14,9% 14,1% -112 -0,1%\nMultilaterales y Bilaterales\n"
    "Total Deuda Pública Bruta 455.077 100% 78,1% 66,6% 474.198 100% 71,4% 67,3% 19.121 4,2%\n")

HTML = ('<a href="blank:#/sites/default/files/deuda_publica_31-03-2026.xlsx">x</a>'
        '<a href="/sites/default/files/deuda_publica_30-06-2026_0.xlsx">x</a>'
        '<a href="/sites/default/files/presentacion_grafica_1er_trim_26.pdf">x</a>'
        '<a href="/sites/default/files/presentacion_grafica_2do_trim_26.pdf">x</a>')


def _xlsx(filas):
    import openpyxl
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = D.HOJA_VN
    ws.append(["TÍTULOS PÚBLICOS EMITIDOS EN MONEDA EXTRANJERA"])
    ws.append(["DATOS AL 30/06/2026"])
    ws.append(["Denominación", "Moneda", "Valor nominal original en circulación (miles)"])
    for f in filas:
        ws.append(f)
    b = io.BytesIO()
    wb.save(b)
    return b.getvalue()


class TestFinanzas(unittest.TestCase):
    def test_acreedores_salta_el_indice(self):
        a = D.parsear_acreedores(TEXTO)
        self.assertEqual(a["fecha"], "2026-06-30")
        self.assertEqual((a["privado"]["musd"], a["privado"]["pct"]), (177738.0, 37.5))
        self.assertEqual((a["publico"]["musd"], a["publico"]["pct"]), (197213.0, 41.6))
        self.assertEqual(a["total"]["musd"], 474198.0)

    def test_acreedores_formato_desconocido(self):
        with self.assertRaises(D.FinanzasFormatoError):
            D.parsear_acreedores(TEXTO.replace("Sector Privado 155", "Privados 155"))

    def test_links_del_trimestre_mas_reciente(self):
        ln = D.links(HTML)
        self.assertEqual(ln["fecha"], "2026-06-30")
        self.assertTrue(ln["xlsx"].endswith("deuda_publica_30-06-2026_0.xlsx"))
        self.assertTrue(ln["pdf"].endswith("presentacion_grafica_2do_trim_26.pdf"))
        with self.assertRaises(D.FinanzasFormatoError):   # Excel y informe de trimestres distintos
            D.links(HTML.replace("2do_trim_26", "3er_trim_25"))

    def test_vn_por_ley_y_vencimiento(self):
        filas = [["BONO GLOBAL/U$S/STEP UP/09-07-2030", "USD", 13587431.0],
                 ["BONO R.A./U$S/STEP UP/09-07-2030", "USD", 13091800.0],
                 ["BONTE/U$S/6,00%/29-10-2027", "USD", 2000370.0],
                 ["LETRA/$/CER/30-06-2027", "ARS", 5.0]]
        filas += [[f"BONO GLOBAL/U$S/STEP UP/09-07-20{40 + k}", "USD", 1.0] for k in range(8)]
        vn = D.parsear_vn(_xlsx(filas))
        self.assertEqual(vn["fecha"], "2026-06-30")
        self.assertFalse(any("LETRA" in t["denominacion"] for t in vn["titulos"]))
        m = D.vn_por_ticker(vn["titulos"], [{"ticker": "GD30", "ley": "NY", "vencimiento": "2030-07-09"},
                                            {"ticker": "AL30", "ley": "ARG", "vencimiento": "2030-07-09"},
                                            {"ticker": "AO27", "ley": "ARG", "vencimiento": "2027-10-29"},
                                            {"ticker": "AO29", "ley": "ARG", "vencimiento": "2029-01-31"}])
        self.assertEqual(m, {"GD30": 13587431.0, "AL30": 13091800.0, "AO27": 2000370.0})

    def test_pocos_titulos_falla(self):
        with self.assertRaises(D.FinanzasFormatoError):
            D.parsear_vn(_xlsx([["BONO GLOBAL/U$S/STEP UP/09-07-2030", "USD", 1.0]]))


class TestMontos(unittest.TestCase):
    TEN = {"fecha": "2026-06-30", "acreedores": D.parsear_acreedores(TEXTO),
           "titulos": [{"denominacion": "BONO GLOBAL/U$S/STEP UP/09-07-2030", "ley": "NY", "vencimiento": "2030-07-09",
                        "vno_miles": 13587431.0}]}

    def _ev(self):
        return [{"fecha": "2027-01-09", "ticker": "GD30", "familia": "Globales", "moneda": "usd", "concepto": "renta_amortizacion",
                 "renta": 0.24, "amortizacion": 8.0, "monto": 8.24, "ley": "NY", "vencimiento_final": "2030-07-09"},
                {"fecha": "2027-01-09", "ticker": "AL30", "familia": "Bonares", "moneda": "usd", "concepto": "renta_amortizacion",
                 "renta": 0.24, "amortizacion": 8.0, "monto": 8.24, "ley": "ARG", "vencimiento_final": "2030-07-09"},
                {"fecha": "2027-01-15", "ticker": "BPOA7", "familia": "Bopreales", "moneda": "usd", "concepto": "renta",
                 "renta": 2.5, "amortizacion": 0.0, "monto": 2.5, "ley": None, "vencimiento_final": "2027-10-31"},
                {"fecha": "2027-01-29", "ticker": "S29E7", "familia": "Tasa fija", "moneda": "ars", "concepto": "vencimiento", "monto": 121.5}]

    def test_monto_total_por_pago_y_mes(self):
        ev = self._ev()
        r = P.agregar_montos(ev, self.TEN)
        gd = ev[0]
        self.assertAlmostEqual(gd["amort_musd"], 1087.0, places=1)    # 13.587.431 miles × 8 / 100
        self.assertAlmostEqual(gd["total_musd"], 1119.6, places=1)
        self.assertNotIn("total_musd", ev[1])                         # AL30 sin VN en la tabla
        self.assertEqual(r["sin_vn"], ["AL30"])                       # los Bopreales (BCRA) no se cuentan
        self.assertEqual([m["mes"] for m in r["por_mes"]], ["2027-01"])
        self.assertAlmostEqual(r["por_mes"][0]["total"], 1119.6, places=1)

    def test_sin_datos_de_finanzas(self):
        self.assertIsNone(P.agregar_montos(self._ev(), None))

    def test_agenda_con_total_y_html(self):
        ev = self._ev()
        r = P.agregar_montos(ev, self.TEN)
        ag = P.eventos_agenda({"eventos": ev}, "https://x/pagos/")
        dia = next(a for a in ag if a["fecha"] == "2027-01-09")
        self.assertIn("USD 1.120 M en total", dia["titulo"])
        self.assertIn("USD 1,120 M in total", dia["titulo_en"])
        h = P.html_resumen(r)
        self.assertIn("37,5%", h)
        self.assertIn("no publica la tenencia bono por bono", h)
        self.assertEqual(P.html_resumen(None), "")


if __name__ == "__main__":
    unittest.main()
