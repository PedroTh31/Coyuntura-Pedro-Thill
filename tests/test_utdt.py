"""Bloque 10 post-Twitter: Índice de Confianza en el Gobierno de la UTDT (fuentes_utdt.py) y su informe en la Agenda
(cal_publicados.bajar_utdt). Sin red: fixtures reales de la UTDT (tests/fixtures/utdt_*) y microdatos sintéticos."""
import io
import os
import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import cal_publicados  # noqa: E402
import fuentes_utdt as U  # noqa: E402

FIX = Path(__file__).parent / "fixtures"


def _dta(meses: int, valores: dict | None = None) -> bytes:
    """Microdatos sintéticos: 3 encuestados por ola, olas 502.. (una por mes)."""
    filas = []
    for k in range(meses):
        for j, w in enumerate((1.0, 2.0, 1.0)):
            fila = {"ola": 502 + k, U.PONDERADOR: w}
            for c, var in U.COMPONENTES.items():
                fila[var] = (valores or {}).get(c, [1.0, 2.0, 4.0])[j]
            fila["ICG"] = np.mean([fila[v] for v in U.COMPONENTES.values()])
            filas.append(fila)
    buf = io.BytesIO()
    pd.DataFrame(filas).astype({"ola": "int16"}).to_stata(buf, write_index=False, version=118)
    return buf.getvalue()


class TestLinks(unittest.TestCase):
    def test_links_de_la_pagina_real(self):
        html = (FIX / "utdt_descarga.html").read_text(encoding="utf-8")
        links = U.links_datos(html)
        self.assertEqual(links["excel"], "https://www.utdt.edu/download.php?fname=_179544820593114400.xls")
        self.assertEqual(links["microdatos"], "https://www.utdt.edu/download.php?fname=_179544828328720500.dta")

    def test_sin_links_falla(self):
        with self.assertRaises(U.UtdtError):
            U.links_datos("<p>nada</p>")

    def test_informes_con_rotulo_partido(self):
        html = (FIX / "utdt_icg.html").read_text(encoding="utf-8")
        per = dict(U.informes(html))
        self.assertEqual(max(per), "2026-11")
        self.assertIn("2026-09", per)   # "Septiembre" + "&nbsp;2026" en dos links al mismo PDF
        self.assertEqual(per["2026-11"], "https://www.utdt.edu/download.php?fname=_179544801935792700.pdf")


class TestExcel(unittest.TestCase):
    def test_excel_real(self):
        s = U.parse_excel((FIX / "utdt_icg_2026-11.xls").read_bytes())
        self.assertEqual(s.index[0], pd.Timestamp("2001-11-01"))
        self.assertEqual(s.index[-1], pd.Timestamp("2026-11-01"))
        self.assertEqual(len(s), 301)
        self.assertAlmostEqual(s.iloc[-1], 2.035, places=3)      # informe de nov-2026: 2,04
        self.assertAlmostEqual(s.iloc[0], 1.036, places=3)

    def test_fecha_texto(self):
        self.assertEqual(U._fecha("nov-26"), pd.Timestamp("2026-11-01"))
        self.assertEqual(U._fecha("sept-25"), pd.Timestamp("2025-09-01"))
        self.assertIsNone(U._fecha("hola"))


class TestComponentes(unittest.TestCase):
    def test_promedio_ponderado_por_ola(self):
        meses = pd.date_range("2001-11-01", periods=3, freq="MS")
        t = U.componentes(_dta(3), meses)
        self.assertEqual(list(t.index), list(meses))
        self.assertAlmostEqual(t["honestidad"].iloc[0], (1 * 1 + 2 * 2 + 4 * 1) / 4)

    def test_olas_distintas_de_meses_falla(self):
        with self.assertRaises(U.UtdtError):
            U.componentes(_dta(2), pd.date_range("2001-11-01", periods=3, freq="MS"))


class TestCache(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.orig = (U.CACHE, U.CACHE_META, U._get, U.DATA)
        U.CACHE, U.CACHE_META, U.DATA = self.dir / "c.csv", self.dir / "m.json", self.dir
        U._MEMO.clear()

    def tearDown(self):
        U.CACHE, U.CACHE_META, U._get, U.DATA = self.orig
        U._MEMO.clear()

    def test_falla_sin_cache_es_error_y_con_cache_usa_cache(self):
        def roto(url, timeout=60):
            raise RuntimeError("sin red")
        U._get = roto
        with self.assertRaises(RuntimeError):
            U.tabla()
        U._MEMO.clear()
        pd.DataFrame({"fecha": ["2026-11-01"], "icg": [2.0]}).to_csv(U.CACHE, index=False)
        self.assertEqual(U.tabla()["icg"].iloc[-1], 2.0)


class TestAgenda(unittest.TestCase):
    class _R:
        def __init__(self, contenido):
            self.content = contenido

        def raise_for_status(self):
            pass

    def _get(self, url):
        return self._R((FIX / "utdt_icg.html").read_bytes())

    def test_mes_nuevo_entra_como_publicado(self):
        org = {"publicados": {"desde": "2026-10"}}
        ev = cal_publicados.bajar_utdt(org, [], hoy=date(2026, 11, 24), get=self._get)
        self.assertEqual(len(ev), 1)
        self.assertEqual(ev[0]["periodo_iso"], "2026-11")
        self.assertEqual(ev[0]["fecha"], "2026-11-24")
        self.assertIn("noviembre de 2026", ev[0]["titulo"])
        self.assertIn("detectado el 24/11", ev[0]["titulo"])
        self.assertIn("November 2026", ev[0]["titulo_en"])
        self.assertTrue(ev[0]["url"].endswith(".pdf"))

    def test_mes_conocido_no_repite(self):
        org = {"publicados": {"desde": "2026-10"}}
        previos = [{"tipo": "icg", "periodo_iso": "2026-11"}]
        self.assertEqual(cal_publicados.bajar_utdt(org, previos, hoy=date(2026, 12, 1), get=self._get), [])


class TestSitio(unittest.TestCase):
    def test_fuentes_del_tema_cuentan_las_series_de_los_overlays(self):
        import yaml
        import dashboard
        import temas
        cfg = yaml.safe_load((Path(__file__).parent.parent / "indicadores.yaml").read_text(encoding="utf-8"))
        lista = cfg["indicadores"] + [i for i in cfg["indicadores_financiera"] if not i.get("solo_referencia")]
        t = next(x for x in cfg["temas"] if x["slug"] == "expectativas")
        its = set(temas.items(t))
        cards = [i for i in temas.indicadores_de(t, lista) if temas.item_de(i) in its]
        self.assertEqual(dashboard.fuentes_de_pagina(cards, {}, lista), "apis.datos.gob.ar · UTDT")

    def test_transformaciones_restringidas_por_el_yaml(self):
        import transformaciones
        s = pd.Series(np.linspace(1, 3, 80), index=pd.date_range("2018-01-01", periods=80, freq="MS"))
        todas = transformaciones.opciones({"nombre": "x"}, "escala de 0 a 5", "mensual", [s], False)
        self.assertIn("acum", todas)
        pocas = transformaciones.opciones({"nombre": "x", "transformaciones": ["mm", "ia", "mm3"]}, "escala de 0 a 5",
                                          "mensual", [s], False)
        self.assertEqual(pocas, ["mm", "ia", "mm3"])

    def test_menu_y_agenda(self):
        import pagina_calendario
        import sitio
        self.assertEqual(sitio.MENU_DE["expectativas"], "macro")
        self.assertEqual(pagina_calendario.TIPO_DE["utdt"], "datos")


if __name__ == "__main__":
    unittest.main()
