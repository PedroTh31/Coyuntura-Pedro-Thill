"""Corte por servidor caído (red.py, Bloque 0.1 post-Twitter). Sin red: el send original se reemplaza por uno falso."""
import contextlib
import io
import unittest
from unittest import mock

import requests
from requests.adapters import HTTPAdapter

import red


def _respuesta(status, url):
    r = requests.Response()
    r.status_code = status
    r.url = url
    r._content = b"{}"
    return r


class TestRed(unittest.TestCase):
    def setUp(self):
        self.llamadas = []
        self.plan = {}   # host -> lista de resultados ("caida", "timeout" o un status)

        def falso(adapter, request, *a, **k):
            host = red._host(request.url)
            self.llamadas.append(host)
            res = self.plan[host].pop(0) if len(self.plan[host]) > 1 else self.plan[host][0]
            if res == "caida":
                raise requests.ConnectionError("caída")
            if res == "timeout":
                raise requests.ReadTimeout("timeout")
            return _respuesta(res, request.url)

        red.desinstalar()
        self.parche = mock.patch.object(HTTPAdapter, "send", falso)
        self.parche.start()
        red.instalar()
        self.salida = io.StringIO()
        self.redir = contextlib.redirect_stdout(self.salida)
        self.redir.__enter__()

    def tearDown(self):
        self.redir.__exit__(None, None, None)
        red.desinstalar()
        self.parche.stop()

    def _get(self, url):
        return requests.get(url, timeout=1)

    def test_tres_fallas_seguidas_abren_el_circuito(self):
        self.plan["a.com"] = ["caida"]
        for _ in range(3):
            with self.assertRaises(requests.ConnectionError):
                self._get("https://a.com/x")
        self.assertIn("a.com", red.caidos())
        with self.assertRaises(red.CircuitoAbierto):
            self._get("https://a.com/y")
        self.assertEqual(self.llamadas.count("a.com"), 3)   # el cuarto pedido no salió
        self.assertIn("::warning title=Servidor caído::a.com", self.salida.getvalue())

    def test_estados_de_caida_cuentan_y_un_exito_reinicia(self):
        self.plan["b.com"] = [521, 521, 200, 521, 521, 200]
        for _ in range(6):
            self._get("https://b.com/")
        self.assertEqual(red.caidos(), {})

    def test_521_tres_veces_abre(self):
        self.plan["c.com"] = [521]
        for _ in range(3):
            self.assertEqual(self._get("https://c.com/").status_code, 521)
        with self.assertRaises(red.CircuitoAbierto):
            self._get("https://c.com/")

    def test_404_no_cuenta(self):
        self.plan["d.com"] = [404]
        for _ in range(5):
            self._get("https://d.com/")
        self.assertEqual(red.caidos(), {})

    def test_otro_servidor_no_se_afecta(self):
        self.plan["e.com"] = ["timeout"]
        self.plan["f.com"] = [200]
        for _ in range(3):
            with self.assertRaises(requests.Timeout):
                self._get("https://e.com/")
        self.assertEqual(self._get("https://f.com/").status_code, 200)
        self.assertEqual(list(red.caidos()), ["e.com"])

    def test_circuito_abierto_es_error_de_conexion(self):
        """Los fetchers capturan requests.RequestException/ConnectionError: el corte entra por el mismo camino."""
        self.assertTrue(issubclass(red.CircuitoAbierto, requests.ConnectionError))
        self.assertTrue(red.abierto(red.CircuitoAbierto("x")))
        self.assertFalse(red.abierto(requests.ConnectionError("x")))

    def test_get_de_fetchers_no_espera_con_circuito_abierto(self):
        import fetchers
        self.plan["g.com"] = ["caida"]
        with mock.patch("fetchers.time.sleep") as dormir:
            with self.assertRaises(RuntimeError):
                fetchers._get("https://g.com/")       # 3 intentos: abre el circuito
            dormir.reset_mock()
            with self.assertRaises(RuntimeError):
                fetchers._get("https://g.com/")       # falla al instante, sin backoff
            dormir.assert_not_called()


if __name__ == "__main__":
    unittest.main()
