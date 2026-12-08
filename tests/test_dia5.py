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

URL = "https://ejemplo.github.io/monitor/"


FERIADOS = {date(2026, 12, 7), date(2026, 12, 8), date(2026, 11, 23)}


def _ruedas(nombre, valores, fin, extra_no_habiles=()):
    """Serie con un dato por rueda hasta `fin` (sin fines de semana ni FERIADOS) + datos repetidos en días sin
    rueda (como ArgentinaDatos con el dólar), que nunca se tienen que mirar."""
    dias, d = [], pd.Timestamp(fin)
    while len(dias) < len(valores):
        if d.weekday() < 5 and d.date() not in FERIADOS:
            dias.append(d)
        d -= pd.Timedelta(days=1)
    df = pd.DataFrame({"indicador": nombre, "fecha": dias[::-1], "valor": valores})
    basura = pd.DataFrame({"indicador": nombre, "fecha": [pd.Timestamp(x) for x in extra_no_habiles],
                           "valor": [valores[-1] * 1.5] * len(extra_no_habiles)})
    return pd.concat([df, basura]) if len(basura) else df


class Calendario(unittest.TestCase):
    def test_rueda_de_referencia(self):
        con_datos = {date(2026, 12, 4), date(2026, 12, 3), date(2026, 12, 9), date(2026, 12, 7), date(2026, 12, 6)}
        tarde, maniana = dia5.time(17, 30), dia5.time(6, 30)
        # doble feriado: mar 08/12 -> vie 04/12 (los datos del dom 06 y del lun 07 no cuentan)
        self.assertEqual(dia5.rueda_de_referencia(con_datos, date(2026, 12, 8), maniana, FERIADOS), date(2026, 12, 4))
        # día hábil normal a la tarde: la rueda de hoy; a la mañana: la de ayer
        self.assertEqual(dia5.rueda_de_referencia(con_datos, date(2026, 12, 9), tarde, FERIADOS), date(2026, 12, 9))
        self.assertEqual(dia5.rueda_de_referencia(con_datos, date(2026, 12, 9), maniana, FERIADOS), date(2026, 12, 4))
        # domingo
        self.assertEqual(dia5.rueda_de_referencia(con_datos, date(2026, 12, 6), tarde, FERIADOS), date(2026, 12, 4))

    def test_modo_semana(self):
        vie, lun = date(2026, 12, 4), date(2026, 12, 14)
        self.assertFalse(dia5.modo_semana(vie, vie, FERIADOS))                       # viernes a la tarde
        self.assertTrue(dia5.modo_semana(vie, date(2026, 12, 5), FERIADOS))          # sábado
        self.assertTrue(dia5.modo_semana(vie, date(2026, 12, 6), FERIADOS))          # domingo
        self.assertTrue(dia5.modo_semana(date(2026, 12, 11), lun, FERIADOS))         # lunes a la mañana
        self.assertFalse(dia5.modo_semana(lun, lun, FERIADOS))                       # lunes a la tarde
        self.assertTrue(dia5.modo_semana(vie, date(2026, 12, 8), FERIADOS))          # doble feriado
        self.assertTrue(dia5.modo_semana(date(2026, 11, 20), date(2026, 11, 23), FERIADOS))   # fin de semana largo

    def test_feriado_simple_entre_semana(self):
        no_hab = {date(2026, 11, 26)}                       # jueves
        mie, vie = date(2026, 11, 25), date(2026, 11, 27)
        self.assertFalse(dia5.modo_semana(mie, date(2026, 11, 26), no_hab))       # un solo día sin rueda
        self.assertEqual(dia5.rueda_comparacion(vie, False, no_hab), mie)        # el vie se compara con el mié
        self.assertEqual(dia5.feriados_entre(mie, vie, no_hab), [date(2026, 11, 26)])

    def test_comparacion(self):
        self.assertEqual(dia5.rueda_comparacion(date(2026, 12, 9), False, FERIADOS), date(2026, 12, 4))
        self.assertEqual(dia5.rueda_comparacion(date(2026, 12, 4), True, FERIADOS), date(2026, 11, 27))
        # fin de semana largo: semana antes cae en feriado -> la rueda anterior a ese feriado
        self.assertEqual(dia5.rueda_comparacion(date(2026, 11, 30), True, FERIADOS), date(2026, 11, 20))


