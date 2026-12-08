"""Descargas en CSV y metadatos para compartir (ronda Twitter, Bloque 1). Sin red."""
import sys
import tempfile
import unittest
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import descargas  # noqa: E402
import sitio  # noqa: E402


def _hist(filas):
    return pd.DataFrame(filas, columns=["fecha", "indicador", "bloque", "unidad", "valor"]).assign(
        fecha=lambda d: pd.to_datetime(d["fecha"]))


class TestCsv(unittest.TestCase):
    def test_mensual_a_fin_de_mes_va_al_primer_dia(self):
        h = _hist([("2026-09-30", "X", "b", "%", 2.1), ("2026-10-31", "X", "b", "%", 2.3)])
        self.assertEqual(descargas.csv_serie(h, "mensual"), "fecha,valor\n2026-09-01,2.1\n2026-10-01,2.3\n")

    def test_diaria_conserva_fecha_y_saca_nulos(self):
        h = _hist([("2026-11-27", "X", "b", "$", 1600.5), ("2026-11-26", "X", "b", "$", None)])
        self.assertEqual(descargas.csv_serie(h, "diaria"), "fecha,valor\n2026-11-27,1600.5\n")

    def test_trimestral(self):
        h = _hist([("2026-06-30", "X", "b", "%", 7.9)])
        self.assertEqual(descargas.csv_serie(h, "trimestral"), "fecha,valor\n2026-04-01,7.9\n")


class TestCatalogo(unittest.TestCase):
    INDS = [{"nombre": "A (IPC)", "fuente": "datos_gob", "id": "x", "unidad": "%", "nota": "Ver <a href='u'>la fuente</a>."},
            {"nombre": "A (IPC)", "solo_referencia": True},
            {"nombre": "Combo", "vista": "overlay", "series": ["A (IPC)", "B"]},
            {"nombre": "Reservas", "vista": "reservas_combo", "fuente": "bcra", "id_variable": 1},
            {"nombre": "Sin datos", "fuente": "bcra"}]

    def test_publicables(self):
        nombres = [i["nombre"] for i in descargas.series_publicables(self.INDS)]
        self.assertEqual(nombres, ["A (IPC)", "Reservas", "Sin datos"])   # la vista sin fuente propia no va

    def test_catalogo_y_archivos(self):
        h = _hist([("2026-09-01", "A (IPC)", "b", "%", 1.0), ("2026-10-01", "A (IPC)", "b", "%", 2.0),
                   ("2026-10-01", "Huérfana", "b", "%", 9.0)])
        filas = descargas.catalogo(h, self.INDS, lambda i: "INDEC", lambda i, f: "mensual", {"A (IPC)": "a"})
        self.assertEqual(len(filas), 1)   # sin datos -> afuera; huérfana (no está en el yaml) -> afuera
        f = filas[0]
        self.assertEqual((f["slug"], f["desde"], f["hasta"], f["pagina"]), ("a-ipc", "2026-09-01", "2026-10-01", "serie/a/"))
        self.assertEqual(f["nota"], "Ver la fuente.")
        with tempfile.TemporaryDirectory() as d:
            docs = Path(d)
            (docs / "datos").mkdir()
            (docs / "datos" / "vieja.csv").write_text("x")
            descargas.generar(h, filas, "30/11/2026", sitio.TEMAS_NAV, docs=docs)
            self.assertEqual(sorted(p.name for p in (docs / "datos").iterdir()), ["a-ipc.csv", "catalogo.csv"])
            cat = (docs / "datos" / "catalogo.csv").read_text(encoding="utf-8").splitlines()
            self.assertEqual(cat[0], ",".join(descargas.COLUMNAS_CATALOGO))
            pagina = (docs / "descargas" / "index.html").read_text(encoding="utf-8")
            self.assertIn('href="../datos/a-ipc.csv"', pagina)
            self.assertIn('property="og:url" content="https://pedroth31.github.io/Coyuntura-Pedro-Thill/descargas/"', pagina)

    def test_pagina_de_serie(self):
        series = lambda i: i.get("series") or [i["nombre"]]
        inds = [{"nombre": "Combo", "vista": "overlay", "series": ["A", "B"]}, {"nombre": "A"},
                {"nombre": "C", "solo_componente": True},
                {"nombre": "Sec", "vista": "sectores_bar", "sectores": [{"emae": "E1", "empleo": "J1"}]}]
        p = descargas.pagina_de_serie(inds, series, lambda i: i["nombre"].lower())
        self.assertEqual(p, {"A": "a", "B": "combo", "E1": "sec", "J1": "sec"})   # A tiene card propia

    def test_links_serie_solo_publicadas(self):
        html = descargas.links_serie(["A (IPC)", "Z"], "../../", {"A (IPC)"})
        self.assertIn('href="../../datos/a-ipc.csv"', html)
        self.assertNotIn("z.csv", html)
        self.assertEqual(descargas.links_serie(["Z"], "../../", set()), "")


