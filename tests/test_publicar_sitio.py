"""Bloque 9 post-Twitter: chequeo de docs/ antes de publicarlo en el repo público. Sin red."""
import os
import sys
import tempfile
import re
import unittest
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import publicar_sitio  # noqa: E402
import sitio  # noqa: E402


class TestChequear(unittest.TestCase):
    def _carpeta(self, archivos: dict) -> Path:
        d = Path(tempfile.mkdtemp())
        for rel, txt in archivos.items():
            f = d / rel
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_text(txt, encoding="utf-8")
        return d

    def test_sitio_limpio_pasa(self):
        d = self._carpeta({"index.html": "<p>Hola</p>", "datos/x.csv": "fecha,valor\n", "i18n/en.js": "var a=1;"})
        self.assertEqual(publicar_sitio.chequear(d, env={}), [])

    def test_codigo_y_ocultos_no_pasan(self):
        d = self._carpeta({"run.py": "x", "PROMPT_x.md": "x", ".env": "A=1", "index.html": "ok"})
        p = " ".join(publicar_sitio.chequear(d, env={}))
        self.assertIn("run.py", p)
        self.assertIn("PROMPT_x.md", p)
        self.assertIn(".env", p)

    def test_tokens_y_mails_no_pasan(self):
        d = self._carpeta({"a.html": "ghp_" + "a" * 36, "b.html": "eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxMjM0NTY3ODkw.x",
                           "c.html": "escribime a alguien@ejemplo.com"})
        p = publicar_sitio.chequear(d, env={})
        self.assertEqual(len(p), 3)

    def test_valor_de_un_secret_no_pasa(self):
        d = self._carpeta({"a.csv": "valor,clave-secreta-123"})
        p = publicar_sitio.chequear(d, env={"GMAIL_APP_PASSWORD": "clave-secreta-123"})
        self.assertTrue(p and "secret" in p[0])
        self.assertNotIn("clave-secreta-123", " ".join(p))   # el aviso no imprime el valor

    def test_el_pie_no_linkea_al_repo(self):
        pie = sitio.pie_sitio("../")
        self.assertNotIn("github.com", pie)
        self.assertEqual(re.findall(r"[\w.]+@[\w.]+", pie), [sitio.MAIL_CONTACTO])   # sólo el de contacto


if __name__ == "__main__":
    unittest.main()