class Puntaje(unittest.TestCase):
    def test_salto_grande_puntua_mas_que_ruido(self):
        rng = np.random.default_rng(0)
        base = 1000 * np.cumprod(1 + rng.normal(0, 0.002, 100))
        self.assertLess(dia5.puntaje_movimiento(base, "pct"), 4)
        self.assertGreater(dia5.puntaje_movimiento(np.append(base[:-1], base[-2] * 1.05), "pct"), 10)

    def test_tasas_en_diferencia(self):
        rng = np.random.default_rng(1)
        v = 30 + rng.normal(0, 0.05, 80)
        v[-1] = v[-2] + 0.5
        self.assertGreater(dia5.puntaje_movimiento(v, "pp"), 5)

    def test_pocos_datos(self):
        self.assertIsNone(dia5.puntaje_movimiento([1, 2, 3, 4], "pct"))


class Textos(unittest.TestCase):
    def test_lineas(self):
        es, en = dia5.texto_linea("El dólar MEP", {"titular_formato": "$ {}"}, "$/USD (venta)", 1480, 1.23, "pct", False)
        self.assertEqual(es, "El dólar MEP sube 1,2% a $ 1.480")
        self.assertEqual(en, "The MEP dollar rises 1.2% to ARS 1,480")
        es, en = dia5.texto_linea("El riesgo país", {}, "puntos básicos", 612, -12, "pb", True)
        self.assertEqual(es, "El riesgo país baja 12 puntos en la semana a 612")
        self.assertEqual(en, "Country risk falls 12 points this week to 612")
        es, _ = dia5.texto_linea("Las reservas", {}, "% TNA", 28.5, -0.8, "pp", False)
        self.assertEqual(es, "Las reservas bajan 0,8 pp a 28,5%")

    def test_tipo(self):
        self.assertEqual(dia5.tipo_cambio("% TNA"), "pp")
        self.assertEqual(dia5.tipo_cambio("puntos básicos"), "pb")
        self.assertEqual(dia5.tipo_cambio("$/USD (venta)"), "pct")
        self.assertEqual(dia5.tipo_cambio("puntos"), "pct")      # un índice (S&P Merval): variación %


class Nuevos(unittest.TestCase):
    def _pub(self, iso, titular="Inflación de octubre: 2,2% mensual"):
        return {"publicado_iso": iso, "url": "serie/x/", "apertura": {"titular": titular, "titular_en": titular + " EN"}}

    def test_periodo(self):
        pubs = {"a": self._pub("2026-12-04", "viernes"), "b": self._pub("2026-12-03", "jueves"),
                "c": self._pub("2026-12-09", "futuro"), "d": self._pub(None, "sin fecha")}
        out = dia5.nuevos(pubs, date(2026, 12, 3), date(2026, 12, 4))
        self.assertEqual([x["texto"] for x in out], ["viernes"])
        self.assertEqual(out[0]["texto_en"], "viernes EN")
        self.assertEqual(len(dia5.nuevos(pubs, date(2026, 11, 27), date(2026, 12, 8))), 2)


