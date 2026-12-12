"""Ventana de envío del mail diario y fecha del encabezado (12/12/2026, pedido de Pedro).

El cron de GitHub llegó a arrancar 14-18 h tarde: el mail salió a la 01:47 (11/12), las 22:46 (09/12) y las 19:38
(08/12), y el disparo de cron-job.org de las 07:10 ya no lo mandó. Correr con: python -m unittest discover tests
"""
import sys
import unittest
from datetime import datetime
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import enviar_mail as em  # noqa: E402

VIERNES = (2026, 12, 11)


def hora(h, m, dia=VIERNES):
    return datetime(*dia, h, m, tzinfo=em.ZONA_AR)


class TestVentana(unittest.TestCase):
    def test_0147_no_envia(self):
        self.assertFalse(em.decidir_envio(hora(1, 47), ya_enviado=False)[0])

    def test_0710_envia(self):
        self.assertEqual(em.decidir_envio(hora(7, 10), ya_enviado=False), (True, "dentro de la ventana de envío"))

    def test_0730_ya_enviado_no_duplica(self):
        self.assertEqual(em.decidir_envio(hora(7, 30), ya_enviado=True), (False, "ya se envió el mail de hoy"))

    def test_bordes(self):
        self.assertFalse(em.decidir_envio(hora(6, 59), False)[0])
        self.assertTrue(em.decidir_envio(hora(7, 0), False)[0])
        self.assertTrue(em.decidir_envio(hora(11, 59), False)[0])
        self.assertFalse(em.decidir_envio(hora(12, 0), False)[0])
        self.assertFalse(em.decidir_envio(hora(22, 46), False)[0])   # 09/12
        self.assertFalse(em.decidir_envio(hora(19, 38), False)[0])   # 08/12

    def test_fin_de_semana(self):
        self.assertFalse(em.decidir_envio(hora(8, 0, (2026, 12, 12)), False)[0])

    def test_force(self):
        self.assertTrue(em.decidir_envio(hora(1, 47), False, forzar=True)[0])
        self.assertFalse(em.decidir_envio(hora(1, 47), True, forzar=True)[0])   # nunca duplica

    def test_main_respeta_la_ventana(self):
        import os
        from unittest import mock
        with mock.patch.object(em, "datetime") as dt, mock.patch.object(em, "ya_enviado_hoy", return_value=False), \
                mock.patch.object(em, "enviar") as enviar, mock.patch.dict(os.environ, {"FORZAR_ENVIO": "", "VENTANA_VERIFICADA": ""}):
            dt.now.return_value = hora(1, 47)
            em.main()
            enviar.assert_not_called()


class TestWorkflow(unittest.TestCase):
    def test_respaldo_0732_y_0832(self):
        y = (Path(__file__).resolve().parents[1] / ".github/workflows/email_diario.yml").read_text(encoding="utf-8")
        self.assertIn('cron: "32 10 * * 1-5"', y)
        self.assertIn('cron: "32 11 * * 1-5"', y)
        self.assertNotIn("ya_enviado == 'false'", y)   # los pasos dependen de `enviar` (ventana + duplicado)
        self.assertIn("force:", y)


class TestReferencia(unittest.TestCase):
    def test_fecha_de_los_datos_usados(self):
        # 11/12/2026: S&P Merval del 10/12, todo lo demás del 09/12 -> "cierre del miércoles 09/12".
        filas = [dict(fecha=pd.Timestamp("2026-12-09")) for _ in range(6)] + [
            dict(fecha=pd.Timestamp("2026-12-04")), dict(fecha=pd.Timestamp("2026-12-10")),
            dict(fecha=pd.Timestamp("2026-10-31"), mensual=True)]
        self.assertEqual(em._referencia(filas), pd.Timestamp("2026-12-09"))

    def test_empate_la_mas_nueva(self):
        filas = [dict(fecha=pd.Timestamp("2026-12-09")), dict(fecha=pd.Timestamp("2026-12-10"))]
        self.assertEqual(em._referencia(filas), pd.Timestamp("2026-12-10"))


if __name__ == "__main__":
    unittest.main()
