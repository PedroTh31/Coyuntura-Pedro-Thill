"""Bloque E2: mapeo de temas (temas.py + bloque `temas:` de indicadores.yaml), slugs y home. Sin red."""
import unittest
from pathlib import Path

import pandas as pd
import yaml

import pagina_home as H
import sitio
import temas as T

RAIZ = Path(__file__).resolve().parent.parent
CFG = yaml.safe_load((RAIZ / "indicadores.yaml").read_text(encoding="utf-8"))
LISTA = CFG["indicadores"] + [i for i in CFG["indicadores_financiera"] if not i.get("solo_referencia")]


class TestMapeoTemas(unittest.TestCase):
    def test_cada_card_en_un_solo_tema(self):
        temas, sin_tema, inexistentes = T.completar(CFG["temas"], LISTA)
        self.assertEqual(sin_tema, [], "cards sin tema en indicadores.yaml")
        self.assertEqual(inexistentes, [], "ítems de `temas:` que no son cards")
        self.assertEqual(T.repetidos(CFG["temas"]), [])

    def test_ocho_temas_en_el_orden_del_nav(self):
        self.assertEqual([(t["titulo"], t["slug"]) for t in CFG["temas"]], sitio.TEMAS_NAV)

    def test_solo_referencia_no_es_item(self):
        ref = [i for i in CFG["indicadores_financiera"] if i.get("solo_referencia")]
        self.assertTrue(ref)
        self.assertTrue(all(T.item_de(i) is None for i in ref))

    def test_decisiones_d8(self):
        de = T.tema_de_item(CFG["temas"])
        self.assertEqual(de["Riesgo país (EMBI)"], "mercados")
        self.assertEqual(de["PBI nominal (precios corrientes)"], "actividad")
        for n in ("Tasa TAMAR bancos privados (bonos duales)", "Tasa BADLAR (bancos privados)",
                  "Tasa de plazo fijo a 30 días"):
            self.assertEqual(de[n], "tasas", n)
        self.assertEqual(de["Depósitos: sector privado en pesos"], "dinero")   # Bloque 8 post-Twitter (Pedro)
        self.assertEqual(de["Base monetaria"], "dinero")
        for n in ("Caución en pesos (1 día)", "Caución en dólares (1 día)",
                  "CER (Coeficiente de Estabilización de Referencia)", T.ACCIONES):
            self.assertEqual(de[n], "mercados", n)
        for n in (T.BONOS, T.MURO, "Curva de rendimientos (AL30/GD30/GD35)",
                  "Spread GD30 vs. Treasury de igual duración"):
            self.assertEqual(de[n], "bonos-en-dolares", n)
        self.assertEqual(de["Canje MEP/CCL"], "dolar-y-reservas")
        self.assertNotIn(T.DDF, de)   # #37: el dólar futuro del MAE se sacó (queda /futuros/, A3)

    def test_card_sin_tema_no_desaparece(self):
        nueva = {"nombre": "Serie nueva", "bloque": "fiscal", "grupo": "Fiscal"}
        temas, sin_tema, _ = T.completar(CFG["temas"], LISTA + [nueva])
        self.assertEqual(sin_tema, ["Serie nueva"])
        fiscal = next(t for t in temas if t["slug"] == "fiscal-y-deuda")
        self.assertEqual(fiscal["secciones"][-1], {"titulo": T.SIN_TEMA, "items": ["Serie nueva"]})
        # la lista original no se toca
        self.assertNotIn(T.SIN_TEMA, [s["titulo"] for t in CFG["temas"] for s in t["secciones"]])

    def test_extra_ausente_no_va_a_sin_tema(self):
        sin_muro = [t for t in (T.completar(CFG["temas"], LISTA, extras_presentes=())[1])]
        self.assertEqual(sin_muro, [])

    def test_indicadores_de_incluye_componentes(self):
        precios = next(t for t in CFG["temas"] if t["slug"] == "precios")
        inds = T.indicadores_de(precios, LISTA)
        nombres = [i["nombre"] for i in inds]
        self.assertIn("IPC división: Salud", nombres)            # componente de la incidencia
        self.assertIn("Inflación mensual (IPC)", nombres)
        self.assertNotIn("Dólar oficial", nombres)

    def test_semaforo_y_tablas(self):
        de = T.tema_de_item(CFG["temas"])
        self.assertEqual(de[T.SEMAFORO], "actividad")
        self.assertEqual(de[T.COMEX], "sector-externo")   # 10d.6: el resumen reemplaza las tablas por rubro y uso


