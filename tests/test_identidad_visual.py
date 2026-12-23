"""Bloque de identidad visual (09/11/2026): contraste de la paleta, escala de 5A/Máx (D), firma (C1/C3). Sin red."""
import unittest
from pathlib import Path

import yaml

import dashboard as D
import pagina_home
import sitio
from tema import TEMA

RAIZ = Path(__file__).resolve().parent.parent


def _lum(h):
    def lin(c):
        c /= 255
        return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4
    r, g, b = (lin(int(h[i:i + 2], 16)) for i in (1, 3, 5))
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contraste(a, b):
    la, lb = sorted((_lum(a), _lum(b)), reverse=True)
    return (la + 0.05) / (lb + 0.05)


class TestContraste(unittest.TestCase):
    def test_texto_aa_sobre_blanco(self):
        for k in ("principal_1", "principal_2", "texto", "texto_2", "texto_3", "atrasado"):
            self.assertGreaterEqual(contraste(TEMA[k], TEMA["fondo"]), 4.5, k)

    def test_principal_3_llega_a_3_para_graficos(self):
        self.assertGreaterEqual(contraste(TEMA["principal_3"], TEMA["fondo"]), 3.0)

    def test_etiqueta_de_principal_3_va_en_principal_2(self):
        s = (RAIZ / "dashboard.py").read_text(encoding="utf-8")
        self.assertIn("r === 2 ? TEMA.principal_2 : col", s)
        self.assertIn("etiqueta:{ u:s.unidad_der, arriba:13, color:TEMA.principal_2 }", s)


def _sj_linea(vals, kind="line"):
    return {"i": 0, "kind": kind, "full_y": vals, "full_x": ["a"] * len(vals), "full_dates": ["2020-01-01"] * len(vals)}


class TestNegativos(unittest.TestCase):
    """Decisión B de Pedro (09/11/2026): negativos en bordó medio, nombrado así en todos los textos visibles."""
    def test_bordo_medio(self):
        from tema import NOMBRE_COLOR
        self.assertEqual(TEMA["negativo"], "#A3505C")
        self.assertEqual(NOMBRE_COLOR["negativo"], "bordó")
        self.assertGreaterEqual(contraste(TEMA["negativo"], TEMA["fondo"]), 4.5)

    def test_textos_visibles_dicen_bordo(self):
        self.assertIn("El bordó marca sólo los valores negativos", pagina_home.html_acerca("09/11/2026 10:00"))
        tabla = D._tabla_semaforo([{"nombre": "S", "ia": -2.0, "men": 0.5, "acum": 3.0}], "sep-26")
        self.assertIn("bordó: -1% o menos", tabla)
        self.assertIn("Azul: +1% o más", tabla)
        self.assertNotIn("arena", tabla)
        s = (RAIZ / "dashboard.py").read_text(encoding="utf-8")
        self.assertIn('.replace("__COLOR_NEG__", json.dumps(NOMBRE_COLOR["negativo"]', s)
        self.assertNotIn("en arena", s)


