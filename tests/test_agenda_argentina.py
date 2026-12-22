"""Agenda, Bloque 3b (ronda Twitter): informes del BCRA, resultado fiscal y recaudación (Hacienda), reporte mensual de
la deuda (Finanzas) y organismos sin calendario verificable. Fixtures reales (tests/fixtures/cal_*), sin red."""
import sys
import unittest
from collections import Counter
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import cal_bcra  # noqa: E402
import cal_deuda  # noqa: E402
import cal_hacienda  # noqa: E402
import calendario_externo as X  # noqa: E402
import calendario_indec as C  # noqa: E402
import i18n  # noqa: E402
import pagina_calendario as P  # noqa: E402

FIX = Path(__file__).resolve().parent / "fixtures"
CFG = C.cargar_config()
ORGS = {o["id"]: o for o in X.organismos(CFG)}


def _leer(nombre):
    return (FIX / nombre).read_text(encoding="utf-8")


class TestBcraInformes(unittest.TestCase):
    def test_los_cuatro_de_coyuntura(self):
        ev = cal_bcra.parsear(_leer("cal_bcra_calendario_informes.html"), ORGS["bcra"])
        n = Counter(e["tipo"] for e in ev)
        # 12 del monetario; sobre Bancos y mercado de cambios con sus dos grafías (11 + 1); IEF 2
        self.assertEqual((n["monetario"], n["bancos"], n["cambiario"], n["ief"]), (12, 12, 12, 2))
        self.assertEqual((n["rem"], n["ipom"]), (11, 3))   # el fixture es del 09/11/2026

    def test_cada_tipo_tiene_su_pagina(self):
        for e in ORGS["bcra"]["eventos"]:
            self.assertTrue(e["url"].startswith("https://www.bcra.gob.ar/"), e["tipo"])


class TestHacienda(unittest.TestCase):
    def setUp(self):
        self.ev = cal_hacienda.parsear(_leer("cal_hacienda_calendario.html"), ORGS["hacienda"])

    def test_calendario_2026(self):
        self.assertEqual(Counter(e["tipo"] for e in self.ev), {"resultado_fiscal": 12, "recaudacion": 12})
        self.assertIn({"tipo": "resultado_fiscal", "fecha": "2026-12-17", "hora": None, "periodo": "noviembre"}, self.ev)
        self.assertIn({"tipo": "recaudacion", "fecha": "2026-01-02", "hora": None, "periodo": "diciembre"}, self.ev)

    def test_formato_desconocido_falla(self):
        with self.assertRaises(X.ExternoFormatoError):
            cal_hacienda.parsear("<html>sin calendario</html>", ORGS["hacienda"])
        with self.assertRaises(X.ExternoFormatoError):
            cal_hacienda.parsear('const holidays2027 = [{ "date": "02/01/2027", "label": "Algo de enero", '
                                 '"type": "Otro" }];', ORGS["hacienda"])


class TestDeuda(unittest.TestCase):
    def test_pdf_desde_la_pagina(self):
        pedidos = []
        ev, avisos = cal_deuda.bajar_anunciados(
            ORGS["deuda"], date(2026, 12, 6), bajar=lambda u: _leer("cal_deuda_datos_mensuales.html"),
            bajar_pdf=lambda u: pedidos.append(u) or (FIX / "cal_deuda_calendario_2026.pdf").read_bytes())
        self.assertEqual(pedidos, ["https://www.argentina.gob.ar/sites/default/files/calendario_de_publicaciones_2026.pdf"])
        self.assertEqual((len(ev), avisos), (12, []))
        self.assertEqual(ev[-1], {"tipo": "deuda_mensual", "fecha": "2026-12-15", "hora": "16:00", "periodo": "noviembre"})
        self.assertEqual(ev[1]["fecha"], "2026-02-18")

    def test_texto_incompleto_falla(self):
        with self.assertRaises(X.ExternoFormatoError):
            cal_deuda.parsear_texto("Calendario de publicaciones 2026: reporte mensual de la deuda pública\n"
                                    "Enero 15 31/12/2025\n", ORGS["deuda"])


