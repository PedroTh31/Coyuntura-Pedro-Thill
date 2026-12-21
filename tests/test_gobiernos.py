"""Bloque 6 de la ronda post-Twitter: líneas de gobierno (6.1) y variantes de card m/m · i.a. (6.2). Sin red."""
import re
import sys
import unittest
from pathlib import Path

import pandas as pd
import yaml

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))

import dashboard  # noqa: E402
import gobiernos  # noqa: E402


class TestYaml(unittest.TestCase):
    def test_orden_y_fuente(self):
        g = gobiernos.cargar()
        self.assertGreaterEqual(len(g), 30)
        for x in g:
            self.assertRegex(str(x["fecha"]), r"^\d{4}-\d{2}-\d{2}$")
            self.assertTrue(x["fuente"].startswith("https://www.casarosada.gob.ar/"), x)
            self.assertTrue(x["es"] and x["en"])
        fechas = [str(x["fecha"]) for x in g]
        self.assertEqual(fechas, sorted(fechas))

    def test_decisiones_de_pedro(self):
        por_fecha = {str(x["fecha"]): x for x in gobiernos.cargar()}
        # De facto: todo el período en una línea, con todos los nombres y el rótulo "de facto".
        self.assertEqual(por_fecha["1976-03-24"]["es"], "Gobierno de facto (Videla, Viola, Galtieri, Bignone)")
        self.assertTrue(por_fecha["1976-03-24"]["de_facto"])
        self.assertIn("De facto", por_fecha["1966-06-28"]["en"])
        # 2001: sólo Duhalde; los interinos van en la nota.
        self.assertIn("2002-01-02", por_fecha)
        for f in ("2001-12-21", "2001-12-23", "2001-12-30"):
            self.assertNotIn(f, por_fecha)
        for n in ("Puerta", "Rodríguez Saá", "Camaño"):
            self.assertIn(n, gobiernos.NOTA_ES)
            self.assertIn(n, gobiernos.NOTA_EN)
        self.assertEqual(por_fecha["2023-12-10"]["es"], "Milei")

    def test_para_js(self):
        js = gobiernos.para_js()
        self.assertEqual(set(js[0]), {"fecha", "es", "en"})


class TestCards(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with open(RAIZ / "indicadores.yaml", encoding="utf-8") as f:
            cls.cfg = yaml.safe_load(f)
        cls.todos = cls.cfg["indicadores"] + cls.cfg.get("indicadores_financiera", [])

    def test_cards_con_gobiernos(self):
        con = {i["nombre"] for i in self.todos if i.get("gobiernos")}
        for n in ("Inflación mensual (IPC)", "Riesgo país (EMBI)", "Base monetaria", "Dólar oficial",
                  "PBI per cápita de largo plazo (ARKLEMS)",
                  "Inflación mensual por categoría (Núcleo/Regulados/Estacionales)"):
            self.assertIn(n, con)
        # Nunca en los paneles de mercado ni en las referencias.
        for i in self.todos:
            if i.get("gobiernos"):
                self.assertFalse(i.get("solo_referencia"), i["nombre"])

    def test_variante_ia_de_categorias(self):
        ind = next(i for i in self.todos if i["nombre"].startswith("Inflación mensual por categoría"))
        nombres = {i["nombre"] for i in self.todos}
        (v,) = ind["variantes"]
        self.assertEqual(v["clave"], "ia")
        self.assertEqual(len(v["series"]), len(ind["series"]))
        for n in v["series"]:
            self.assertIn(n, nombres)

    def test_fechas_mes(self):
        g = pd.DataFrame({"fecha": pd.to_datetime(["2026-09-30", "2026-10-31"]), "valor": [2.1, 2.3]})
        r = dashboard._fechas_card({"fechas_mes": True}, g)
        self.assertEqual(list(r["fecha"].dt.day), [1, 1])
        self.assertIs(dashboard._fechas_card({}, g), g)

    def test_transformaciones_con_variantes(self):
        fechas = pd.date_range("2024-01-01", periods=14, freq="MS")
        filas = []
        for n, k in (("A m/m", 1), ("B m/m", 2), ("A i.a.", 10), ("B i.a.", 20)):
            filas += [{"fecha": f, "indicador": n, "valor": k + j} for j, f in enumerate(fechas)]
        hist = pd.DataFrame(filas)
        ind = {"nombre": "X", "variantes": [{"clave": "ia", "series": ["A i.a.", "B i.a."], "unidad": "% i.a."}]}
        sj = {"kind": "overlay", "unidad": "% mensual", "full_dates": [f.isoformat() for f in fechas],
              "datasets": [{"label": "A m/m"}, {"label": "B m/m"}]}
        d = dashboard._transformaciones_card(ind, sj, hist)
        self.assertEqual(list(d), ["ia"])
        self.assertEqual(d["ia"]["unidad"], "% i.a.")
        self.assertEqual(d["ia"]["y"][1][:2], [20.0, 21.0])


class TestHtml(unittest.TestCase):
    def test_boton_solo_en_la_serie(self):
        c = {"i": 3, "nombre": "X", "unidad": "%", "valor": "1", "gobiernos": True}
        html = dashboard._card_cell(c, solo_grafico=True)
        self.assertIn('class="filtros gob-sel" data-idx="3"', html)
        self.assertIn("Gobiernos", html)
        self.assertIn("hidden", re.search(r'<p class="gob-nota"[^>]*>', html).group(0))
        self.assertNotIn("gob-sel", dashboard._card_cell(c))   # la card del tema no lo lleva

    def test_plugin_registrado(self):
        src = (RAIZ / "dashboard.py").read_text(encoding="utf-8")
        self.assertIn("Chart.register(etiquetasDirectas, tramoSinDatos, lineaCero, lineasGobierno)", src)
        # mejoras de Norberto, Bloque 1.3: prendido de entrada salvo que alguien lo haya apagado
        self.assertIn("localStorage.getItem('coy_gobiernos') !== '0'", src)

    def test_de_facto_con_rotulo_corto(self):
        filas = gobiernos.para_js()
        df = [g for g in filas if g["es"].startswith("Gobierno de facto")]
        self.assertTrue(df)
        self.assertTrue(all(g["corto"] == "Gob. de facto" and g["corto_en"] == "De facto gov." for g in df))
        self.assertTrue(all("corto" not in g for g in filas if not g["es"].startswith("Gobierno de facto")))


if __name__ == "__main__":
    unittest.main()
