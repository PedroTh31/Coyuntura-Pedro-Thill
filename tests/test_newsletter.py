"""Ronda post-Twitter, Bloque 4: newsletter con Google Forms (decisión de Pedro del 09/12/2026). Sin red."""
import imaplib
import sys
import unittest
from datetime import datetime, timedelta, timezone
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
            self.assertEqual(E.suscriptores(get), {})
        get.assert_not_called()

    def test_filtra_y_no_imprime_direcciones(self):
        get = mock.Mock(return_value=_Resp({"emails": ["Uno@Example.com", "no-es-mail", "dos@example.org", 5]}))
        with mock.patch.dict("os.environ", {"SUSCRIPTORES_URL": URL, "SUSCRIPTORES_TOKEN": TOKEN}), \
                mock.patch("builtins.print") as imprimir:
            r = E.suscriptores(get)
        self.assertEqual(list(r), ["uno@example.com", "dos@example.org"])
        self.assertEqual(get.call_args.kwargs["params"], {"token": TOKEN})
        salida = " ".join(str(a) for c in imprimir.call_args_list for a in c.args)
        for x in ("uno@", "dos@", TOKEN, URL):
            self.assertNotIn(x, salida)
        self.assertIn("Suscriptores de la hoja: 2", salida)

    def test_error_o_token_malo_manda_igual(self):
        for resp in (_Resp({"error": "token"}), _Resp({}, 500)):
            with mock.patch.dict("os.environ", {"SUSCRIPTORES_URL": URL, "SUSCRIPTORES_TOKEN": TOKEN}), \
                    mock.patch("builtins.print") as imprimir:
                self.assertEqual(E.suscriptores(mock.Mock(return_value=resp)), {})
            salida = " ".join(str(a) for c in imprimir.call_args_list for a in c.args)
            self.assertIn("se manda sólo a MAIL_TO", salida)
            self.assertNotIn(TOKEN, salida)

    def test_enviar_suma_mail_to_y_suscriptores_sin_repetir(self):
        smtp = mock.MagicMock()
        with mock.patch.dict("os.environ", {"GMAIL_USER": YO, "GMAIL_APP_PASSWORD": "x", "MAIL_TO": "a@example.com"}), \
                mock.patch("enviar_mail.smtplib.SMTP_SSL", return_value=smtp), \
                mock.patch("enviar_mail.suscriptores", return_value={"b@example.com": None, "a@example.com": None}), \
                mock.patch("enviar_mail.bajas", return_value={}), \
                mock.patch("builtins.print"):
            E.enviar("<p>hola</p>")
        _, sobre, cuerpo = smtp.__enter__.return_value.sendmail.call_args.args
        self.assertEqual(sobre, [YO, "a@example.com", "b@example.com"])
        self.assertNotIn("b@example.com", cuerpo)   # copia oculta: sólo en el sobre


class TestAltasConFecha(unittest.TestCase):
    def test_lee_la_fecha_del_alta(self):
        get = mock.Mock(return_value=_Resp({"emails": ["uno@example.com", "dos@example.org"],
                                            "altas": {"uno@example.com": "2026-12-10T14:00:00.000Z"}}))
        with mock.patch.dict("os.environ", {"SUSCRIPTORES_URL": URL, "SUSCRIPTORES_TOKEN": TOKEN}), mock.patch("builtins.print"):
            r = E.suscriptores(get)
        self.assertEqual(r["uno@example.com"], datetime(2026, 12, 10, 14, tzinfo=timezone.utc))
        self.assertIsNone(r["dos@example.org"])


AR = timezone(timedelta(hours=-3))


