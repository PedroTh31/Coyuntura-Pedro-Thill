"""Bloque 3d: Copom (Brasil) y Banxico (México), con fixtures reales bajadas el 06/12/2026."""
import os
import unittest
from datetime import date

import yaml

import cal_latam as L
import calendario_externo as X

FIX = os.path.join(os.path.dirname(__file__), "fixtures")


def _leer(n, modo="r"):
    with open(os.path.join(FIX, n), modo, **({} if "b" in modo else {"encoding": "utf-8"})) as f:
        return f.read()


def _org(oid):
    with open("calendario.yaml", encoding="utf-8") as f:
        return next(o for o in yaml.safe_load(f)["externos"] if o["id"] == oid)


class TestCopom(unittest.TestCase):
    def test_decision_es_el_ultimo_dia_de_cada_reunion(self):
        d = [e["fecha"] for e in L.decisiones_copom(_leer("cal_copom_reunioes.ics")) if e["fecha"] >= "2026-11-01"]
        self.assertEqual(d, ["2026-11-04", "2026-12-09", "2027-01-27", "2027-03-17", "2027-04-28", "2027-06-16",
                             "2027-08-04", "2027-09-22", "2027-10-27", "2027-12-08"])

    def test_ocho_reuniones_por_anio_sin_hora(self):
        d = L.decisiones_copom(_leer("cal_copom_reunioes.ics"))
        self.assertEqual(sum(e["fecha"].startswith("2027") for e in d), 8)
        self.assertTrue(all(e["hora"] is None for e in d))

    def test_actas_a_las_8(self):
        a = {e["fecha"]: e["hora"] for e in L.atas_copom(_leer("cal_copom_atas.ics"))}
        self.assertEqual(a["2026-12-15"], "08:00")
        self.assertEqual(a["2027-02-02"], "08:00")

    def test_formato_desconocido(self):
        with self.assertRaises(X.ExternoFormatoError):
            L.decisiones_copom("<html></html>")
        with self.assertRaises(X.ExternoFormatoError):
            L.decisiones_copom("BEGIN:VCALENDAR\nEND:VCALENDAR")

    def test_bajar(self):
        fx = {"Reuniões do Copom": _leer("cal_copom_reunioes.ics"), "Atas e Comunicados do Copom": _leer("cal_copom_atas.ics")}
        ev, avisos = L.bajar_copom(_org("copom"), date(2026, 12, 6), bajar_ics=fx.__getitem__)
        self.assertEqual({e["tipo"] for e in ev}, {"decision", "minutas"})
        self.assertEqual(avisos, [])


class TestBanxico(unittest.TestCase):
    def setUp(self):
        self.ev = L.parsear_pdf_banxico(_leer("cal_banxico_calendario_2026.pdf", "rb"))

    def test_decisiones_jueves_13h(self):
        d = [(e["fecha"], e["hora"]) for e in self.ev if e["tipo"] == "decision"]
        self.assertEqual([f for f, _ in d], ["2026-02-05", "2026-03-26", "2026-05-07", "2026-06-25", "2026-08-06",
                                             "2026-09-24", "2026-11-05", "2026-12-17"])
        self.assertTrue(all(h == "13:00" for _, h in d))
        self.assertTrue(all(date.fromisoformat(f).weekday() == 3 for f, _ in d))

    def test_minutas_sin_superindices_ni_informes(self):
        m = [e["fecha"] for e in self.ev if e["tipo"] == "minutas"]
        self.assertEqual(m, ["2026-01-08", "2026-02-19", "2026-04-09", "2026-05-21", "2026-07-09", "2026-08-20",
                             "2026-10-08", "2026-11-19"])
        self.assertNotIn("2026-02-26", m)   # informe trimestral
        self.assertNotIn("2026-06-10", m)   # reporte de estabilidad financiera

    def test_link_del_pdf(self):
        self.assertEqual(L.link_pdf_banxico(_leer("cal_banxico_anuncios.html")),
                         "https://www.banxico.org.mx/politica-monetaria/d/{3B4BDA5B-E7E8-E414-2066-DA0CB3F7C36F}.pdf")
        with self.assertRaises(X.ExternoFormatoError):
            L.link_pdf_banxico("<html><a href='x'>otra cosa</a></html>")

    def test_pdf_ajeno(self):
        with self.assertRaises(Exception):
            L.parsear_pdf_banxico(_leer("cal_deuda_calendario_2026.pdf", "rb"))


class TestYaml(unittest.TestCase):
    def test_fuera_del_mail_y_con_links(self):
        for oid in ("copom", "banxico"):
            o = _org(oid)
            self.assertIs(o["en_mail"], False)
            self.assertTrue(all(e["url"].startswith("https://") for e in o["eventos"]))

    def test_chile_sin_calendario(self):
        with open("calendario.yaml", encoding="utf-8") as f:
            sc = yaml.safe_load(f)["sin_calendario_externo"]
        self.assertIn("Banco Central de Chile", [s["organismo"] for s in sc])


if __name__ == "__main__":
    unittest.main()
