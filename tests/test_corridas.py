"""Bloque 7 de la ronda post-Twitter: modo de cada corrida y frescura de los datos del mail (corridas.py). Sin red."""
import sys
import unittest
from datetime import date, datetime
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import corridas  # noqa: E402

# Feriados de diciembre de 2026: lun 07 (puente) y mar 08 (Inmaculada Concepción).
FER = {date(2026, 12, 7), date(2026, 12, 8)}


def uc(fecha, hora, estado="ok", modo="completa", completa=None, **extra):
    d = {"fecha": fecha, "hora": hora, "estado": estado, "modo": modo, **extra}
    d["ultima_completa"] = completa or ({"fecha": fecha, "hora": hora, "estado": estado} if modo == "completa" else None)
    return d


def dec(ahora, ultima):
    return corridas.decidir(datetime.fromisoformat(ahora), FER, ultima)[0]


class TestFranjas(unittest.TestCase):
    """Infra de lanzamiento, Bloque 3: cron-job.org dispara a las 11:30, 14:30 y 17:30 de lunes a viernes."""

    def test_tres_completas_en_dia_habil(self):
        manana = uc("2026-12-14", "06:36:00", modo="liviana", completa={"fecha": "2026-12-13", "hora": "06:47:00", "estado": "ok"})
        self.assertEqual(dec("2026-12-14T11:30", manana), "completa")
        self.assertEqual(dec("2026-12-14T14:30", uc("2026-12-14", "11:41:00")), "completa")
        self.assertEqual(dec("2026-12-14T17:30", uc("2026-12-14", "14:39:00")), "completa")

    def test_disparo_repetido_en_la_franja_no_hace_nada(self):
        self.assertEqual(dec("2026-12-14T11:45", uc("2026-12-14", "11:41:00")), "nada")
        self.assertEqual(dec("2026-12-14T16:59", uc("2026-12-14", "14:39:00")), "nada")
        self.assertEqual(dec("2026-12-14T17:53", uc("2026-12-14", "17:42:00")), "nada")

    def test_franja_fallida_reintenta_en_la_siguiente(self):
        fallida = uc("2026-12-14", "11:40:00", estado="sin_datos", completa={"fecha": "2026-12-14", "hora": "11:40:00", "estado": "sin_datos"})
        self.assertEqual(dec("2026-12-14T11:50", fallida), "completa")
        self.assertEqual(dec("2026-12-14T14:30", fallida), "completa")

    def test_feriado_y_fin_de_semana_no_cambian(self):
        # Martes 08/12 feriado y sábado 12/12: la completa de las 06:30 es la única del día.
        self.assertEqual(dec("2026-12-08T11:30", uc("2026-12-08", "06:45:00")), "nada")
        self.assertEqual(dec("2026-12-12T14:30", uc("2026-12-12", "06:45:00")), "nada")

    def test_motivo(self):
        m = corridas.decidir(datetime.fromisoformat("2026-12-14T14:30"), FER, uc("2026-12-14", "11:41:00"))[1]
        self.assertIn("14:00", m)


class TestDecidir(unittest.TestCase):
    def test_dia_habil_normal(self):
        # Jueves 10/12: la de las 17:30 es completa; a las 06:30 del viernes, liviana.
        self.assertEqual(dec("2026-12-10T17:30", uc("2026-12-10", "06:35:00", modo="liviana",
                                                    completa={"fecha": "2026-12-09", "hora": "17:52:00", "estado": "ok"})),
                         "completa")
        self.assertEqual(dec("2026-12-11T06:30", uc("2026-12-10", "17:51:00")), "liviana")

    def test_respaldo_demorado_no_repite(self):
        self.assertEqual(dec("2026-12-10T17:53", uc("2026-12-10", "17:51:00")), "nada")
        self.assertEqual(dec("2026-12-10T22:10", uc("2026-12-10", "17:51:00")), "nada")
        self.assertEqual(dec("2026-12-11T06:53", uc("2026-12-11", "06:36:00", modo="liviana",
                                                   completa={"fecha": "2026-12-10", "hora": "17:51:00", "estado": "ok"})),
                         "nada")

    def test_tarde_fallida_manana_completa(self):
        self.assertEqual(dec("2026-12-11T06:30", uc("2026-12-10", "17:51:00", estado="sin_datos")), "completa")
        # Tampoco alcanza una completa vieja (la del miércoles): la del jueves no corrió.
        self.assertEqual(dec("2026-12-11T06:30", uc("2026-12-10", "06:40:00", modo="liviana",
                                                   completa={"fecha": "2026-12-09", "hora": "17:50:00", "estado": "ok"})),
                         "completa")

    def test_fin_de_semana(self):
        # Sábado y domingo: una sola completa, la de las 06:30; un disparo posterior ese día, nada.
        self.assertEqual(dec("2026-12-12T06:30", uc("2026-12-11", "17:50:00")), "completa")
        self.assertEqual(dec("2026-12-12T06:53", uc("2026-12-12", "06:48:00")), "nada")
        self.assertEqual(dec("2026-12-13T06:30", uc("2026-12-12", "06:48:00")), "completa")

    def test_lunes(self):
        # Lunes 14/12 a las 06:30: la completa del domingo es posterior a las 17:00 del viernes -> liviana.
        self.assertEqual(dec("2026-12-14T06:30", uc("2026-12-13", "06:47:00")), "liviana")
        self.assertEqual(dec("2026-12-14T17:30", uc("2026-12-14", "06:40:00", modo="liviana",
                                                   completa={"fecha": "2026-12-13", "hora": "06:47:00", "estado": "ok"})),
                         "completa")

    def test_doble_feriado(self):
        # Lun 07 y mar 08/12/2026: completa a las 06:30, el disparo de las 17:30 no hace nada; miércoles 06:30 liviana.
        self.assertEqual(dec("2026-12-07T06:30", uc("2026-12-06", "06:45:00")), "completa")
        self.assertEqual(dec("2026-12-07T17:30", uc("2026-12-07", "06:45:00")), "nada")
        self.assertEqual(dec("2026-12-08T17:30", uc("2026-12-08", "06:44:00")), "nada")
        self.assertEqual(dec("2026-12-09T06:30", uc("2026-12-08", "06:44:00")), "liviana")
        # Si falló la del feriado a la mañana, la de la tarde la hace.
        self.assertEqual(dec("2026-12-08T17:30", uc("2026-12-08", "06:44:00", estado="sin_datos",
                                                   completa=None)), "completa")

    def test_feriado_simple(self):
        fer = {date(2026, 11, 23)}   # lunes feriado
        r = corridas.decidir(datetime(2026, 11, 24, 6, 30), fer, uc("2026-11-23", "06:45:00"))
        self.assertEqual(r[0], "liviana")

    def test_ultima_corrida_vieja_sin_modo(self):
        vieja = {"fecha": "2026-12-10", "hora": "17:51:00", "estado": "ok"}
        self.assertEqual(dec("2026-12-11T06:30", vieja), "liviana")
        self.assertEqual(dec("2026-12-11T06:30", None), "completa")


