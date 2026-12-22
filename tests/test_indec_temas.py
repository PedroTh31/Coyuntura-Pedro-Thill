"""Links de los eventos del calendario (ronda dic-26, Bloque 3): informe si ya salió, página temática si no; nunca
un calendario general. Sin red."""
import sys
import unittest
from pathlib import Path

import yaml

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))
import indec_temas as T  # noqa: E402

IPC = "Índice de precios al consumidor (IPC). Cobertura nacional. Diciembre de 2026"
CALENDARIOS = ("Calendario", "calendar", "schedule", "upcoming-mpc-dates", "mpmsche", "calendariodepublicacion",
               "calendario-de-informes")


class TestIndec(unittest.TestCase):
    def test_publicado_linkea_al_informe(self):
        pdf = "https://www.indec.gob.ar/uploads/informesdeprensa/ipc_01_27ABC.pdf"
        self.assertEqual(T.link({"titulo": IPC, "link": pdf}), pdf)

    def test_futuro_linkea_a_la_pagina_tematica(self):
        self.assertEqual(T.link({"titulo": IPC}), "https://www.indec.gob.ar/indec/web/Nivel4-Tema-3-5-31")
        self.assertEqual(T.link({"titulo": "Encuesta de Tendencia de Negocios. Industria manufacturera. Enero de 2027"}),
                         "https://www.indec.gob.ar/indec/web/Nivel4-Tema-3-52-187")   # mayúsculas distintas

    def test_gana_el_comienzo_mas_largo(self):
        self.assertTrue(T.url_tema("Encuesta permanente de hogares (EPH) total urbano. Evolución de la distribución "
                                   "del ingreso. Tercer trimestre de 2026").endswith("4-31-60"))
        self.assertTrue(T.url_tema("Encuesta permanente de hogares (EPH) total urbano. Tercer trimestre").endswith("4-31-58"))

    def test_sin_mapear_va_a_informes_tecnicos_y_se_avisa(self):
        self.assertEqual(T.link({"titulo": "Encuesta nueva que no existe. 2027"}), T.URL_INFORMES_TECNICOS)
        self.assertEqual(T.sin_tema(["Encuesta nueva que no existe", IPC, "Encuesta nueva que no existe"]),
                         ["Encuesta nueva que no existe"])

    def test_ninguna_url_es_un_calendario(self):
        for t in yaml.safe_load((RAIZ / "fuentes" / "indec_temas.yaml").read_text(encoding="utf-8"))["temas"]:
            self.assertTrue(t["url"].startswith("https://") and t.get("evidencia"), t)
            self.assertFalse(any(c in t["url"] for c in CALENDARIOS), t)


class TestExternos(unittest.TestCase):
    def test_todo_evento_anunciado_tiene_su_pagina(self):
        """Ningún evento cae al calendario del organismo: cada tipo lleva `url` (o el organismo, `url_general`)."""
        cal = yaml.safe_load((RAIZ / "calendario.yaml").read_text(encoding="utf-8"))
        for o in cal["externos"]:
            for e in o.get("eventos") or []:
                u = e.get("url") or o.get("url_general")
                self.assertTrue(u, (o["id"], e["tipo"]))
                self.assertFalse(any(c in u for c in CALENDARIOS), (o["id"], e["tipo"], u))


if __name__ == "__main__":
    unittest.main()
