"""Ronda dic-26, Bloque 5: sección Informes (informes.py). Sin red."""
import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import dashboard  # noqa: E402
import informes as I  # noqa: E402
import sitio  # noqa: E402


def _md(titulo="Inflación de noviembre", fecha="2026-12-10", extra="", cuerpo="Texto."):
    return f"---\ntitulo: \"{titulo}\"\nfecha: {fecha}\nresumen: Resumen corto.\n{extra}---\n{cuerpo}\n"


class TestLeer(unittest.TestCase):
    def test_front_matter_y_defaults(self):
        inf = I.leer(_md(extra="tags: [precios, IPC]\n"), "coyuntura", Path("x.md"))
        self.assertEqual(inf.titulo, "Inflación de noviembre")
        self.assertEqual(inf.fecha, date(2026, 12, 10))
        self.assertEqual(inf.autor, sitio.AUTOR)
        self.assertEqual(inf.idioma, "es")
        self.assertEqual(inf.tags, ["precios", "IPC"])
        self.assertEqual(inf.slug, "2026-12-inflacion-de-noviembre")
        self.assertEqual(inf.ruta, "informes/coyuntura/2026-12-inflacion-de-noviembre/")
        self.assertEqual(inf.texto.strip(), "Texto.")

    def test_claves_con_acento_y_slug_propio(self):
        txt = "---\ntítulo: Hola\nfecha: 2026-12-01\nresumen: r\nslug: Mi URL\n---\nx"
        inf = I.leer(txt, "financiero", Path("x.md"))
        self.assertEqual((inf.titulo, inf.slug), ("Hola", "mi-url"))

    def test_errores(self):
        with self.assertRaises(I.InformeError):
            I.leer("sin front-matter", "coyuntura", Path("x.md"))
        with self.assertRaises(I.InformeError):
            I.leer("---\ntitulo: a\nfecha: 2026-12-01\n---\nx", "coyuntura", Path("x.md"))   # falta resumen
        with self.assertRaises(I.InformeError):
            I.leer(_md(fecha="23/12/2026"), "coyuntura", Path("x.md"))
        with self.assertRaises(I.InformeError):
            I.leer(_md(extra="idioma: pt\n"), "coyuntura", Path("x.md"))


class TestCargar(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.base = Path(self.tmp.name)
        (self.base / "coyuntura").mkdir()
        (self.base / "financiero").mkdir()

    def tearDown(self):
        self.tmp.cleanup()

    def _escribir(self, sec, nombre, txt):
        (self.base / sec / nombre).write_text(txt, encoding="utf-8")

    def test_publicables_orden_y_menu(self):
        self._escribir("coyuntura", "a.md", _md("Viejo", "2026-11-05"))
        self._escribir("coyuntura", "b.md", _md("Nuevo", "2026-12-20"))
        self._escribir("coyuntura", "c.md", _md("Futuro", "2027-01-05"))              # se publica ese día
        self._escribir("coyuntura", "d.md", _md("Borrador", "2026-12-01", "borrador: true\n"))
        self._escribir("coyuntura", "_ejemplo.md", _md("Plantilla"))
        self._escribir("coyuntura", "e.md", "roto")                                    # warning, afuera
        l = I.cargar(date(2026, 12, 23), self.base)
        self.assertEqual([i.titulo for i in l], ["Nuevo", "Viejo"])
        self.assertEqual(I.menu(l), [("coyuntura", "Coyuntura", "Macro")])             # financiero vacío: no va
        self.assertEqual(I.menu([]), [])
        self.assertEqual([i.titulo for i in I.cargar(date(2027, 1, 5), self.base)][0], "Futuro")

    def test_url_repetida(self):
        self._escribir("coyuntura", "a.md", _md("Mismo"))
        self._escribir("coyuntura", "b.md", _md("Mismo"))
        self.assertEqual(len(I.cargar(date(2026, 12, 23), self.base)), 1)

    def test_traduccion(self):
        self._escribir("financiero", "bonos.md", _md("Bonos", extra="traduccion: bonds\n"))
        self._escribir("financiero", "bonds.md", _md("Bonds", extra="idioma: en\ntraduccion: bonos\n"))
        l = I.cargar(date(2026, 12, 23), self.base)
        es = next(i for i in l if i.idioma == "es")
        self.assertEqual(es.par.titulo, "Bonds")
        self.assertIn('hreflang="en"', I.head_idioma(es, "../../../"))
        self.assertIn("?lang=en", I.head_idioma(es, "../../../"))


class TestMarkdown(unittest.TestCase):
    def test_marcas_de_graficos(self):
        html, g = I.a_html("Uno.\n\n{{grafico: inflacion-mensual, desde: 2023-12}}\n\n"
                           "{{ gráfico: riesgo-pais, desde: 2024, hasta: 2025-06-30 }}\n\n| a | b |\n|---|---|\n| 1 | 2 |")
        self.assertEqual(g, [{"slug": "inflacion-mensual", "desde": "2023-12-01"},
                             {"slug": "riesgo-pais", "desde": "2024-01-01", "hasta": "2025-06-30"}])
        self.assertIn("<!--GRAF0-->", html)
        self.assertIn("<!--GRAF1-->", html)
        self.assertIn("<table>", html)
        partes = I.texto_y_graficos(html)
        self.assertEqual(partes.count('data-no-i18n'), 2)   # el texto no se traduce; los gráficos quedan afuera

    def test_archivos_locales(self):
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "img.png").write_bytes(b"x")
            (Path(d) / "a.pdf").write_bytes(b"x")
            inf = I.leer(_md(extra="pdf: a.pdf\n"), "coyuntura", Path(d) / "inf.md")
            html = '<img src="img.png"><a href="https://x/y.png">x</a><img src="../fuera.png"><img src="no.png">'
            self.assertEqual(I.archivos_locales(html, inf), ["img.png", "a.pdf"])

    def test_compartir(self):
        inf = I.leer(_md(), "coyuntura", Path("x.md"))
        h = I.compartir(inf)
        self.assertIn("twitter.com/intent/tweet", h)
        self.assertIn("linkedin.com/sharing/share-offsite", h)
        self.assertIn("radareconomico.com.ar%2Finformes%2Fcoyuntura%2F2026-12-inflacion-de-noviembre", h)