class TestSlugs(unittest.TestCase):
    def test_slugs_unicos(self):
        nombres = list(T.items_esperados(LISTA))
        slugs = [sitio.slug(n) for n in nombres]
        self.assertEqual(len(slugs), len(set(slugs)))

    def test_ejemplos(self):
        self.assertEqual(sitio.slug("Inflación mensual (IPC)"), "inflacion-mensual")
        self.assertEqual(sitio.slug("Deuda pública bruta / PBI"), "deuda-publica-bruta-pbi")
        self.assertEqual(sitio.slug("Cualquiera", {"slug": "fijo"}), "fijo")


class TestSitio(unittest.TestCase):
    def test_mail_de_contacto(self):
        # Pre-lanzamiento (11/12/2026): mailto común, no "#".
        pie = sitio.pie_sitio("../")
        self.assertIn('href="mailto:pedrothill31@gmail.com"', pie)
        self.assertNotIn('href="#"', pie)
        self.assertIn("linkedin.com/in/pedro-thill-286076218", pie)
        self.assertNotIn("github.com", pie)   # Bloque 9 post-Twitter: el código es privado
        self.assertIn("9 de julio de 2026", pie)

    def test_nav(self):
        nav = sitio.nav_sitio("../", "Precios")
        self.assertIn('href="../"', nav)
        self.assertIn('href="../calendario/?vista=semana"', nav)
        self.assertIn('<a href="../precios/" class="activo">Precios</a>', nav)


class TestHome(unittest.TestCase):
    def test_datos_clave(self):
        dc = CFG["home"]["datos_clave"]
        self.assertEqual(len(dc), 9)
        de = T.tema_de_item(CFG["temas"])
        por_nombre = {i["nombre"]: i for i in LISTA}
        slugs = [t["slug"] for t in CFG["temas"]]
        for d in dc:
            # card de un tema, o serie sin card con página propia (`pagina_serie: <tema>`, ej. EMAE)
            self.assertTrue(d["card"] in de or por_nombre[d["card"]].get("pagina_serie") in slugs, d)
        self.assertEqual(por_nombre["EMAE (actividad económica)"]["pagina_serie"], "actividad")

    def test_redireccion_anclas(self):
        js = H.js_redireccion()
        for a in ("precios", "monetario_financiero", "externo", "real", "social", "fiscal", "mercados"):
            self.assertIn(f'"{a}"', js)
        slugs = {t["slug"] + "/" for t in CFG["temas"]}
        self.assertTrue(set(sitio.REDIRECCION_ANCLAS.values()) <= slugs)

    def test_mini(self):
        f = pd.date_range("2020-01-31", periods=40, freq="ME")
        h = pd.DataFrame({"indicador": "x", "fecha": f, "valor": range(40)})
        m = H._mini(h, "x", "%", True)
        self.assertEqual(len(m["y"]), 24)
        self.assertEqual(m["x"][-1], "abr-23")
        self.assertTrue(m["bar"])
        f = pd.bdate_range("2024-01-01", "2026-11-06")
        h = pd.DataFrame({"indicador": "d", "fecha": f, "valor": 1.0})
        m = H._mini(h, "d", "$", False)
        self.assertLessEqual(len(m["y"]), 262)

    def test_html_home(self):
        datos = [dict(etiqueta="Inflación mensual", valor="1,9", unidad="% mensual",
                      cambio={"signo": 1, "texto": "+0,2 pp", "ref": "ago-26"}, frescura='<div class="cf">x</div>',
                      href="precios/#inflacion-mensual", mini={"x": ["a", "b"], "y": [1, 2], "u": "%", "bar": True})]
        tr = [dict(slug="precios", titulo="Precios", n=4, titulares=["La inflación mensual sube a 1,9% en septiembre"])]
        ag = {"calendario": {"estado": "ok", "hoy": [], "esta_semana": [{"dia": "jue 12/11", "hora": "16 h", "titulos": ["IPC de octubre"]}]},
              "atrasados": [{"texto": "Comercio exterior (ICA) · ago-26 · ⚠ atrasado"}], "graves": [{"texto": "a"}, {"texto": "b"}]}
        out = H.html(datos, tr, ag, "07/11/2026 18:40")
        self.assertIn('href="precios/#inflacion-mensual"', out)
        self.assertIn("IPC de octubre", out)
        self.assertLess(out.index("<h2>Datos clave</h2>"), out.index("<h2>Temas</h2>"))   # datos clave, temas, agenda
        self.assertLess(out.index("<h2>Temas</h2>"), out.index('id="agenda"'))
        # Pre-lanzamiento (11/12/2026): "Datos demorados" va sólo en /estado/.
        self.assertNotIn("Datos demorados", out)
        self.assertNotIn("sin datos nuevos de la fuente", out)
        self.assertIn("▲", out)
        self.assertIn("mailto:pedrothill31@gmail.com", out)   # pre-lanzamiento: mailto común
        self.assertIn("Calendario del INDEC no disponible hoy", H.html(datos, tr, None, "x"))

    def test_acerca(self):
        out = H.html_acerca("07/11/2026")
        self.assertIn("9 de julio de 2026", out)
        self.assertIn("mailto:pedrothill31@gmail.com", out)   # pre-lanzamiento: mailto común
        self.assertNotIn("[canal a definir]", out)


