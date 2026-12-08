"""Filtros de la Agenda en el navegador (ronda post-Twitter, Bloque 0.7): apagar y volver a prender un organismo o un
tipo deja los mismos eventos visibles, "Todos"/"Ninguno", y la URL de "Copiar enlace" reproduce el estado al recargar.
Con Playwright (Chromium); se saltea si no está instalado (no es parte de requirements.txt)."""
import functools
import http.server
import shutil
import sys
import tempfile
import threading
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

try:
    from playwright.sync_api import sync_playwright
except ImportError:   # pragma: no cover
    sync_playwright = None

import agenda as A  # noqa: E402
import pagina_calendario as P  # noqa: E402
import test_pagina_calendario as TP  # noqa: E402

VISIBLES = """() => [...document.querySelectorAll('[data-g]')]
  .filter(el => !!(el.offsetWidth || el.offsetHeight || el.getClientRects().length)).map(el => el.dataset.g).sort().join(',')"""


@unittest.skipIf(sync_playwright is None, "Playwright no está instalado")
class TestFiltrosNavegador(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.dir = Path(tempfile.mkdtemp())
        c = TP.ctx()
        agenda = {"calendario": A.armar_calendario(c, TP.CFG), "publicaciones": TP.PUBLICACIONES,
                  "atrasados": [], "graves": []}
        # Un evento externo (FED, tipo "tasas") además de los del INDEC, para cruzar organismo y tipo.
        ms = TP.meses(c, ("2026-11",))
        dia = next(d for d in ms[0]["dias"] if d["fecha"] == "2026-11-18")
        dia["publicaciones"].append({"externo": True, "org": "fed", "pid": None, "organismo": "FED", "titulo": "Decisión de tasa",
                                     "hora": "16 h", "estado_ext": "proximo", "url": "https://www.federalreserve.gov/"})
        (cls.dir / "calendario").mkdir()
        (cls.dir / "calendario" / "index.html").write_text(P.html(agenda, ms, {}, [], c, TP.CFG), encoding="utf-8")
        h = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(cls.dir))
        h.log_message = lambda *a, **k: None
        cls.srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), h)
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()
        cls.url = f"http://127.0.0.1:{cls.srv.server_address[1]}/calendario/"
        cls.pw = sync_playwright().start()
        cls.br = cls.pw.chromium.launch()

    @classmethod
    def tearDownClass(cls):
        cls.br.close()
        cls.pw.stop()
        cls.srv.shutdown()
        shutil.rmtree(cls.dir, ignore_errors=True)

    def setUp(self):
        self.pg = self.br.new_page(viewport={"width": 1300, "height": 900})
        self.pg.goto(self.url, wait_until="load")
        self.inicio = self.pg.evaluate(VISIBLES)

    def tearDown(self):
        self.pg.close()

    def _click(self, sel):
        self.pg.locator(sel).first.click()
        return self.pg.evaluate(VISIBLES)

    def test_hay_eventos_de_los_dos_organismos(self):
        self.assertIn("indec", self.inicio)
        self.assertIn("fed", self.inicio)
        self.assertNotIn("indec_otras", self.inicio)       # oculto de entrada

    def test_organismo_apagar_prender(self):
        apagado = self._click('.chip[data-f="indec"]')
        self.assertNotIn("indec,", apagado + ",")
        self.assertEqual(self._click('.chip[data-f="indec"]'), self.inicio)

    def test_tipo_apagar_prender(self):
        apagado = self._click('.chip[data-t="tasas"]')
        self.assertNotIn("fed", apagado)
        self.assertEqual(self._click('.chip[data-t="tasas"]'), self.inicio)

    def test_organismo_y_tipo_cruzados(self):
        """El bug: apagar INDEC, apagar Datos y prender INDEC dejaba el INDEC oculto con el chip prendido."""
        self._click('.chip[data-f="indec"]')
        self._click('.chip[data-t="datos"]')
        vis = self._click('.chip[data-f="indec"]')
        self.assertIn("indec", vis)
        self.assertTrue(self.pg.locator('.chip[data-t="datos"]').evaluate("c => c.classList.contains('on')"))
        self.assertEqual(self._click('.chip[data-t="datos"]').count("indec"), 0)   # el tipo apaga todo lo suyo
        self.assertEqual(self._click('.chip[data-t="datos"]'), self.pg.evaluate(VISIBLES))

    def test_todos_ninguno(self):
        self.assertEqual(self._click('[data-todos="0"]'), "")
        todos = self._click('[data-todos="1"]')
        self.assertIn("indec_otras", todos)
        self.assertTrue(set(self.inicio.split(",")) <= set(todos.split(",")))

    def test_la_url_reproduce_el_estado(self):
        self._click('[data-todos="1"]')
        estado = self.pg.evaluate(VISIBLES)
        url = self.pg.url
        self.assertIn("ocultar=&", url + "&")
        self.pg.goto(url, wait_until="load")
        self.assertEqual(self.pg.evaluate(VISIBLES), estado)          # con ?ocultar= vacío no vuelve a ocultar nada
        self._click('.chip[data-f="fed"]')
        url = self.pg.url
        self.pg.goto(url, wait_until="load")
        self.assertNotIn("fed", self.pg.evaluate(VISIBLES))

    def test_enlace_viejo_con_tipo(self):
        self.pg.goto(self.url + "?ocultar=t%3Atasas", wait_until="load")
        self.assertNotIn("fed", self.pg.evaluate(VISIBLES))
        self.assertIn("indec", self.pg.evaluate(VISIBLES))


if __name__ == "__main__":
    unittest.main()