class Armar(unittest.TestCase):
    """Hoy = mar 08/12/2026 (doble feriado lun 07 y mar 08): La semana en 5 datos, al cierre del vie 04/12."""
    HOY = date(2026, 12, 8)
    FIN = "2026-12-04"

    def setUp(self):
        rng = np.random.default_rng(2)
        caminata = lambda n, s: 100 * np.cumprod(1 + rng.normal(0, s, n))
        oficial = caminata(80, 0.001); oficial[-1] = oficial[-6] * 1.004
        mep = caminata(80, 0.002); mep[-1] = mep[-6] * 1.08           # el dólar que más se movió en la semana
        blue = caminata(80, 0.002); blue[-1] = blue[-6] * 1.01
        riesgo = 600 + np.cumsum(rng.normal(0, 3, 80)); riesgo[-1] = riesgo[-6]   # no se movió: afuera
        caucion = 30 + rng.normal(0, 0.3, 80); caucion[-1] = caucion[-6] + 3
        tir = 9 + rng.normal(0, 0.05, 80); tir[-1] = tir[-6] - 0.4
        merval = caminata(80, 0.01); merval[-1] = merval[-6] * 1.3      # en revisión: nunca entra
        feriados_con_dato = ["2026-12-05", "2026-12-06", "2026-12-07", "2026-12-08"]
        self.hist = pd.concat([
            _ruedas("Dólar oficial", oficial, self.FIN, feriados_con_dato),
            _ruedas("Dólar MEP", mep, self.FIN, feriados_con_dato),
            _ruedas("Dólar blue", blue, self.FIN, feriados_con_dato),
            _ruedas("Riesgo país (EMBI)", riesgo, self.FIN, ["2026-12-07"]),
            _ruedas("Caución en pesos (1 día)", caucion, self.FIN),
            _ruedas("TIR GD30 (USD)", tir, self.FIN),
            _ruedas("S&P MERVAL", merval, self.FIN),
            _ruedas("Tasa TAMAR (total bancos)", 30 + rng.normal(0, .1, 80), "2026-12-03"),   # sin dato el 04/12
        ])
        self.inds = [
            {"nombre": "Dólar oficial", "unidad": "$/USD (venta)", "titular_formato": "$ {}", "titular_sujeto": "El dólar oficial"},
            {"nombre": "Dólar MEP", "unidad": "$/USD (venta)", "titular_formato": "$ {}", "titular_sujeto": "El dólar MEP"},
            {"nombre": "Dólar blue", "unidad": "$/USD (venta)", "titular_formato": "$ {}", "titular_sujeto": "El dólar blue"},
            {"nombre": "Riesgo país (EMBI)", "unidad": "puntos básicos", "titular_sujeto": "El riesgo país"},
            {"nombre": "Caución en pesos (1 día)", "unidad": "% TNA"},
            {"nombre": "TIR GD30 (USD)", "unidad": "% anual", "solo_componente": True},
            {"nombre": "Curva de rendimientos (AL30/GD30/GD35)", "vista": "overlay", "series": ["TIR GD30 (USD)"]},
            {"nombre": "S&P MERVAL", "unidad": "puntos", "aviso": "Dato en revisión"},
            {"nombre": "Tasa TAMAR (total bancos)", "unidad": "% TNA", "titular_sujeto": "La TAMAR"},
        ]
        self.cfg = {"maximo": 5, "fijos": ["dolar", "riesgo"], "una_sola": ["dolar"], "categorias": {
            "dolar": [{"serie": "Dólar oficial"}, {"serie": "Dólar MEP"}, {"serie": "Dólar blue"}],
            "riesgo": [{"serie": "Riesgo país (EMBI)"}],
            "bonos": [{"serie": "TIR GD30 (USD)", "sujeto": "La TIR del GD30"}],
            "tasas": [{"serie": "Caución en pesos (1 día)", "sujeto": "La caución en pesos a 1 día"},
                      {"serie": "Tasa TAMAR (total bancos)"}],
            "acciones": [{"serie": "S&P MERVAL", "sujeto": "El S&P Merval"}]}}

    def _armar(self, hoy=None, hora=dia5.time(6, 30), pubs=None):
        return dia5.armar(self.cfg, self.inds, self.hist, pubs, hoy or self.HOY, FERIADOS, URL, hora=hora)

    def test_doble_feriado_semana(self):
        d = self._armar()
        self.assertTrue(d["semana"])
        self.assertEqual(d["cierre"], "2026-12-04")
        self.assertEqual(d["comparacion"], "2026-11-27")
        self.assertEqual(d["titulo"], "La semana en 5 datos")
        self.assertEqual(d["sub"], "al cierre del vie 04/12 · sin rueda lun 07 y mar 08 por feriado")
        self.assertEqual(d["sub_en"], "as of Fri 04/12 close · no trading Mon 07 and Tue 08 (holiday)")
        textos = [i["texto"] for i in d["items"]]
        dolares = [t for t in textos if "dólar" in t]
        self.assertEqual(len(dolares), 1)                              # un solo dólar
        self.assertTrue(dolares[0].startswith("El dólar MEP sube 8,0% en la semana"))
        self.assertEqual(d["items"][0]["tipo"], "fijo")
        self.assertFalse(any("riesgo" in t for t in textos))          # no se movió
        self.assertFalse(any("Merval" in t for t in textos))          # en revisión
        self.assertFalse(any("TAMAR" in t for t in textos))           # sin dato el 04/12
        self.assertIn("La caución en pesos a 1 día sube 3,0 pp en la semana a", " ".join(textos))
        gd30 = [i for i in d["items"] if "GD30" in i["texto"]][0]
        self.assertEqual(gd30["href"], "serie/curva-de-rendimientos/")

    def test_dia_habil_normal_compara_con_la_rueda_anterior(self):
        self.hist = pd.concat([self.hist, _ruedas("Dólar oficial", [200.0], "2026-12-09"),
                               _ruedas("Dólar MEP", [100.0], "2026-12-09")])
        d = self._armar(hoy=date(2026, 12, 9), hora=dia5.time(17, 45))
        self.assertFalse(d["semana"])
        self.assertEqual((d["cierre"], d["comparacion"]), ("2026-12-09", "2026-12-04"))
        self.assertEqual(d["titulo"], "El día en 5 datos")
        self.assertEqual(d["sub"], "cierre del mié 09/12 · sin rueda lun 07 y mar 08 por feriado")
        # todas las líneas del mismo cierre: sólo las series con dato el 09/12
        self.assertTrue(all("dólar" in i["texto"] for i in d["items"] if i["tipo"] != "nuevo"))
        self.assertEqual(len(d["items"]), 1)

    def test_viernes_a_la_tarde_es_del_dia(self):
        d = self._armar(hoy=date(2026, 12, 4), hora=dia5.time(17, 45))
        self.assertFalse(d["semana"])
        self.assertEqual((d["cierre"], d["comparacion"]), ("2026-12-04", "2026-12-03"))
        self.assertEqual(d["sub"], "cierre del vie 04/12")

    def test_domingo_es_de_la_semana(self):
        d = self._armar(hoy=date(2026, 12, 6), hora=dia5.time(10, 0))
        self.assertTrue(d["semana"])
        self.assertEqual(d["sub"], "al cierre del vie 04/12")

    def test_lunes_a_la_maniana_es_de_la_semana(self):
        d = self._armar(hoy=date(2026, 11, 30), hora=dia5.time(6, 30))
        self.assertTrue(d["semana"])
        self.assertEqual(d["cierre"], "2026-11-27")

    def test_datos_nuevos_del_periodo(self):
        pubs = {"ipc": {"publicado_iso": "2026-12-03", "url": "serie/inflacion-mensual/",
                        "apertura": {"titular": "Inflación de noviembre: 2,0% mensual", "titular_en": "Inflation EN"}}}
        d = self._armar(pubs=pubs)
        tipos = [i["tipo"] for i in d["items"]]
        self.assertEqual(tipos[:2], ["fijo", "nuevo"])
        self.assertEqual(d["items"][1]["href"], "serie/inflacion-mensual/")
        self.assertLessEqual(len(d["items"]), 5)

    def test_tope_por_categoria(self):
        it = lambda s, p: {"serie": s, "puntaje": p, "texto": s}
        por_cat = {"bonos": [it("a", 9), it("b", 8), it("c", 7)], "dolar": [it("x", 1), it("y", 5)]}
        out = dia5.seleccionar(por_cat, ["dolar"], [], 5, {"dolar"}, 2)
        self.assertEqual([i["serie"] for i in out], ["y", "a", "b"])

    def test_tuit_entra_en_280(self):
        d = self._armar()
        for t in (d["tuit"], d["tuit_en"]):
            self.assertLessEqual(len(t) - len(t.splitlines()[-1]) + dia5.LARGO_URL_TUIT, dia5.LIMITE_TUIT)
        self.assertTrue(d["tuit"].endswith(URL))
        self.assertTrue(d["tuit_en"].endswith(URL + "?lang=en"))

    def test_tuit_largo_saca_lineas(self):
        largas = [f"Una línea bastante larga número {k} que explica algo del mercado y sigue un rato más" for k in range(5)]
        t = dia5.tuit("Cabecera", largas, URL)
        self.assertLessEqual(len(t) - len(URL) + dia5.LARGO_URL_TUIT, dia5.LIMITE_TUIT)
        self.assertLess(t.count("•"), 5)

    def test_sin_config_o_sin_datos(self):
        self.assertIsNone(dia5.armar(None, [], self.hist, None, self.HOY, set(), URL))
        self.assertIsNone(dia5.armar(self.cfg, self.inds, self.hist.iloc[0:0], None, self.HOY, FERIADOS, URL))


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
        self.assertIn("● Nuevo · INDEC", h)                 # chip, no texto entre corchetes
        self.assertEqual(pagina_home.html_dia5(None), "")

    COMPLETO = {"fecha": "2026-12-08", "cierre": "2026-12-04", "titulo": "La semana en 5 datos", "sub": "al cierre del vie 04/12",
                "tuit": "t", "tuit_en": "t", "items": [
                    {"tipo": "fijo", "texto": "La brecha cambiaria baja 2,4 pp en la semana a 6,4%", "texto_en": "x",
                     "href": "serie/brecha-cambiaria/", "etiqueta": "Brecha cambiaria", "etiqueta_en": "FX gap",
                     "valor_txt": "6,4%", "valor_txt_en": "6.4%", "var_txt": "−2,4 pp", "var_txt_en": "−2.4 pp", "dir": -1,
                     "spark": [8.1, 8.7, 9.0, 7.2, 6.4]},
                    {"tipo": "movimiento", "texto": "La caución sube", "texto_en": "y", "href": None, "etiqueta": "Caución 1 día",
                     "etiqueta_en": "1-day repo", "valor_txt": "25,5%", "valor_txt_en": "25.5%", "var_txt": "+4,1 pp",
                     "var_txt_en": "+4.1 pp", "dir": 1, "spark": [21.0, 23.8, 25.5]}]}

    def test_home_alternativa_c(self):
        h = pagina_home.html_dia5(self.COMPLETO)
        self.assertEqual(h.count('class="d5-f'), 2)
        self.assertIn('class="d5-f lead"', h)                       # el 1.º, destacado
        self.assertIn('<span class="d5-var baja" data-en="▼ −2.4 pp"><span class="fl">▼</span> −2,4 pp</span>', h)
        self.assertIn('<span class="d5-var sube"', h)
        self.assertIn('class="d5-chip mov"', h)
        self.assertEqual(h.count("<svg class=\"d5-sp\""), 2)      # tendencia
        self.assertIn('data-en="FX gap"', h)

    def test_mail_alternativa_c(self):
        uc = {"fecha": "2026-12-08", "agenda": {"calendario": {"estado": "ok"}, "publicaciones": {}}, "dia5": self.COMPLETO}
        vista, _ = mail_agenda.seleccionar(uc, "2026-12-08", {})
        h = mail_agenda.html_dia5(vista, URL)
        self.assertIn("▼ −2,4 pp", h)
        self.assertIn("6,4%", h)
        self.assertIn("↕ Se movió", h)
        self.assertNotIn("<svg", h)                                  # los clientes de mail no muestran SVG
        self.assertIn(mail_agenda.spark_texto([8.1, 8.7, 9.0, 7.2, 6.4]), h)

    def test_var_txt(self):
        self.assertEqual(dia5.var_txt(-37, "pb", "puntos básicos"), ("−37 pb", "−37 bp"))
        self.assertEqual(dia5.var_txt(4.1, "pp", "%"), ("+4,1 pp", "+4.1 pp"))

    def test_spark_texto(self):
        self.assertEqual(mail_agenda.spark_texto([1, 2, 3]), "▁▅█")
        self.assertEqual(len(mail_agenda.spark_texto(list(range(30)))), 12)
        self.assertEqual(mail_agenda.spark_texto([5]), "")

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
