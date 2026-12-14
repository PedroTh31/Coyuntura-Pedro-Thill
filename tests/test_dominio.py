"""Dominio propio (infra de lanzamiento, Bloque 2, 14/12/2026): una sola URL en sitio, mail y docs/CNAME."""
import unittest
from pathlib import Path

import enviar_mail
import sitio

RAIZ = Path(__file__).resolve().parent.parent


class TestDominio(unittest.TestCase):
    def test_url_unica(self):
        self.assertEqual(sitio.URL_SITIO, "https://radareconomico.com.ar/")
        self.assertEqual(enviar_mail.DASHBOARD_URL, sitio.URL_SITIO)
        self.assertEqual(enviar_mail.DOMINIO_VISIBLE, sitio.DOMINIO_VISIBLE)

    def test_visible_es_el_mismo_dominio(self):
        self.assertEqual(sitio.DOMINIO_VISIBLE, "radAReconomico.com.ar")
        self.assertEqual(sitio.DOMINIO_VISIBLE.lower(), "radareconomico.com.ar")

    def test_cname(self):
        self.assertEqual((RAIZ / "docs" / "CNAME").read_text(encoding="utf-8").strip(), "radareconomico.com.ar")

    def test_pie(self):
        pie = sitio.pie_sitio("./")
        self.assertIn('<a href="https://radareconomico.com.ar/">radAReconomico.com.ar</a>', pie)


if __name__ == "__main__":
    unittest.main()
