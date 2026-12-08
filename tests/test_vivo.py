"""Datos de mercado en rueda (ronda post-Twitter, Bloque 5, vivo.py). En Python: feriados, sello, bases de las acciones
y que cada panel publique lo que necesita el JS. Con Playwright (se saltea si no está): la librería JS (`Vivo`) da los
mismos números que Python con los mismos flujos (TIR, MD, convexidad, pagos simples, flujos con cupón, Nelson-Siegel,
días hábiles, horario de rueda)."""
import json
import sys
import unittest
from datetime import date
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

try:
    from playwright.sync_api import sync_playwright
except ImportError:   # pragma: no cover
    sync_playwright = None

import acciones  # noqa: E402
import bonos_usd  # noqa: E402
import calendario_indec as C  # noqa: E402
import curva_pesos  # noqa: E402
import fuentes_mercados as fm  # noqa: E402
import vivo  # noqa: E402

FERIADOS = {date(2026, 12, 7), date(2026, 12, 8), date(2026, 12, 25), date(2026, 12, 26)}   # 26/12 es sábado
# Flujo tipo GD30 (cupón y amortización semestral, por 100 VN original)
FLUJOS = [(pd.Timestamp("2027-01-09"), 4.6), (pd.Timestamp("2027-07-09"), 4.5), (pd.Timestamp("2028-01-09"), 8.4),
          (pd.Timestamp("2028-07-09"), 8.3), (pd.Timestamp("2029-01-09"), 8.2), (pd.Timestamp("2029-07-09"), 8.1),
          (pd.Timestamp("2030-01-09"), 8.0), (pd.Timestamp("2030-07-09"), 7.9)]


class TestPython(unittest.TestCase):
    def test_feriados(self):
        self.assertEqual(vivo.feriados(FERIADOS, date(2026, 12, 4), 30), ["2026-12-07", "2026-12-08", "2026-12-25"])

    def test_sello(self):
        h = vivo.html_sello("2026-12-04")
        self.assertIn('class="vivo-sello"', h)
        self.assertIn(">Cierre del vie 04/12<", h)
        self.assertIn('data-en="Close of Fri 04/12"', h)
        self.assertIn(">Precios del 04/12/2026, 13:05<", vivo.html_sello("2026-12-04", "Precios del 04/12/2026, 13:05", "x"))

    def test_bases_acciones(self):
        idx = pd.to_datetime(["2025-12-30", "2026-11-03", "2026-11-27", "2026-11-30", "2026-12-01", "2026-12-02",
                              "2026-12-03", "2026-12-04"])
        s = pd.Series([50.0, 80, 90, 91, 92, 93, 94, 100], index=idx)
        fx = {"mep": pd.Series([1000.0, 1500.0], index=pd.to_datetime(["2025-12-30", "2026-11-01"])),
              "ccl": pd.Series([1100.0], index=pd.to_datetime(["2025-12-01"]))}
        b = acciones.bases_vivo(s, fx, date(2026, 12, 9))
        self.assertEqual(b["d"], {"ars": 100.0, "mep": 1500.0, "ccl": 1100.0})     # el cierre del vie 04/12
        self.assertEqual(b["s"]["ars"], 91.0)                                     # 5 ruedas antes de la del 09/12
        self.assertEqual(b["m"]["ars"], 80.0)                                     # último cierre <= 09/11
        self.assertEqual(b["a"], {"ars": 50.0, "mep": 1000.0, "ccl": 1100.0})     # cierre de 2025
        self.assertEqual(acciones.bases_vivo(s, fx, None), {})
        self.assertEqual(acciones.bases_vivo(s, fx, date(2026, 12, 4)), {})       # la rueda ya está en la serie

    def test_bases_con_salto_sin_ajustar(self):
        idx = pd.bdate_range("2026-11-20", "2026-12-04")
        s = pd.Series([1000.0] * (len(idx) - 3) + [100.0, 101.0, 102.0], index=idx)   # salto del −90% sin ajustar
        b = acciones.bases_vivo(s, {}, date(2026, 12, 9))
        self.assertIsNotNone(b["d"])
        self.assertIsNone(b["m"])                                                 # cruza el salto: sin dato

    def test_paneles_incluyen_la_libreria(self):
        for h in (bonos_usd.html({"fecha": "2026-12-04", "liquidacion": "2026-12-09", "mep": 1500.0, "filas": [{"ticker": "GD30"}],
                                  "curvas": {}, "spreads": {}, "tramos": {}, "faltan": [], "cruces": []}),):
            self.assertIn("window.Vivo", h)
            self.assertIn("Vivo.iniciar", h)
            self.assertIn('class="vivo-sello"', h)
            self.assertIn(vivo.NOTA_ES[:40], h)


