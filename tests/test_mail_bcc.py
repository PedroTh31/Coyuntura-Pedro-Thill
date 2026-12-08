"""Ronda post-Twitter, Bloque 2: los destinatarios de MAIL_TO van en copia oculta (sólo en el sobre SMTP)."""
import email
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import enviar_mail as E  # noqa: E402

YO = "remitente@example.com"
OTROS = ["uno@example.com", "dos@example.org", "tres@example.net"]


class TestBcc(unittest.TestCase):
    def test_para_es_el_remitente_y_nadie_mas_en_los_headers(self):
        msg, sobre = E.armar_mensaje("<p>hola</p>", YO, ",".join(OTROS))
        texto = msg.as_string()
        parsed = email.message_from_string(texto)
        self.assertEqual(parsed["To"], YO)
        self.assertIsNone(parsed["Cc"])
        self.assertIsNone(parsed["Bcc"])
        for x in OTROS:
            self.assertNotIn(x, texto)          # ni en To, ni en Cc, ni en ningún otro header
        self.assertEqual(sobre, [YO] + OTROS)   # pero sí reciben el mail

    def test_separadores_y_duplicados(self):
        _, sobre = E.armar_mensaje("x", YO, f"{OTROS[0]}\n{OTROS[1]},\r\n{OTROS[0]}, {YO.upper()}\n")
        self.assertEqual(sobre, [YO, OTROS[0], OTROS[1]])

    def test_sin_mail_to_va_solo_al_remitente(self):
        _, sobre = E.armar_mensaje("x", YO, None)
        self.assertEqual(sobre, [YO])

    def test_enviar_no_imprime_direcciones(self):
        smtp = mock.MagicMock()
        with mock.patch.dict("os.environ", {"GMAIL_USER": YO, "GMAIL_APP_PASSWORD": "x", "MAIL_TO": ",".join(OTROS)}), \
                mock.patch("enviar_mail.smtplib.SMTP_SSL", return_value=smtp), \
                mock.patch("builtins.print") as imprimir:
            E.enviar("<p>hola</p>")
        srv = smtp.__enter__.return_value
        de, sobre, cuerpo = srv.sendmail.call_args.args
        self.assertEqual((de, sobre), (YO, [YO] + OTROS))
        self.assertNotIn("Bcc", cuerpo)
        salida = " ".join(str(a) for c in imprimir.call_args_list for a in c.args)
        for x in OTROS:
            self.assertNotIn(x, salida)
        self.assertIn("3 destinatario(s) en copia oculta", salida)


if __name__ == "__main__":
    unittest.main()