class TestDestinatarios(unittest.TestCase):
    def test_suma_sin_repetir_y_valida(self):
        r = E.destinatarios("a@example.com, A@Example.com\nmal-mail", {"b@example.com": None, "a@example.com": None}, {})
        self.assertEqual(r, ["a@example.com", "b@example.com"])

    def test_baja_saca_de_mail_to_siempre(self):
        r = E.destinatarios("a@example.com,c@example.com", {}, {"a@example.com": datetime(2020, 1, 1, tzinfo=AR)})
        self.assertEqual(r, ["c@example.com"])

    def test_baja_posterior_al_alta_saca_anterior_no(self):
        alta = datetime(2026, 12, 10, 12, tzinfo=AR)
        subs = {"b@example.com": alta, "d@example.com": alta}
        bajas = {"b@example.com": alta + timedelta(days=1), "d@example.com": alta - timedelta(days=1)}
        self.assertEqual(E.destinatarios("", subs, bajas), ["d@example.com"])

    def test_suscriptor_sin_fecha_con_baja_sale(self):
        self.assertEqual(E.destinatarios("", {"b@example.com": None}, {"b@example.com": datetime(2026, 1, 1, tzinfo=AR)}), [])


class TestAsuntoBaja(unittest.TestCase):
    def test_variantes(self):
        for a in ("BAJA", "baja", "  Baja ", "Re: BAJA", "RE: Fwd: baja", "Rv: BAJA"):
            self.assertTrue(E.es_asunto_baja(a), a)
        for a in ("radAR · 14/12", "Re: radAR · 14/12", "Baja de tasas", "bajas", ""):
            self.assertFalse(E.es_asunto_baja(a), a)


def _encabezado(remitente, asunto, fecha):
    return f"From: {remitente}\r\nSubject: {asunto}\r\nDate: {fecha}\r\n\r\n".encode()


class _ImapFalso:
    def __init__(self, mensajes, lista=None, falla=None):
        self.mensajes, self.falla = mensajes, falla
        self.lista = lista or [b'(\\HasNoChildren) "/" "INBOX"', b'(\\All \\HasNoChildren) "/" "[Gmail]/Todos"']
        self.seleccionado = self.readonly = None
        self.cerrado = False

    def __call__(self, host, puerto):
        return self

    def login(self, u, p):
        if self.falla:
            raise imaplib.IMAP4.error(self.falla)

    def list(self):
        return "OK", self.lista

    def select(self, caja, readonly=False):
        self.seleccionado, self.readonly = caja, readonly
        return "OK", [b"1"]

    def search(self, charset, *criterio):
        return "OK", [" ".join(str(i + 1) for i in range(len(self.mensajes))).encode()]

    def fetch(self, ids, partes):
        assert "PEEK" in partes   # nunca marca como leído
        out = []
        for i in ids.split(b","):
            out += [(i + b" (BODY[HEADER] {1}", self.mensajes[int(i) - 1]), b")"]
        return "OK", out

    def logout(self):
        self.cerrado = True


class TestBajasImap(unittest.TestCase):
    ENV = {"GMAIL_USER": YO, "GMAIL_APP_PASSWORD": "x"}

    def test_lee_bajas_de_todos(self):
        imap = _ImapFalso([
            _encabezado("Ana <Ana@Example.com>", "BAJA", "Thu, 10 Dec 2026 09:00:00 -0300"),
            _encabezado("ana@example.com", "Re: BAJA", "Fri, 11 Dec 2026 09:00:00 -0300"),
            _encabezado("beto@example.com", "Baja de tasas", "Fri, 11 Dec 2026 09:00:00 -0300"),
            _encabezado(YO, "BAJA", "Fri, 11 Dec 2026 09:00:00 -0300"),
        ])
        with mock.patch.dict("os.environ", self.ENV), mock.patch("builtins.print") as imprimir:
            r = E.bajas(imap)
        self.assertEqual(r, {"ana@example.com": datetime(2026, 12, 11, 9, tzinfo=AR)})
        self.assertEqual(imap.seleccionado, '"[Gmail]/Todos"')
        self.assertTrue(imap.readonly and imap.cerrado)
        salida = " ".join(str(a) for c in imprimir.call_args_list for a in c.args)
        self.assertNotIn("ana@", salida)
        self.assertIn("Pedidos de baja por mail: 1", salida)

    def test_falla_manda_igual(self):
        with mock.patch.dict("os.environ", self.ENV), mock.patch("builtins.print") as imprimir:
            self.assertEqual(E.bajas(_ImapFalso([], falla="auth")), {})
        salida = " ".join(str(a) for c in imprimir.call_args_list for a in c.args)
        self.assertIn("se manda sin descontarlos", salida)

    def test_sin_credenciales_no_conecta(self):
        with mock.patch.dict("os.environ", {}, clear=True):
            self.assertEqual(E.bajas(mock.Mock(side_effect=AssertionError)), {})