class TestEscalaLarga(unittest.TestCase):
    def test_nominal_en_pesos_positiva_va_en_log(self):
        self.assertEqual(D.escala_larga({"nominal_pesos": True}, _sj_linea([1.0, 10.0, None, 100.0])), "log")
        self.assertEqual(D.escala_larga({"escala_log_largo": True}, {
            "kind": "overlay", "datasets": [{"full_y": [1, 2]}, {"full_y": [3, None]}]}), "log")

    def test_con_negativos_sin_max(self):
        sj = {"kind": "overlay", "barras": True, "datasets": [{"full_y": [5, -3]}, {"full_y": [2, 1]}]}
        self.assertEqual(D.escala_larga({"nominal_pesos": True}, sj), "sin_max")
        self.assertEqual(D.escala_larga({"nominal_pesos": True}, _sj_linea([0, 4])), "sin_max")

    def test_sin_marca_o_ya_log_o_barras_no_cambia(self):
        self.assertIsNone(D.escala_larga({}, _sj_linea([1, 1000])))
        self.assertIsNone(D.escala_larga({"nominal_pesos": True, "escala_log": True}, _sj_linea([1, 1000])))
        self.assertIsNone(D.escala_larga({"nominal_pesos": True}, _sj_linea([1, 1000], kind="bar")))
        self.assertIsNone(D.escala_larga({"nominal_pesos": True}, _sj_linea([])))

    def _card(self, **kw):
        return dict(i=7, nombre="N", valor="1", unidad="$", grupo="g", slug="n", **kw)

    def test_card_log_lleva_rotulo_oculto_y_maximo(self):
        h = D._card_cell(self._card(escala_larga="log"))
        self.assertIn('<span class="escala-log" data-idx="7" hidden>escala logarítmica</span>', h)
        self.assertIn('data-rango="todo"', h)

    def test_card_sin_max(self):
        h = D._card_cell(self._card(escala_larga="sin_max"))
        self.assertNotIn('data-rango="todo"', h)
        self.assertIn('data-rango="5a"', h)
        self.assertNotIn("escala-log", h)

    def test_card_normal_igual_que_antes(self):
        h = D._card_cell(self._card())
        self.assertIn('data-rango="todo"', h)
        self.assertNotIn("escala-log", h)

    def test_js_cambia_la_escala_en_5a_y_max(self):
        s = (RAIZ / "dashboard.py").read_text(encoding="utf-8")
        self.assertIn("if (serie.escala_larga === 'log') {", s)
        self.assertIn("const log = forz ? forz === 'logarithmic' : (rango === '5a' || rango === 'todo');", s)
        self.assertIn("data-escala=\"logarithmic\"", s)   # selector de escala de la página de serie (Bloque 2.5)
        self.assertEqual(D.RANGOS_LOG, ("5a", "todo"))

    def test_yaml_marca_las_series_nominales(self):
        cfg = yaml.safe_load((RAIZ / "indicadores.yaml").read_text(encoding="utf-8"))
        marcadas = {i["nombre"] for i in cfg["indicadores"] + cfg["indicadores_financiera"]
                    if i.get("escala_log_largo") or i.get("nominal_pesos")}
        for n in ("Base monetaria", "Préstamos al sector privado", "PBI nominal (precios corrientes)",
                  "Resultado fiscal (primario y financiero)", "Dólar oficial", "Dólar blue", "Dólar MEP", "Dólar CCL",
                  "Agregados monetarios (M1, M2, M3)", "Depósitos bancarios (privado vs. público)"):
            self.assertIn(n, marcadas)


class TestUnSoloRedondeo(unittest.TestCase):
    """La etiqueta del gráfico y la card redondean el mismo dato una sola vez (23/12/2026: 65,8 y 65,9)."""

    def test_punto_conserva_decimales(self):
        self.assertEqual(D._punto(65.8462), 65.8462)
        self.assertEqual(D.titulares.fmt_valor(65.8462, "índice"), D.titulares.fmt_valor(D._punto(65.8462), "índice"))
        self.assertEqual(D._punto(12345.6789), 12345.68)


class TestFirma(unittest.TestCase):
    def test_firma_en_la_cabecera(self):
        # Ronda Twitter, Bloque 1: la firma lleva al lado el botón ES/EN.
        # Bloque 11 post-Twitter: debajo, la bajada del sitio.
        # 11/12/2026: el subtítulo "Monitor de coyuntura" va arriba de la firma.
        firma = ('<div class="bajada-sitio">Monitor de coyuntura</div>'
                 '<div class="firma">por <a href="../acerca/">Pedro Thill</a> '
                 + sitio.i18n.BOTON + '</div>')
        self.assertEqual(sitio.firma("../"), firma)
        h = sitio.pagina("t", "Sitio", "sub", "", "", inicio="../")
        self.assertIn(firma, h)
        self.assertIn("__FIRMA__", (RAIZ / "dashboard.py").read_text(encoding="utf-8"))

    def test_acerca_con_autor_y_sin_fred(self):
        h = pagina_home.html_acerca("09/11/2026 10:00")
        self.assertIn('<div class="autor-n">Pedro Thill' + sitio.boton_linkedin() + '</div>', h)
        self.assertNotIn("FRED", h)
        self.assertIn("H.15", h)



class TestLinkedin(unittest.TestCase):
    def test_boton_en_pie_y_acerca_no_en_cabecera(self):
        # Pre-lanzamiento (11/12/2026): ícono chico al lado de "Pedro Thill", abre el perfil en otra pestaña.
        # 12/12/2026 (revisión mobile, pedido de Pedro): fuera del header; queda en el pie y en Acerca.
        b = sitio.boton_linkedin()
        self.assertIn('href="https://www.linkedin.com/in/pedro-thill-286076218/" target="_blank" rel="noopener"', b)
        self.assertNotIn("li-btn", sitio.firma("../"))
        self.assertIn("por Pedro Thill" + b, sitio.pie_sitio("../"))
        self.assertIn(b, pagina_home.html_acerca("x"))