class TestMenu(unittest.TestCase):
    def tearDown(self):
        sitio.INFORMES_MENU[:] = []

    def test_sin_informes_no_hay_menu(self):
        sitio.INFORMES_MENU[:] = []
        self.assertNotIn("Informes", sitio.nav_sitio("", ""))

    def test_con_informes(self):
        sitio.INFORMES_MENU[:] = [("financiero", "Financiero", "Markets")]
        nav = sitio.nav_sitio("../", "informes/financiero")
        self.assertIn("<summary>Informes</summary>", nav)
        self.assertIn('href="../informes/financiero/" class="activo" data-en="Markets"', nav)
        self.assertNotIn("informes/coyuntura", nav)


class TestPaginas(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.docs = Path(self.tmp.name)
        self.out_viejo = dashboard.OUT
        dashboard.OUT = self.docs

    def tearDown(self):
        dashboard.OUT = self.out_viejo
        sitio.INFORMES_MENU[:] = []
        self.tmp.cleanup()

    def test_informe_indices_y_sitemap(self):
        src = self.docs / "_src"
        src.mkdir()
        (src / "inf.md").write_text(_md(cuerpo="Hola.\n\n{{grafico: no-existe}}"), encoding="utf-8")
        inf = I.leer((src / "inf.md").read_text(encoding="utf-8"), "coyuntura", src / "inf.md")
        sitio.INFORMES_MENU[:] = I.menu([inf])
        I.generar([inf], docs=self.docs)
        pag = (self.docs / inf.ruta / "index.html").read_text(encoding="utf-8")
        self.assertIn("Gráfico no disponible: no-existe", pag)
        self.assertIn('property="og:type" content="article"', pag)
        self.assertIn("Resumen corto.", pag)
        self.assertIn("<summary>Informes</summary>", pag)
        indice = (self.docs / "informes" / "coyuntura" / "index.html").read_text(encoding="utf-8")
        self.assertIn("2026-12-inflacion-de-noviembre/", indice)
        self.assertFalse((self.docs / "informes" / "financiero").exists())
        (self.docs / "vieja").mkdir()
        (self.docs / "vieja" / "index.html").write_text('<meta http-equiv="refresh" content="0; url=x">', encoding="utf-8")
        sm = I.sitemap(self.docs, [inf])
        self.assertIn(f"<loc>{sitio.URL_SITIO}{inf.ruta}</loc><lastmod>2026-12-10</lastmod>", sm)
        self.assertNotIn("vieja/", sm)
        # el informe deja de publicarse: se borra su carpeta (y la sección, si queda vacía)
        I.generar([], docs=self.docs)
        self.assertFalse((self.docs / "informes").exists())


if __name__ == "__main__":
    unittest.main()
