"""Agenda, Bloque 3c (ronda Twitter): PBI y PCE de la BEA (suscripción .ics oficial) y ventas minoristas de la Census.
Fixtures reales del 06/12/2026 (tests/fixtures/cal_bea_*, cal_census_*), sin red."""
import sys
import unittest
from collections import Counter
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import cal_eeuu  # noqa: E402
import calendario_externo as X  # noqa: E402
import calendario_indec as C  # noqa: E402
import pagina_calendario as P  # noqa: E402

FIX = Path(__file__).resolve().parent / "fixtures"
CFG = C.cargar_config()
ORGS = {o["id"]: o for o in X.organismos(CFG)}


def _leer(nombre):
    return (FIX / nombre).read_text(encoding="utf-8")


class TestBea(unittest.TestCase):
    def setUp(self):
        self.ev = cal_eeuu.parsear_bea(_leer("cal_bea_schedule.ics"), ORGS["bea"])

    def test_pbi_nacional_todas_las_estimaciones(self):
        pbi26 = [(e["fecha"], e["periodo"]) for e in self.ev if e["tipo"] == "pbi" and e["fecha"].startswith("2026")]
        self.assertEqual(len(pbi26), 13)   # 3 por trimestre + la actualizada del 3T-2025 (22/01)
        self.assertIn(("2026-05-28", "1T-2026, segunda estimación"), pbi26)   # "GDP (Second Estimate) and Corporate Profits"
        self.assertIn(("2026-12-23", "3T-2026, tercera estimación"), pbi26)

    def test_sin_pbi_por_estado_ni_condado(self):
        self.assertNotIn("2026-12-02", [e["fecha"] for e in self.ev])   # "GDP by County and Personal Income by County"

    def test_pce_y_hora_del_este(self):
        pce = [e for e in self.ev if e["tipo"] == "pce"]
        self.assertIn({"tipo": "pce", "fecha": "2026-12-23", "hora": "08:30", "periodo": "noviembre de 2026",
                       "periodo_en": "November 2026"}, pce)
        self.assertIn("octubre y noviembre de 2025", [e["periodo"] for e in pce])
        # 22/01/2026 15:00 UTC = 10:00 ET (invierno)
        self.assertIn(("2026-01-22", "10:00"), [(e["fecha"], e["hora"]) for e in pce])

    def test_formato_desconocido_falla(self):
        with self.assertRaises(X.ExternoFormatoError):
            cal_eeuu.parsear_bea("<html></html>", ORGS["bea"])


class TestCensus(unittest.TestCase):
    def test_dos_anios(self):
        paginas = {"https://www.census.gov/economic-indicators/calendar-listview-2026.html": "cal_census_listview_2026.html"}
        pedidos = []

        def bajar(u):
            pedidos.append(u)
            return _leer(paginas.get(u, "cal_census_listview.html"))
        ev, _ = cal_eeuu.bajar_census(ORGS["census"], date(2026, 12, 6), bajar=bajar)
        self.assertEqual(Counter(e["fecha"][:4] for e in ev), {"2026": 13, "2027": 12})
        self.assertIn({"tipo": "ventas_minoristas", "fecha": "2026-12-16", "hora": "08:30", "periodo": "noviembre de 2026",
                       "periodo_en": "November 2026"}, ev)
        self.assertIn("https://www.census.gov/economic-indicators/calendar-listview-2026.html", pedidos)

    def test_pagina_ajena_falla(self):
        with self.assertRaises(X.ExternoFormatoError):
            cal_eeuu.parsear_census("<html>otra cosa</html>", ORGS["census"])


class TestEventos(unittest.TestCase):
    def test_titulos_hora_ar_y_fuera_del_mail(self):
        cache = {"anunciados": {"bea": {"eventos": [{"tipo": "pbi", "fecha": "2026-12-23", "hora": "08:30",
                                                     "periodo": "3T-2026, tercera estimación",
                                                     "periodo_en": "Q3 2026, third estimate"}]}}, "publicados": {}}
        e = X.eventos(cache, CFG, date(2026, 12, 6))[0]
        self.assertEqual((e["titulo"], e["titulo_en"]), ("PBI de EE.UU.: 3T-2026, tercera estimación",
                                                          "US GDP: Q3 2026, third estimate"))
        self.assertEqual((e["hora_txt"], e["en_mail"], e["link"]),
                         ("10:30 AR (08:30 ET)", False, "https://www.bea.gov/data/gdp/gross-domestic-product"))

    def test_grupos(self):
        self.assertEqual((P.TIPO_DE["bea"], P.TIPO_DE["census"]), ("datos", "datos"))
        self.assertIn("ISM (EE.UU.)", P._sin_calendario_externo(CFG))


if __name__ == "__main__":
    unittest.main()
