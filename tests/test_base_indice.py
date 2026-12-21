"""Mejoras de Norberto, Bloque 1: base común dic-2023 = 100 de los índices, vista inicial Máx y "Elegí tu rango"."""
import sys
import unittest
from pathlib import Path

import pandas as pd
import yaml

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ))

import base_indice  # noqa: E402
import dashboard  # noqa: E402


def _h(nombre, fechas, valores):
    return pd.DataFrame({"fecha": pd.to_datetime(fechas), "indicador": nombre, "valor": valores})


class TestRebasar(unittest.TestCase):
    def test_mensual_dic_2023_igual_100_sin_tocar_el_original(self):
        h = _h("I", ["2023-11-01", "2023-12-01", "2024-01-01"], [90.0, 120.0, 132.0])
        inds = [{"nombre": "I", "unidad": "índice 2004=100"}]
        r, cfg, sin = base_indice.rebasar(h, inds)
        self.assertEqual([round(v, 6) for v in r["valor"]], [75.0, 100.0, 110.0])
        self.assertEqual(h["valor"].iloc[1], 120.0)
        self.assertEqual(cfg[0]["unidad"], "índice dic-2023 = 100")
        self.assertTrue(cfg[0]["base_comun"])
        self.assertEqual(inds[0]["unidad"], "índice 2004=100")   # el yaml no se toca
        self.assertEqual(sin, [])

    def test_diaria_promedio_de_diciembre(self):
        h = _h("D", ["2023-11-30", "2023-12-01", "2023-12-29", "2024-01-02"], [1.0, 80.0, 120.0, 150.0])
        r, _, _ = base_indice.rebasar(h, [{"nombre": "D", "unidad": "índice"}])
        self.assertAlmostEqual(r["valor"].iloc[3], 150.0)

    def test_trimestral_4t_2023(self):
        h = _h("T", ["2023-07-01", "2023-10-01", "2024-01-01"], [10.0, 20.0, 30.0])
        r, _, _ = base_indice.rebasar(h, [{"nombre": "T", "unidad": "índice 2004=100"}])
        self.assertEqual([round(v, 6) for v in r["valor"]], [50.0, 100.0, 150.0])

    def test_sin_dato_en_dic_2023_queda_y_avisa(self):
        h = _h("N", ["2024-09-01", "2024-10-01"], [1.0, 2.0])
        r, cfg, sin = base_indice.rebasar(h, [{"nombre": "N", "unidad": "índice"}])
        self.assertEqual(sin, ["N"])
        self.assertEqual(r["valor"].tolist(), [1.0, 2.0])
        self.assertEqual(cfg[0]["unidad"], "índice")

    def test_base_propia_y_no_indices_no_se_tocan(self):
        h = pd.concat([_h("P", ["2023-12-01", "2024-01-01"], [50.0, 60.0]),
                       _h("M", ["2023-12-01", "2024-01-01"], [50.0, 60.0])])
        inds = [{"nombre": "P", "unidad": "índice", "base_propia": True}, {"nombre": "M", "unidad": "millones de $"}]
        r, cfg, _ = base_indice.rebasar(h, inds)
        self.assertEqual(r["valor"].tolist(), [50.0, 60.0, 50.0, 60.0])
        self.assertEqual([c["unidad"] for c in cfg], ["índice", "millones de $"])

    def test_vistas_toman_la_unidad_nueva(self):
        h = pd.concat([_h("A", ["2023-12-01", "2024-01-01"], [50.0, 60.0]),
                       _h("B", ["2023-12-01", "2024-01-01"], [5.0, 6.0])])
        inds = [{"nombre": "A", "unidad": "índice 2004=100"}, {"nombre": "B", "unidad": "% del PBI"},
                {"nombre": "O", "vista": "overlay", "series": ["A"], "unidad": "índice 2004=100"},
                {"nombre": "X", "vista": "overlay", "series": ["B", "A"], "unidad": "índice / % del PBI"},
                {"nombre": "C", "vista": "combo_2lineas", "linea_izq": "A", "linea_der": "B",
                 "unidad_izq": "índice dic-2016 = 100", "unidad_der": "% del PBI"},
                {"nombre": "R", "vista": "overlay", "series": ["B"], "rebase_vista": True, "unidad": "índice, ene-2026 = 100"}]
        _, cfg, _ = base_indice.rebasar(h, inds)
        u = {c["nombre"]: c for c in cfg}
        self.assertEqual(u["O"]["unidad"], "índice dic-2023 = 100")
        self.assertEqual(u["X"]["unidad"], "índice dic-2023 = 100 / % del PBI")
        self.assertEqual(u["C"]["unidad_izq"], "índice dic-2023 = 100")
        self.assertEqual(u["C"]["unidad_der"], "% del PBI")
        self.assertEqual(u["R"]["unidad"], "índice dic-2023 = 100")

    def test_unidades_nuevas_traducidas(self):
        import json
        es = json.loads((RAIZ / "i18n" / "es.json").read_text(encoding="utf-8"))
        textos = {v for sec in es.values() if isinstance(sec, dict) for v in sec.values()}
        self.assertIn(base_indice.UNIDAD, textos)
        self.assertIn(base_indice.UNIDAD + " / % del PBI", textos)

    def test_yaml_indices_que_no_llegan_a_dic_2023(self):
        # Toda serie en índice del yaml que se rebasa tiene que tener fecha de inicio <= dic-2023 en el histórico
        # (si no, queda con su base y run.py avisa); acá sólo se valida que las excepciones estén marcadas.
        cfg = yaml.safe_load((RAIZ / "indicadores.yaml").read_text(encoding="utf-8"))
        todos = cfg["indicadores"] + cfg["indicadores_financiera"]
        propias = {i["nombre"] for i in todos if i.get("base_propia")}
        for n in ("CER (Coeficiente de Estabilización de Referencia)", "Índice para Contratos de Locación (ICL)",
                  "ICC: nacional", "PTF (ARKLEMS)"):
            self.assertIn(n, propias)


class TestRangoInicial(unittest.TestCase):
    def _card(self, **kw):
        return dict(dict(i=0, nombre="X", valor="1", unidad="u", desde_txt="desde ene-24"), **kw)

    def test_maximo_activo_y_elegi_tu_rango(self):
        html = dashboard._card_cell(self._card())
        self.assertIn('class="filtro active" data-rango="todo"', html)
        self.assertIn("Elegí tu rango", html)
        self.assertNotIn("Rango…", html)
        self.assertIn('class="rango-desde"', html)
        self.assertIn("Desde", html)
        self.assertIn("Hasta", html)

    def test_sin_max_abre_en_5a(self):
        html = dashboard._card_cell(self._card(escala_larga="sin_max"))
        self.assertIn('class="filtro active" data-rango="5a"', html)
        self.assertNotIn('data-rango="todo"', html)


if __name__ == "__main__":
    unittest.main()