class TestEventos(unittest.TestCase):
    def test_titulo_con_periodo_link_y_hora(self):
        cache = {"anunciados": {
            "hacienda": {"eventos": [{"tipo": "resultado_fiscal", "fecha": "2026-12-17", "hora": None, "periodo": "noviembre"}]},
            "deuda": {"eventos": [{"tipo": "deuda_mensual", "fecha": "2026-12-15", "hora": "16:00", "periodo": "noviembre"}]},
            "bcra": {"eventos": [{"tipo": "monetario", "fecha": "2026-12-09", "hora": None}]}}, "publicados": {}}
        ev = {e["org"]: e for e in X.eventos(cache, CFG, date(2026, 12, 6))}
        self.assertEqual((ev["hacienda"]["titulo"], ev["hacienda"]["link"], ev["hacienda"]["en_mail"]),
                         ("Resultado fiscal de noviembre", "https://www.argentina.gob.ar/economia/sechacienda/noticias", True))
        self.assertEqual((ev["deuda"]["titulo"], ev["deuda"]["hora_txt"], ev["deuda"]["organismo"]),
                         ("Reporte mensual de la deuda pública de noviembre", "16:00 AR", "Finanzas"))
        self.assertEqual(ev["bcra"]["link"], "https://www.bcra.gob.ar/informe-monetario-mensual/")

    def test_todo_evento_con_link(self):
        # sin página propia ni url del tipo: el calendario oficial del organismo
        cache = {"anunciados": {"fed": {"eventos": [{"tipo": "decision", "fecha": "2026-12-09", "hora": "14:00"}]}},
                 "publicados": {}}
        ev = X.eventos(cache, CFG, date(2026, 12, 6))[0]
        self.assertEqual(ev["link"], "https://www.federalreserve.gov/monetarypolicy/fomc.htm")   # dic-26: no el calendario


class TestPagina(unittest.TestCase):
    def test_sin_calendario_verificable(self):
        h = P._sin_calendario_externo(CFG)
        self.assertIn('<a href="https://www.bls.gov/schedule/">BLS (EE.UU.: CPI y empleo)</a>: su calendario bloquea las '
                      'descargas automáticas; el CPI y el empleo aparecen en la agenda', h)
        self.assertIn("Secretaría de Comercio", h)
        self.assertNotIn("buscador-de-comunicaciones", h)   # Bloque 0.8: las comunicaciones ya se muestran al publicarse
        self.assertEqual(P._sin_calendario_externo({}), "")

    def test_grupos_y_tipos(self):
        grupos = [g for g, _, _ in P.GRUPOS]
        self.assertIn("hacienda", grupos)
        self.assertIn("deuda", grupos)
        self.assertEqual((P.TIPO_DE["hacienda"], P.TIPO_DE["deuda"]), ("datos", "datos"))

    def test_titulos_en_ingles(self):
        for o in ("bcra", "hacienda", "deuda"):
            for e in ORGS[o]["eventos"]:
                base = e["titulo"].replace(" de {periodo}", "")
                self.assertIsNotNone(i18n.traducir(base), base)


class TestLinkEnIngles(unittest.TestCase):
    def test_data_en_va_en_el_link(self):
        # data-en reemplaza el texto del elemento en inglés: si estuviera en el <span>, se perdía el <a>
        h = P._item_mes({"externo": True, "titulo": "Pagos de deuda: vencen T15E7", "titulo_en": "Debt payments: maturing: T15E7",
                         "url": "https://x/pagos/", "hora": "", "estado_ext": "fijo", "organismo": "Deuda", "org": "pagos"})
        self.assertIn('<span><a href="https://x/pagos/" data-en="Debt payments: maturing: T15E7">Pagos de deuda: vencen T15E7</a></span>', h)


if __name__ == "__main__":
    unittest.main()
