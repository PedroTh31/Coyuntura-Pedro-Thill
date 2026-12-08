"""Inglés del sitio (ronda Twitter, Bloque 1). Sin red."""
import json
import re
import sys
import tempfile
import unittest
from pathlib import Path

import yaml

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))
import i18n  # noqa: E402
import sitio  # noqa: E402

CFG = yaml.safe_load((RAIZ / "indicadores.yaml").read_text(encoding="utf-8"))


class TestDiccionario(unittest.TestCase):
    def test_es_y_en_con_las_mismas_claves(self):
        self.assertEqual(i18n.problemas(*i18n.cargar()), [])

    def test_todo_texto_del_yaml_tiene_ingles(self):
        """Todo texto nuevo, en ES y EN: nombres, unidades, subtítulos, etiquetas, avisos, temas, secciones y los
        datos clave de la home."""
        m = i18n.mapa(*i18n.cargar())
        faltan = set()
        for ind in CFG["indicadores"] + CFG["indicadores_financiera"]:
            for k in ("nombre", "unidad", "subtitulo", "etiqueta", "aviso", "tabla", "unidad_linea", "unidad_izq",
                      "unidad_der"):
                v = ind.get(k)
                if isinstance(v, str) and v.strip() and v not in m and not re.fullmatch(r"[%\s]*", v):
                    faltan.add(f"{k}: {v}")
        for t in CFG["temas"]:
            for txt in [t["titulo"]] + [s["titulo"] for s in t["secciones"] if s.get("titulo")]:
                if txt not in m:
                    faltan.add(f"tema/sección: {txt}")
        for d in CFG["home"]["datos_clave"]:
            if d.get("etiqueta") and d["etiqueta"] not in m:
                faltan.add(f"home: {d['etiqueta']}")
        self.assertEqual(sorted(faltan), [], "agregar a i18n/es.json y i18n/en.json")

    def test_rotulos_del_sitio(self):
        m = i18n.mapa(*i18n.cargar())
        for t in (sitio.NAV_HOME, sitio.NAV_AGENDA, sitio.NAV_COYUNTURA, sitio.NAV_DATOS, "Descargas"):
            self.assertIn(t, m)


class TestJs(unittest.TestCase):
    def test_generar(self):
        with tempfile.TemporaryDirectory() as d:
            v = i18n.generar(Path(d))
            js = (Path(d) / "i18n" / "en.js").read_text(encoding="utf-8")
        self.assertEqual(v, i18n.version_actual())
        self.assertIn('"Dólar oficial": "Official dollar"', js)
        self.assertIn("window.i18nAplicar", js)
        for patron, flags, _ in i18n.PATRONES:   # que todos compilen como regex (sintaxis compatible)
            re.compile(patron.replace("(?<", "(?P<"))
            self.assertIn(flags, ("", "g"))

    def test_head(self):
        h = i18n.head_js("../", "abc")
        self.assertIn('src="../i18n/en.js?v=abc"', h)
        self.assertIn("localStorage", h)
        self.assertIn("try{", h)

    def test_paginas_lo_llevan(self):
        h = sitio.pagina("t", "S", "sub", "", "", inicio="../")
        self.assertIn("../i18n/en.js", h)
        self.assertIn(i18n.PIE_JS, h)
        self.assertIn("data-lang-toggle", h)
        self.assertIn("__I18N__", (RAIZ / "dashboard.py").read_text(encoding="utf-8"))

    def test_diccionario_roto_falla_ruidoso(self):
        with tempfile.TemporaryDirectory() as d:
            c = Path(d)
            (c / "es.json").write_text(json.dumps({"ui": {"a": "Hola", "b": "Chau"}}), encoding="utf-8")
            (c / "en.json").write_text(json.dumps({"ui": {"a": "Hello"}}), encoding="utf-8")
            with self.assertRaises(ValueError):
                i18n.generar(Path(d), carpeta=c)



class TestNotasEn(unittest.TestCase):
    """Etapa 3: toda nota metodológica (yaml y extras de run.py) tiene su versión en inglés, con los mismos links.
    Si una nota en español cambia, este test falla hasta actualizar i18n/notas_en.json (clave = hash del texto)."""

    def _notas_es(self):
        y = yaml.safe_load((RAIZ / "indicadores.yaml").read_text(encoding="utf-8"))
        notas = {i["nombre"]: i["nota"] for i in y["indicadores"] + y["indicadores_financiera"] if i.get("nota")}
        import ast
        src = (RAIZ / "run.py").read_text(encoding="utf-8")
        patron = re.compile(r'    nota = (\((?:.|\n)*?\))\n    return \{"card"')
        for i, n in enumerate(patron.findall(src)):
            notas[f"run.py #{i + 1}"] = ast.literal_eval(n)
        return notas

    def test_toda_nota_tiene_traduccion_con_los_mismos_links(self):
        faltan, links = [], []
        for nombre, es in self._notas_es().items():
            en = i18n.nota_en(es)
            if not en:
                faltan.append(nombre)
            elif re.findall(r'href="([^"]+)"', es) != re.findall(r'href="([^"]+)"', en):
                links.append(nombre)
        self.assertEqual(faltan, [], "notas sin inglés (o cambiadas en español): actualizar i18n/notas_en.json")
        self.assertEqual(links, [])

    def test_atributo_html_escapado(self):
        self.assertEqual(i18n.attr_en_html('a <a href="x">b</a>'),
                         ' data-en-html="a &lt;a href=&quot;x&quot;&gt;b&lt;/a&gt;"')
        self.assertEqual(i18n.attr_en_html(None), "")


if __name__ == "__main__":
    unittest.main()