class TestResumenDiario(unittest.TestCase):
    def test_pct_y_pp(self):
        import pandas as pd
        idx = pd.to_datetime(["2026-10-30", "2026-11-02", "2026-11-28", "2026-12-01", "2026-12-02", "2026-12-03"])
        s = pd.Series([100.0, 101.0, 104.0, 110.0, 108.0, 109.0], index=idx)
        r = D.resumen_diario(s, "pct")
        self.assertAlmostEqual(r["var_dia"], (109 / 108 - 1) * 100)
        self.assertEqual(r["fecha_30"], pd.Timestamp("2026-11-02"))     # último dato <= 03/11
        self.assertAlmostEqual(r["var_30"], (109 / 101 - 1) * 100)
        self.assertEqual(r["max"], (110.0, pd.Timestamp("2026-12-01")))  # sólo diciembre
        self.assertEqual(r["min"], (108.0, pd.Timestamp("2026-12-02")))
        self.assertAlmostEqual(D.resumen_diario(s, "pp")["var_dia"], 1.0)
        self.assertIsNone(D.resumen_diario(s.iloc[:1], "pct"))


if __name__ == "__main__":
    unittest.main()


class TestNombreRadar(unittest.TestCase):
    """Bloque 11 post-Twitter: "Radar AR" (09/12/2026); desde el 11/12/2026 "radAR", con el AR destacado en la cabecera."""

    def test_nombre_en_cabecera_pestania_y_tarjeta(self):
        h = sitio.pagina(f"Precios · {sitio.NOMBRE_SITIO}", sitio.NOMBRE_SITIO, "sub", "", "", inicio="../",
                         descripcion="d", ruta="precios/")
        self.assertIn("<title>Precios · radAR</title>", h)
        self.assertIn('<a href="../">rad<span class="marca-ar">AR</span></a></h1>', h)
        self.assertIn('<div class="bajada-sitio">Monitor de coyuntura</div>', h)
        self.assertIn('property="og:site_name" content="radAR"', h)
        self.assertIn('<link rel="icon" type="image/svg+xml" href="../img/favicon.svg">', h)
        for f in ("favicon.svg", "favicon-32.png", "apple-touch-icon.png", "compartir.png"):
            self.assertTrue((RAIZ / "docs" / "img" / f).exists(), f)

    def test_sin_el_nombre_viejo_en_el_codigo(self):
        for f in ("sitio.py", "dashboard.py", "pagina_home.py", "pagina_calendario.py", "descargas.py", "coyuntura.py",
                  "enviar_mail.py", "i18n/es.json", "i18n/en.json"):
            s = (RAIZ / f).read_text(encoding="utf-8")
            for viejo in ("Monitor de coyuntura · Argentina", "Argentina Economic Monitor", "Coyuntura Argentina ·", "Radar AR"):
                self.assertNotIn(viejo, s.replace('antes "Monitor de coyuntura · Argentina"', ""), f"{viejo} en {f}")

    def test_mail(self):
        import enviar_mail as M
        msg, _ = M.armar_mensaje("<p>x</p>", "cuenta@ejemplo.com", "")
        self.assertTrue(msg["Subject"].startswith("radAR · "))
        self.assertEqual(msg["From"], "radAR <cuenta@ejemplo.com>")
        self.assertIn("Ver el radAR completo →", M.armar_html([], [], []))


class TestRevisionMobile(unittest.TestCase):
    # 12/12/2026, pre-lanzamiento: revisión mobile completa.
    def test_pantalla_completa_es_un_modal_propio(self):
        d = (RAIZ / "dashboard.py").read_text(encoding="utf-8")
        self.assertIn("fs-modal", d)
        self.assertNotIn("requestFullscreen", d)   # en el iPhone no existe para elementos que no son <video>
        for k in ("popstate", "Escape", "orientationchange", "100dvh"):
            self.assertIn(k, d)

    def test_tablas_con_scroll_propio_y_botones_de_44(self):
        self.assertIn(sitio.JS_TABLAS, sitio.nav_sitio("", sitio.NAV_HOME))
        self.assertIn("position:sticky; left:0", sitio.CSS_IDENTIDAD)
        self.assertIn("min-height:44px", sitio.CSS_IDENTIDAD)

    def test_minis_con_carga_diferida(self):
        for f in ("dashboard.py", "pagina_home.py"):
            self.assertIn("IntersectionObserver", (RAIZ / f).read_text(encoding="utf-8"))