if __name__ == "__main__":
    unittest.main()


class TestRedireccionTemaPartido(unittest.TestCase):
    """Ronda Twitter, Bloque 1: dinero-y-credito se partió en tasas, dinero y credito."""

    def test_anclas_van_a_su_tema_nuevo(self):
        import pagina_home
        temas_cfg = [{"slug": "tasas", "slug_anterior": "viejo", "secciones": [{"titulo": "", "items": ["TAMAR"]}]},
                     {"slug": "dinero", "slug_anterior": "viejo", "secciones": [{"titulo": "", "items": ["Base"]}]},
                     {"slug": "otro", "secciones": [{"titulo": "", "items": ["X"]}]}]
        r = pagina_home.redirecciones_de_temas(temas_cfg, T.tema_de_item(temas_cfg),
                                               {"TAMAR": "tasa-tamar", "Base": "base-monetaria", "X": "x"})
        self.assertEqual(r, {"viejo": ("../tasas/", {"tasa-tamar": "../tasas/#tasa-tamar",
                                                     "base-monetaria": "../dinero/#base-monetaria"})})
        html = pagina_home.html_redireccion(*r["viejo"])
        self.assertIn('location.replace(m[h]||"../tasas/")', html)

    def test_yaml_dinero_y_credito(self):
        viejos = {t["slug"]: t.get("slug_anterior") for t in CFG["temas"]}
        self.assertEqual([s for s, v in viejos.items() if v == "dinero-y-credito"], ["tasas", "dinero", "credito"])


class TestLineaActualizacion(unittest.TestCase):
    def test_dice_cuando_se_actualiza(self):
        # Infra de lanzamiento, Bloque 3 (12/12/2026): macro a las 11:30, 14:30 y 17:30 de los días hábiles; en una
        # liviana, además, de cuándo es la última completa.
        import pagina_home
        self.assertEqual(pagina_home.linea_actualizacion("14/12/2026 06:38", "11/12 17:42", "mercado: cierre del vie 11/12"),
                         "Actualizado 14/12/2026 06:38 · macro: días hábiles a las 11:30, 14:30 y 17:30 (última, 11/12 17:42)"
                         " · mercado: cierre del vie 11/12")
        self.assertEqual(pagina_home.linea_actualizacion("14/12/2026 17:41"),
                         "Actualizado 14/12/2026 17:41 · macro: días hábiles a las 11:30, 14:30 y 17:30")

    def test_sabado_y_feriado(self):
        # Fin de semana o feriado: la parte macro no cambia y el mercado dice la última rueda.
        import pagina_home
        from datetime import date, datetime
        sab = pagina_home.estado_mercado(datetime(2026, 12, 12, 13, 0))
        fer = pagina_home.estado_mercado(datetime(2026, 12, 8, 13, 0), {date(2026, 12, 7), date(2026, 12, 8)})
        self.assertEqual(pagina_home.linea_actualizacion("12/12/2026 06:40", None, sab),
                         "Actualizado 12/12/2026 06:40 · macro: días hábiles a las 11:30, 14:30 y 17:30 · mercado: cierre del vie 11/12")
        self.assertEqual(fer, "mercado: cierre del vie 04/12")

    def test_traduccion(self):
        import re
        import i18n
        txt = "macro: días hábiles a las 11:30, 14:30 y 17:30 (última, 11/12 17:42)"
        for pat, _, rep in i18n.PATRONES:
            txt = re.sub(pat, rep.replace("$", "\\"), txt)
        self.assertEqual(txt, "macro: business days at 11:30, 14:30 and 17:30 (latest, 11/12 17:42)")