@unittest.skipIf(sync_playwright is None, "Playwright no está instalado")
class TestJS(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.pw = sync_playwright().start()
        cls.br = cls.pw.chromium.launch()
        cls.pg = cls.br.new_page()
        cls.pg.set_content("<!DOCTYPE html><html><body></body></html>")
        cls.pg.add_script_tag(content=vivo.JS.replace("<script>", "").replace("</script>", ""))

    @classmethod
    def tearDownClass(cls):
        cls.br.close()
        cls.pw.stop()

    def js(self, expr, *args):
        return self.pg.evaluate(f"(a) => {expr}", list(args))

    def test_tir_md_cvx_como_python(self):
        fl = [[f.strftime("%Y-%m-%d"), c] for f, c in FLUJOS]
        for precio in (55.0, 62.5, 70.0):
            liq = pd.Timestamp("2026-12-09")
            r = self.js("Vivo.metricas(a[0], a[1], a[2])", precio, "2026-12-09", fl)
            tir = fm.tir_efectiva(precio, liq, FLUJOS)
            self.assertAlmostEqual(r["tir"], tir, places=6)
            self.assertAlmostEqual(r["md"], fm.duracion_modificada(tir, liq, FLUJOS), places=6)
            self.assertAlmostEqual(r["cvx"], bonos_usd.convexidad(tir, liq, FLUJOS), places=6)
        self.assertIsNone(self.js("Vivo.tir(a[0], a[1], a[2])", 0, "2026-12-09", fl))

    def test_pesos_como_python(self):
        m = self.js("Vivo.simple(a[0], a[1], a[2], a[3])", 161.1, 140.25, "2026-12-09", "2027-01-15")
        py = curva_pesos.metricas(161.1, 140.25, date(2026, 12, 9), date(2027, 1, 15))
        for k in ("dias", "tir", "tem", "tna"):
            self.assertAlmostEqual(m[k], py[k], places=8)
        fl = [(date(2027, 6, 30), 3.2), (date(2027, 12, 31), 3.2), (date(2028, 6, 30), 103.2)]
        r = self.js("Vivo.tirFlujos(a[0], a[1], a[2])", 98.0, "2026-12-09", [[d.isoformat(), x] for d, x in fl])
        self.assertAlmostEqual(r, curva_pesos.tir_flujos(98.0, fl, date(2026, 12, 9)), places=6)

    def test_nelson_siegel_como_python(self):
        md = [0.4, 1.2, 2.1, 3.0, 4.4, 5.6, 6.8]
        tir = [8.1, 9.4, 10.2, 10.9, 11.3, 11.6, 11.8]
        js = self.js("Vivo.ns(a[0], a[1])", md, tir)
        py = bonos_usd.nelson_siegel(md, tir)
        self.assertEqual(js["tau"], py["tau"])
        for a, b in zip(js["y"], py["y"]):
            self.assertAlmostEqual(a, b, places=2)
        self.assertIsNone(self.js("Vivo.ns(a[0], a[1])", md[:3], tir[:3]))

    def test_dias_habiles_y_rueda(self):
        fer = sorted(d.isoformat() for d in FERIADOS)
        for d in (date(2026, 12, 4), date(2026, 12, 9), date(2026, 12, 24)):
            self.assertEqual(self.js("Vivo.sumarHabiles(a[0], 1, a[1])", d.isoformat(), fer),
                             C.sumar_dias_habiles(d, 1, FERIADOS).isoformat())
        casos = [("2026-12-09", 11 * 60, True), ("2026-12-09", 17 * 60 + 10, True), ("2026-12-09", 10 * 60 + 59, False),
                 ("2026-12-09", 17 * 60 + 11, False), ("2026-12-08", 13 * 60, False), ("2026-12-12", 13 * 60, False)]
        for f, m, esperado in casos:
            self.assertEqual(self.js("Vivo.enRueda(a[0], {fecha:a[1], min:a[2]})", fer, f, m), esperado, (f, m))

    def test_fecha_ar_de_dolarapi(self):
        # DolarApi informa en UTC: las 01:30 UTC del 09/12 son las 22:30 del 08/12 en Argentina
        self.assertEqual(self.js("Vivo.fechaAR(a[0])", "2026-12-09T01:30:00.000Z"), "2026-12-08")
        self.assertEqual(self.js("Vivo.fechaAR(a[0])", "2026-12-04T18:55:00.000Z"), "2026-12-04")


if __name__ == "__main__":
    unittest.main()
