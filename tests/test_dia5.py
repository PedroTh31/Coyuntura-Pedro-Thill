"""El día en 5 datos (dia5.py, home y mail). Sin red."""
import sys
import unittest
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import dia5  # noqa: E402
import mail_agenda  # noqa: E402
import pagina_home  # noqa: E402

HOY = date(2026, 12, 2)          # miércoles
CIERRE = pd.Timestamp("2026-12-01")
URL = "https://ejemplo.github.io/monitor/"


def _diaria(nombre, valores, fin=CIERRE):
    fechas = pd.bdate_range(end=fin, periods=len(valores))
    return pd.DataFrame({"indicador": nombre, "fecha": fechas, "valor": valores})


def _frec(ind, fechas):
    return "diaria"


def _resumen(ind):
    return ind["nombre"]


def _card(nombre, titular, slug, titular_en=None, valor="1", unidad="$"):
    return {"nombre": nombre, "titular": titular, "titular_en": titular_en or titular + " (en)", "slug": slug,
            "valor": valor, "unidad": unidad}


class Puntaje(unittest.TestCase):
    def test_salto_grande_puntua_mas_que_ruido(self):
        rng = np.random.default_rng(0)
        base = 1000 * np.cumprod(1 + rng.normal(0, 0.002, 100))
        tranquilo = dia5.puntaje_movimiento(base, "$")
        salto = dia5.puntaje_movimiento(np.append(base[:-1], base[-2] * 1.05), "$")
        self.assertGreater(salto, 10)
        self.assertLess(tranquilo, 4)

    def test_tasas_se_miden_en_diferencia(self):
        # Con % la variación es en puntos: un salto de 0,5 pp sobre un ruido de 0,05 pp.
        rng = np.random.default_rng(1)
        v = 30 + rng.normal(0, 0.05, 80)
        v[-1] = v[-2] + 0.5
        self.assertGreater(dia5.puntaje_movimiento(v, "% TNA"), 5)

    def test_pocos_datos_no_puntua(self):
        self.assertIsNone(dia5.puntaje_movimiento([1, 2, 3, 4], "$"))


class Nuevos(unittest.TestCase):
    def _pub(self, iso, titular="Inflación de octubre: 2,2% mensual"):
        return {"publicado_iso": iso, "url": "serie/x/", "apertura": {"titular": titular, "titular_en": titular + " EN"}}

    def test_ventana_de_dias_habiles(self):
        pubs = {"a": self._pub("2026-11-27", "viernes"),   # 3 hábiles antes del miércoles 02/12: entra
                "b": self._pub("2026-11-26", "jueves"),    # 4 hábiles antes: afuera
                "c": self._pub("2026-12-01", "martes"),
                "d": self._pub(None, "sin fecha")}
        out = dia5.nuevos(pubs, HOY, 3, set())
        self.assertEqual([x["texto"] for x in out], ["martes", "viernes"])
        self.assertEqual(out[0]["tipo"], "nuevo")
        self.assertEqual(out[0]["texto_en"], "martes EN")

    def test_feriado_estira_la_ventana(self):
        out = dia5.nuevos({"a": self._pub("2026-11-26")}, HOY, 3, {date(2026, 11, 30)})
        self.assertEqual(len(out), 1)

    def test_futuro_no_entra(self):
        self.assertEqual(dia5.nuevos({"a": self._pub("2026-12-03")}, HOY, 3, set()), [])