class TestEstadoMercado(unittest.TestCase):
    # 12/12/2026 (pedido de Pedro): "en rueda" sólo en horario de rueda (día hábil, 11 a 17 h); si no, la última rueda.
    def _e(self, *dt, fer=()):
        import pagina_home
        from datetime import date, datetime
        return pagina_home.estado_mercado(datetime(*dt), {date.fromisoformat(f) for f in fer})

    def test_sabado_a_la_madrugada(self):
        self.assertEqual(self._e(2026, 12, 12, 0, 12), "mercado: cierre del vie 11/12")

    def test_en_rueda(self):
        self.assertEqual(self._e(2026, 12, 11, 11, 0), "mercado: en rueda, cada 30 s")
        self.assertEqual(self._e(2026, 12, 11, 16, 59), "mercado: en rueda, cada 30 s")

    def test_antes_y_despues_de_la_rueda(self):
        self.assertEqual(self._e(2026, 12, 11, 17, 30), "mercado: cierre del vie 11/12")
        self.assertEqual(self._e(2026, 12, 14, 10, 0), "mercado: cierre del vie 11/12")   # lunes antes de las 11
        self.assertEqual(self._e(2026, 12, 14, 6, 30), "mercado: cierre del vie 11/12")

    def test_feriado(self):
        self.assertEqual(self._e(2026, 12, 8, 12, 0, fer=["2026-12-08"]), "mercado: cierre del lun 07/12")
        self.assertEqual(self._e(2026, 12, 9, 9, 0, fer=["2026-12-08"]), "mercado: cierre del lun 07/12")

    def test_home_lo_recalcula_en_el_navegador(self):
        import pagina_home
        from datetime import date, datetime
        h = pagina_home.html([], [], None, "12/12/2026 00:12", no_habiles={date(2026, 12, 8)}, ahora=datetime(2026, 12, 12, 0, 12))
        self.assertIn('class="mercado-estado"', h)
        self.assertIn("mercado: cierre del vie 11/12", h)
        self.assertNotIn("en rueda, cada 30 s</span>", h)
        self.assertIn("2026-12-08", h)   # feriados para el JS


class TestContadorPortada(unittest.TestCase):
    """Pre-lanzamiento (11/12/2026): los temas que son sólo paneles no dicen "0 series" en la portada."""

    def test_paneles_cuentan_aparte(self):
        import pagina_home
        import temas as T
        tms = [{"slug": "futuros", "titulo": "Futuros", "secciones": [{"items": [T.FUTUROS]}]},
               {"slug": "bonos-en-dolares", "titulo": "Bonos", "secciones": [{"items": [T.BONOS]}, {"items": ["A", "B"]}]}]
        cards = {"A": {"nombre": "A"}, "B": {"nombre": "B"}}
        r = pagina_home.resumen_temas(tms, cards)
        self.assertEqual(pagina_home.contador_tema(r[0]["n"], r[0]["paneles"]), "1 panel")
        self.assertEqual(r[0]["titulares"], [T.FUTUROS])
        self.assertEqual(pagina_home.contador_tema(r[1]["n"], r[1]["paneles"]), "2 series · 1 panel")


class TestHomeSinScriptAnidado(unittest.TestCase):
    def test_un_solo_script_por_bloque(self):
        # 12/12/2026: JS_MERCADO traía su propio <script> dentro del <script> de la página y rompía todo el JS de la home.
        import pagina_home
        self.assertNotIn("<script>", pagina_home.JS_MERCADO)
        self.assertNotIn("<script>", pagina_home.JS_MINIS)
