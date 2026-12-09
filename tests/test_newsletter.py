"""Ronda post-Twitter, Bloque 4: newsletter con Google Forms (decisión de Pedro del 09/12/2026). Sin red."""
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import enviar_mail as E  # noqa: E402
import pagina_home  # noqa: E402
import sitio  # noqa: E402

YO = "remitente@example.com"
URL = "https://script.google.com/macros/s/ABC/exec"
TOKEN = "secreto-123"


class _Resp:
    def __init__(self, datos, status=200):
        self.datos, self.status = datos, status

    def raise_for_status(self):
        if self.status >= 400:
            raise RuntimeError(f"HTTP {self.status}")

    def json(self):
        return self.datos


class TestSuscriptores(unittest.TestCase):
    def test_sin_secrets_no_consulta(self):
        get = mock.Mock()
        with mock.patch.dict("os.environ", {}, clear=True):
            self.assertEqual(E.suscriptores(get), [])
        get.assert_not_called()

    def test_filtra_y_no_imprime_direcciones(self):
        get = mock.Mock(return_value=_Resp({"emails": ["Uno@Example.com", "no-es-mail", "dos@example.org", 5]}))
        with mock.patch.dict("os.environ", {"SUSCRIPTORES_URL": URL, "SUSCRIPTORES_TOKEN": TOKEN}), \
                mock.patch("builtins.print") as imprimir:
            r = E.suscriptores(get)
        self.assertEqual(r, ["uno@example.com", "dos@example.org"])
        self.assertEqual(get.call_args.kwargs["params"], {"token": TOKEN})
        salida = " ".join(str(a) for c in imprimir.call_args_list for a in c.args)
        for x in ("uno@", "dos@", TOKEN, URL):
            self.assertNotIn(x, salida)
        self.assertIn("Suscriptores de la hoja: 2", salida)

    def test_error_o_token_malo_manda_igual(self):
        for resp in (_Resp({"error": "token"}), _Resp({}, 500)):
            with mock.patch.dict("os.environ", {"SUSCRIPTORES_URL": URL, "SUSCRIPTORES_TOKEN": TOKEN}), \
                    mock.patch("builtins.print") as imprimir:
                self.assertEqual(E.suscriptores(mock.Mock(return_value=resp)), [])
            salida = " ".join(str(a) for c in imprimir.call_args_list for a in c.args)
            self.assertIn("se manda sólo a MAIL_TO", salida)
            self.assertNotIn(TOKEN, salida)

    def test_enviar_suma_mail_to_y_suscriptores_sin_repetir(self):
        smtp = mock.MagicMock()
        with mock.patch.dict("os.environ", {"GMAIL_USER": YO, "GMAIL_APP_PASSWORD": "x", "MAIL_TO": "a@example.com"}), \
                mock.patch("enviar_mail.smtplib.SMTP_SSL", return_value=smtp), \
                mock.patch("enviar_mail.suscriptores", return_value=["b@example.com", "a@example.com"]), \
                mock.patch("builtins.print"):
            E.enviar("<p>hola</p>")
        _, sobre, cuerpo = smtp.__enter__.return_value.sendmail.call_args.args
        self.assertEqual(sobre, [YO, "a@example.com", "b@example.com"])
        self.assertNotIn("b@example.com", cuerpo)   # copia oculta: sólo en el sobre


class TestLinks(unittest.TestCase):
    def test_sin_formulario_no_hay_suscribite(self):
        with mock.patch.object(sitio, "URL_SUSCRIBIRSE", ""):
            self.assertNotIn("Suscribite", sitio.pie_sitio("../"))
            self.assertNotIn('class="h-suscribite"', pagina_home.html([], [], None, "x"))

    def test_con_formulario(self):
        f = "https://docs.google.com/forms/d/e/XYZ/viewform"
        with mock.patch.object(sitio, "URL_SUSCRIBIRSE", f):
            self.assertIn(f'<a href="{f}" rel="noopener">Suscribite al mail diario</a>', sitio.pie_sitio("../"))
            self.assertIn("Suscribite →", pagina_home.html([], [], None, "x"))

    def test_baja_del_mail(self):
        b = "https://docs.google.com/forms/d/e/BAJA/viewform"
        with mock.patch.object(sitio, "URL_BAJA", b):
            self.assertIn(f'<a href="{b}"', E.armar_html([], [], [], baja=YO))
        with mock.patch.object(sitio, "URL_BAJA", ""):
            self.assertIn(f"mailto:{YO}?subject=Baja", E.armar_html([], [], [], baja=YO))


if __name__ == "__main__":
    unittest.main()
