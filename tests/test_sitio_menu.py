"""Menú del sitio (ronda post-Twitter, Bloque 0.3): Pulso + Macro, Mercados, Agenda y Datos desplegables."""
import sys
import unittest
from pathlib import Path

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import i18n  # noqa: E402
import sitio  # noqa: E402

CFG = yaml.safe_load((Path(__file__).resolve().parent.parent / "indicadores.yaml").read_text(encoding="utf-8"))
TEMAS_NAV = [(t["titulo"], t["slug"]) for t in CFG["temas"]]


class TestMenu(unittest.TestCase):
    def test_todo_tema_tiene_menu_explicito(self):
        for _, carpeta in TEMAS_NAV:
            self.assertIn(carpeta, sitio.MENU_DE, f"tema {carpeta} sin menú en sitio.MENU_DE")

    def test_reparto_aprobado(self):
        m = sitio.menu_temas(TEMAS_NAV)
        self.assertEqual([c for _, c in m["macro"]], sitio.ORDEN_MACRO)
        self.assertEqual([c for _, c in m["mercados"]], sitio.ORDEN_MERCADOS)
        self.assertEqual(m["agenda"], [("Calendario de pagos de deuda", "pagos")])
        self.assertEqual(m["mercados"][0], ("Hoy en el mercado", "mercados"))

    def test_html(self):
        h = sitio.nav_sitio("../", "Precios", TEMAS_NAV)
        self.assertTrue(h.startswith('<a href="../">Pulso</a>'))
        self.assertEqual(h.count('<details class="menu'), 4)
        self.assertIn('<details class="menu activo"><summary>Macro</summary>', h)
        self.assertIn('<a href="../precios/" class="activo">Precios</a>', h)
        for href in ("../coyuntura/", "../calendario/?vista=semana", "../calendario/?vista=mes", "../pagos/",
                     "../calendario/agenda.ics", "../descargas/", "../descargas/#diccionario", "../estado/", "../acerca/"):
            self.assertIn(f'href="{href}"', h)
        self.assertIn('<details class="menu activo"><summary>Datos</summary>', sitio.nav_sitio("../", sitio.NAV_DATOS))
        self.assertIn('<a href="./" class="activo">Pulso</a>', sitio.nav_sitio("", sitio.NAV_HOME))

    def test_rotulos_traducidos(self):
        h = sitio.nav_sitio("../", "", TEMAS_NAV)
        import re
        for t in re.findall(r">([^<>]+)</(?:a|summary)>", h):
            self.assertTrue(i18n.traducir(t.replace("&amp;", "&")), f"sin traducción: {t}")


if __name__ == "__main__":
    unittest.main()