class TestMetaCompartir(unittest.TestCase):
    def test_tags_y_escape(self):
        m = sitio.meta_compartir('Inflación "núcleo"', "<b>Baja</b> a 1,5%", "serie/x/")
        self.assertIn('<meta property="og:title" content="Inflación &quot;núcleo&quot;">', m)
        self.assertIn('<meta property="og:description" content="Baja a 1,5%">', m)
        self.assertIn('<meta name="twitter:card" content="summary_large_image">', m)
        self.assertIn('content="https://pedroth31.github.io/Coyuntura-Pedro-Thill/img/compartir.png"', m)
        self.assertTrue((Path(__file__).resolve().parent.parent / "docs" / sitio.IMAGEN_COMPARTIR).exists())
        self.assertIn('<link rel="canonical" href="https://pedroth31.github.io/Coyuntura-Pedro-Thill/serie/x/">', m)

    def test_pagina_sin_ruta_no_lleva_meta(self):
        html = sitio.pagina("T", "S", "sub", "", "")
        self.assertNotIn("og:title", html)
        self.assertIn("og:title", sitio.pagina("T", "S", "sub", "", "", ruta=""))


class TestDiccionario(unittest.TestCase):
    """Bloque 5: página Datos, diccionario de series."""
    def test_codigo(self):
        eq = {"148.3_X": {"tabla": "ipc_nacional"}}
        self.assertEqual(descargas.codigo({"fuente": "bcra", "id_variable": 15}), "BCRA idVariable 15")
        self.assertEqual(descargas.codigo({"id": "148.3_X", "fuente_primaria": "indec_api"}, eq),
                         "API INDEC ipc_nacional · datos.gob.ar 148.3_X")
        self.assertEqual(descargas.codigo({"calculo": "real", "nominal_id": "a", "deflactor_id": "b"}),
                         "datos.gob.ar a, b")
        self.assertEqual(descargas.codigo({"fuente": "dolar", "casa": "blue"}), "casa: blue")

    def test_calculo(self):
        self.assertEqual(descargas.calculo_txt({"calculo": "interanual"}), "variación % interanual")
        self.assertEqual(descargas.calculo_txt({"calculo": "nuevo"}), "nuevo")
        self.assertEqual(descargas.calculo_txt({"fuente": "bcra"}), "")

    def test_todo_calculo_del_yaml_tiene_descripcion(self):
        import yaml
        cfg = yaml.safe_load((Path(__file__).resolve().parents[1] / "indicadores.yaml").read_text(encoding="utf-8"))
        calc = {i["calculo"] for k in ("indicadores", "indicadores_financiera") for i in cfg.get(k) or [] if i.get("calculo")}
        self.assertEqual(sorted(calc - set(descargas.CALCULOS)), [])

    def test_pagina(self):
        h = pd.DataFrame({"indicador": "A", "fecha": pd.to_datetime(["2026-01-01", "2026-02-01"]), "valor": [1.0, 2.0]})
        ind = [{"nombre": "A", "fuente": "bcra", "id_variable": 7, "unidad": "%", "nota": "Nota <b>x</b>.",
                "descripcion": "Una tasa."}]
        filas = descargas.catalogo(h, ind, lambda i: "BCRA", lambda i, f: "mensual", {"A": "a"}, {"A": "Tasas"})
        self.assertEqual(filas[0]["tema"], "Tasas")
        self.assertEqual(filas[0]["codigo"], "BCRA idVariable 7")
        html = descargas.html_pagina(filas, "hoy", None)
        self.assertIn('<tr data-tema="Tasas">', html)
        self.assertIn("<summary>Diccionario</summary>", html)
        self.assertIn("Nota <b>x</b>.", html)
        self.assertIn('<option value="Tasas">', html)
        cat = descargas.csv_catalogo(filas)
        self.assertTrue(cat.startswith(",".join(descargas.COLUMNAS_CATALOGO)))
        self.assertNotIn("_nota_html", cat)


if __name__ == "__main__":
    unittest.main()
