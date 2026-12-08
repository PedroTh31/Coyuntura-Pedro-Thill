"""Bloque 8 post-Twitter: series nuevas de Dinero, Tasas, Pobreza, Empleo, Fiscal y Estructural. Sin red."""
import os
import sys
import unittest
from unittest import mock

import pandas as pd
import yaml

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import dashboard  # noqa: E402
import fetchers  # noqa: E402
import run  # noqa: E402

CFG = yaml.safe_load(open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "indicadores.yaml"),
                          encoding="utf-8"))


def _df(fechas, valores):
    return pd.DataFrame({"fecha": pd.to_datetime(fechas), "valor": valores})


class TestAgregacionSuma(unittest.TestCase):
    def test_suma_del_mes_sin_el_mes_en_curso(self):
        d = _df(["2026-09-01", "2026-09-15", "2026-10-02", "2026-10-30", "2026-12-01"], [1, 2, 10, -4, 99])
        with mock.patch.object(fetchers, "hoy_ar", return_value=pd.Timestamp("2026-12-08")):
            m = fetchers.agregar_mensual(d, "suma")
        self.assertEqual(m["valor"].tolist(), [3, 6])   # nov sin datos no aparece; dic (en curso) tampoco
        self.assertEqual(m["fecha"].dt.strftime("%Y-%m").tolist(), ["2026-09", "2026-10"])


class TestVariasVariablesBcra(unittest.TestCase):
    def test_suma_por_fecha_y_mensualiza(self):
        datos = {48: _df(["2026-10-01", "2026-10-02"], [1.0, 2.0]), 49: _df(["2026-10-02"], [5.0])}
        with mock.patch.object(fetchers, "fetch_bcra_historia", side_effect=lambda v, s=None: datos[v]), \
                mock.patch.object(fetchers, "hoy_ar", return_value=pd.Timestamp("2026-12-08")):
            m = fetchers.traer({"fuente": "bcra", "id_variables": [48, 49], "agregacion_mensual": "suma"}, "2026-01-01")
        self.assertEqual(m["valor"].tolist(), [8.0])


class TestPctPbi(unittest.TestCase):
    """El PIB trimestral a precios corrientes del INDEC viene anualizado: PBI anual = promedio de 4 trimestres."""
    PBI = _df(["2025-01-01", "2025-04-01", "2025-07-01", "2025-10-01"], [400.0, 400.0, 400.0, 400.0])

    def test_stock_mensual_promedio_del_trimestre(self):
        meses = pd.date_range("2025-10-01", "2025-12-01", freq="MS")
        r = run._pct_pbi(_df(meses, [10.0, 20.0, 30.0]), self.PBI, flujo=False)
        self.assertEqual(r["valor"].tolist(), [5.0])   # 20 / 400

    def test_flujo_mensual_suma_de_12_meses(self):
        meses = pd.date_range("2025-01-01", "2025-12-01", freq="MS")
        r = run._pct_pbi(_df(meses, [10.0] * 12), self.PBI, flujo=True)
        self.assertEqual(r["valor"].tolist(), [30.0])   # 120 / 400

    def test_trimestre_incompleto_no_entra(self):
        r = run._pct_pbi(_df(["2025-10-01", "2025-11-01"], [10.0, 20.0]), self.PBI, flujo=False)
        self.assertTrue(r.empty)

    def test_trimestral_anualizada_promedio_de_4(self):
        r = run._pct_pbi(_df(self.PBI["fecha"], [40.0, 80.0, 40.0, 80.0]), self.PBI, flujo=True)
        self.assertEqual(r["valor"].tolist(), [15.0])   # promedio 60 / 400


class TestLado(unittest.TestCase):
    def test_varios_ids_se_suman_por_fecha(self):
        series = {"a": _df(["2026-01-01", "2026-02-01"], [1.0, 2.0]), "b": _df(["2026-01-01", "2026-02-01"], [10.0, 20.0])}
        with mock.patch.object(run, "_dg", side_effect=lambda i, s: series[i]):
            r = run._lado({"nombre": "x", "nominal_ids": ["a", "b"]}, "nominal", None)
        self.assertEqual(r["valor"].tolist(), [11.0, 22.0])

    def test_real_acumulado_12_meses(self):
        meses = pd.date_range("2025-01-01", "2025-12-01", freq="MS")
        with mock.patch.object(run, "_dg", side_effect=lambda i, s: _df(meses, [1.0] * 12) if i == "n" else _df(meses, [100.0] * 12)):
            r = run._calcular({"nombre": "x", "calculo": "real", "nominal_id": "n", "deflactor_id": "ipc",
                               "base_fecha": "2025-12-01", "acumular_12m": True}, None)
        self.assertEqual(r["valor"].tolist(), [12.0])


class TestApilarValores(unittest.TestCase):
    def test_apila_los_valores_tal_cual(self):
        h = pd.concat([pd.DataFrame({"fecha": pd.to_datetime(["2026-09-01", "2026-10-01"]), "indicador": n, "valor": v})
                       for n, v in (("A", [1.0, 2.0]), ("B", [-3.0, 4.0]))])
        ind = {"nombre": "Pila", "bloque": "monetario_financiero", "vista": "incidencia_stack", "apilar_valores": True,
               "series": ["A", "B"], "desde": "2026-01-01"}
        r = dashboard._serie_incidencia(0, ind, h, {})
        card = r[0] if isinstance(r, tuple) else r
        sj = r[1] if isinstance(r, tuple) else None
        self.assertEqual(card["valor"], dashboard._fmt_num(6.0))   # 2 + 4: la suma del último mes
        if sj:
            self.assertEqual([d["full_y"] for d in sj["datasets"]], [[1.0, 2.0], [-3.0, 4.0]])


class TestYaml(unittest.TestCase):
    def test_cards_nuevas_en_su_tema(self):
        import temas
        de = temas.tema_de_item(CFG["temas"])
        for n, t in (("Factores de explicación de la base monetaria", "dinero"), ("Tasas del mercado de dinero", "tasas"),
                     ("Canasta de crianza por edad", "pobreza"), ("Presión tributaria nacional (% del PBI)", "fiscal-y-deuda"),
                     ("Gasto primario por partida (pesos constantes, 12 meses)", "fiscal-y-deuda"),
                     ("Salario mínimo y jubilación mínima en pesos constantes", "empleo-y-salarios"),
                     ("Inversión (% del PBI): total, construcción y equipo", "estructural"),
                     ("Depósitos: sector privado en pesos", "dinero")):
            self.assertEqual(de[n], t, n)

    def test_salario_minimo_sin_meses_futuros(self):
        smvm = next(i for i in CFG["indicadores"] if i["nombre"] == "Salario mínimo, vital y móvil")
        self.assertTrue(smvm.get("hasta_hoy"))


if __name__ == "__main__":
    unittest.main()