class TestDatosFrescos(unittest.TestCase):
    def fr(self, ahora, ultima):
        return corridas.datos_frescos(datetime.fromisoformat(ahora), FER, ultima)[0]

    def test_mail(self):
        self.assertTrue(self.fr("2026-12-11T07:00", uc("2026-12-10", "17:51:00")))
        self.assertTrue(self.fr("2026-12-11T07:00", uc("2026-12-11", "06:36:00", modo="liviana")))
        self.assertFalse(self.fr("2026-12-11T07:00", uc("2026-12-10", "06:40:00")))
        self.assertFalse(self.fr("2026-12-11T07:00", uc("2026-12-11", "06:36:00", estado="sin_datos")))
        # Lunes: alcanza con la del domingo; después del doble feriado, con la del martes.
        self.assertTrue(self.fr("2026-12-14T07:00", uc("2026-12-13", "06:47:00")))
        self.assertTrue(self.fr("2026-12-09T07:00", uc("2026-12-08", "06:44:00")))
        self.assertTrue(self.fr("2026-12-09T07:00", uc("2026-12-04", "17:50:00")))   # el cierre del viernes es el último
        self.assertFalse(self.fr("2026-12-09T07:00", uc("2026-12-04", "06:40:00")))
        self.assertFalse(self.fr("2026-12-14T07:00", None))


class TestReintentar(unittest.TestCase):
    def test_fallidas_y_diarias_sin_cierre(self):
        inds = [{"nombre": "IPC"}, {"nombre": "MEP"}, {"nombre": "CCL"}, {"nombre": "Ref", "solo_referencia": True}]
        hist = pd.DataFrame({"indicador": ["IPC", "MEP", "CCL"],
                             "fecha": pd.to_datetime(["2026-10-01", "2026-12-10", "2026-12-09"]),
                             "valor": [2.3, 1500.0, 1520.0]})
        previa = {"problemas": [{"indicador": "IPC", "motivo": "vacío"}]}
        r = corridas.reintentar(inds, previa, hist, FER, date(2026, 12, 11), lambda i: i["nombre"] in ("MEP", "CCL", "Ref"))
        self.assertEqual(r, {"IPC", "CCL"})   # MEP ya tiene el cierre del jueves; la referencia no se baja

    def test_series_nuevas_de_cualquier_frecuencia(self):
        # 09/12/2026: el ICG de la UTDT (mensual) se agregó después de la corrida principal y la liviana no lo bajaba.
        inds = [{"nombre": "ICG", "fuente": "utdt_icg"}, {"nombre": "Card", "vista": "overlay", "series": ["ICG"]},
                {"nombre": "IPC", "fuente": "datos_gob"}]
        hist = pd.DataFrame({"indicador": ["IPC"], "fecha": pd.to_datetime(["2026-10-01"]), "valor": [2.3]})
        r = corridas.reintentar(inds, {}, hist, FER, date(2026, 12, 11), lambda i: False)
        self.assertEqual(r, {"ICG"})   # la card (sin fuente) no se baja; el IPC ya tiene historia


if __name__ == "__main__":
    unittest.main()