class TestTopeGmail(unittest.TestCase):
    def test_avisa_cerca_del_tope(self):
        smtp = mock.MagicMock()
        subs = {f"s{i}@example.com": None for i in range(E.AVISO_TOPE)}
        with mock.patch.dict("os.environ", {"GMAIL_USER": YO, "GMAIL_APP_PASSWORD": "x", "MAIL_TO": ""}), \
                mock.patch("enviar_mail.smtplib.SMTP_SSL", return_value=smtp), \
                mock.patch("enviar_mail.suscriptores", return_value=subs), \
                mock.patch("enviar_mail.bajas", return_value={}), \
                mock.patch("fuentes_indec.enviar_alerta") as alerta, mock.patch("builtins.print"):
            E.enviar("<p>hola</p>")
        alerta.assert_called_once()
        self.assertIn(str(E.AVISO_TOPE + 1), alerta.call_args.args[0])

    def test_no_avisa_lejos(self):
        smtp = mock.MagicMock()
        with mock.patch.dict("os.environ", {"GMAIL_USER": YO, "GMAIL_APP_PASSWORD": "x", "MAIL_TO": "a@example.com"}), \
                mock.patch("enviar_mail.smtplib.SMTP_SSL", return_value=smtp), \
                mock.patch("enviar_mail.suscriptores", return_value={}), \
                mock.patch("enviar_mail.bajas", return_value={}), \
                mock.patch("fuentes_indec.enviar_alerta") as alerta, mock.patch("builtins.print"):
            E.enviar("<p>hola</p>")
        alerta.assert_not_called()


class TestLinks(unittest.TestCase):
    def test_sin_formulario_no_hay_suscribite(self):
        with mock.patch.object(sitio, "URL_SUSCRIBIRSE", ""):
            self.assertNotIn("Suscribite", sitio.pie_sitio("../"))
            self.assertNotIn('class="h-suscribite"', pagina_home.html([], [], None, "x"))

    def test_con_formulario(self):
        f = "https://docs.google.com/forms/d/e/XYZ/viewform"
        with mock.patch.object(sitio, "URL_SUSCRIBIRSE", f):
            self.assertIn(f'<a href="{f}" target="_blank" rel="noopener">Suscribite al mail diario</a>', sitio.pie_sitio("../"))
            self.assertIn("Suscribite al mail →", pagina_home.html([], [], None, "x"))

    def test_formulario_publicado(self):
        self.assertTrue(sitio.URL_SUSCRIBIRSE.startswith("https://docs.google.com/forms/"))

    def test_baja_del_mail(self):
        b = "https://docs.google.com/forms/d/e/BAJA/viewform"
        with mock.patch.object(sitio, "URL_BAJA", b):
            self.assertIn(f'<a href="{b}"', E.armar_html([], [], [], baja=YO))
        with mock.patch.object(sitio, "URL_BAJA", ""):
            html = E.armar_html([], [], [], baja=YO)
            self.assertIn(f"mailto:{YO}?subject=BAJA", html)
            self.assertIn("Darme de baja", html)


if __name__ == "__main__":
    unittest.main()