class Armar(unittest.TestCase):
    def setUp(self):
        rng = np.random.default_rng(2)
        ruido = lambda n, s: 100 * np.cumprod(1 + rng.normal(0, s, n))
        blue = ruido(60, 0.002); blue[-1] = blue[-2] * 1.06      # el que más se movió
        mep = ruido(60, 0.002)
        self.hist = pd.concat([
            _diaria("Dólar oficial", ruido(60, 0.001)),
            _diaria("Riesgo país", ruido(60, 0.01)),
            _diaria("Dólar blue", blue),
            _diaria("Dólar MEP", mep),
            _diaria("Viejo", ruido(60, 0.002), fin=pd.Timestamp("2026-11-20")),
            _diaria("En revisión", ruido(60, 0.002) * np.r_[np.ones(59), 2]),
        ])
        self.inds = [{"nombre": n, "titular_regla": "direccion"} for n in
                     ("Dólar oficial", "Riesgo país", "Dólar blue", "Dólar MEP", "Viejo")]
        self.inds.append({"nombre": "En revisión", "titular_regla": "direccion", "aviso": "Dato en revisión"})
        self.cards = {i["nombre"]: _card(i["nombre"], f"{i['nombre']} sube el 01/12", i["nombre"].lower().replace(" ", "-"))
                      for i in self.inds}
        self.cfg = {"fijos": ["Dólar oficial", "Riesgo país"], "variables": 2, "ventana_habiles": 3}

    def _armar(self, pubs=None):
        return dia5.armar(self.cfg, self.cards, self.inds, self.hist, pubs, HOY, set(), URL, _frec, _resumen)

    def test_sin_publicaciones_completa_con_movimientos(self):
        d = self._armar()
        self.assertEqual([i["tipo"] for i in d["items"]], ["fijo", "fijo", "movimiento", "movimiento"])
        self.assertEqual(d["items"][2]["texto"], "Dólar blue sube el 01/12")
        nombres = " ".join(i["texto"] for i in d["items"])
        self.assertNotIn("Viejo", nombres)          # su último dato no es del cierre
        self.assertNotIn("En revisión", nombres)    # aviso: nunca como variable
        self.assertEqual(d["cierre"], "2026-12-01")
        self.assertEqual(d["cabecera"], "El día en 5 datos · cierre del mar 01/12")
        self.assertEqual(d["cabecera_en"], "The day in 5 figures · Tue 01/12 close")

    def test_publicaciones_primero(self):
        pubs = {"ipc": {"publicado_iso": "2026-12-01", "url": "serie/inflacion-mensual/",
                        "apertura": {"titular": "Inflación de noviembre: 2,0% mensual", "titular_en": "Inflation EN"}}}
        d = self._armar(pubs)
        self.assertEqual([i["tipo"] for i in d["items"]], ["fijo", "fijo", "nuevo", "movimiento"])
        self.assertEqual(d["items"][2]["href"], "serie/inflacion-mensual/")

    def test_fijo_sin_titular_usa_nombre_y_valor(self):
        self.cards["Riesgo país"].update(titular="Riesgo país", valor="985", unidad="puntos")
        d = self._armar()
        self.assertEqual(d["items"][1]["texto"], "Riesgo país: 985 puntos")

    def test_tuit_entra_en_280(self):
        d = self._armar()
        for t in (d["tuit"], d["tuit_en"]):
            self.assertLessEqual(len(t) - len(t.splitlines()[-1]) + dia5.LARGO_URL_TUIT, dia5.LIMITE_TUIT)
        self.assertTrue(d["tuit"].endswith(URL))
        self.assertTrue(d["tuit_en"].endswith(URL + "?lang=en"))

    def test_tuit_largo_saca_fechas_y_despues_lineas(self):
        largas = [f"Una línea bastante larga número {k} que explica algo del mercado el 01/12" for k in range(5)]
        t = dia5.tuit("Cabecera", largas, URL, r" el \d{1,2}/\d{1,2}")
        self.assertNotIn("el 01/12", t)
        self.assertLessEqual(len(t) - len(URL) + dia5.LARGO_URL_TUIT, dia5.LIMITE_TUIT)
        self.assertLess(t.count("•"), 5)

    def test_tuit_conserva_la_fecha_de_otro_dia(self):
        self.cards["Riesgo país"]["titular"] = "El riesgo país sube a 985 puntos el 30/11"
        for n in self.cards:
            self.cards[n]["titular_en"] = self.cards[n]["titular"].replace(" el ", " on ") + " and a long tail of words"
        d = self._armar()
        self.assertIn("on 30/11", d["tuit_en"])
        self.assertNotIn("on 01/12", d["tuit_en"])

    def test_sin_config(self):
        self.assertIsNone(dia5.armar(None, {}, [], self.hist, None, HOY, set(), URL, _frec, _resumen))


class HomeYMail(unittest.TestCase):
    DIA = {"fecha": "2026-12-02", "cierre": "2026-12-01", "cabecera": "El día en 5 datos · cierre del mar 01/12",
           "cabecera_en": "The day in 5 figures · Tue 01/12 close", "tuit": "t", "tuit_en": "t en",
           "items": [{"tipo": "fijo", "texto": "El dólar oficial sube a $1.452 el 01/12",
                      "texto_en": "The official dollar rises to $1,452 on 01/12", "href": "serie/dolar-oficial/"},
                     {"tipo": "nuevo", "texto": "Inflación de noviembre: 2,0% mensual",
                      "texto_en": "Inflation in November: 2.0% m/m", "href": None}]}

    def test_home(self):
        h = pagina_home.html_dia5(self.DIA)
        self.assertIn('id="el-dia"', h)
        self.assertIn('data-en="The official dollar rises to $1,452 on 01/12"', h)
        self.assertIn('data-en="Tue 01/12 close"', h)
        self.assertIn('href="serie/dolar-oficial/"', h)
        self.assertIn("Dato nuevo", h)
        self.assertEqual(pagina_home.html_dia5(None), "")

    def test_mail_solo_el_de_hoy(self):
        uc = {"fecha": "2026-12-02", "agenda": {"calendario": {"estado": "ok"}, "publicaciones": {}}, "dia5": self.DIA}
        vista, _ = mail_agenda.seleccionar(uc, "2026-12-02", {})
        h = mail_agenda.html_dia5(vista, URL)
        self.assertIn("El día en 5 datos", h)
        self.assertIn(URL + "serie/dolar-oficial/", h)
        vieja, _ = mail_agenda.seleccionar(uc, "2026-12-03", {})
        self.assertEqual(mail_agenda.html_dia5(vieja, URL), "")
        otro_dia = dict(uc, dia5=dict(self.DIA, fecha="2026-12-01"))
        v2, _ = mail_agenda.seleccionar(otro_dia, "2026-12-02", {})
        self.assertEqual(mail_agenda.html_dia5(v2, URL), "")


if __name__ == "__main__":
    unittest.main()
