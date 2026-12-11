"""Bloque 4 de la ronda Twitter: comercio por país (API del INDEC) y `calculo: real` con fuente propia. Sin red."""
import sys
import unittest
from pathlib import Path
from unittest import mock

import pandas as pd

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ))

import dashboard  # noqa: E402
import fetchers  # noqa: E402
import run  # noqa: E402


class ComexPorPais(unittest.TestCase):
    def test_suma_las_filas_de_cada_mes_en_millones(self):
        filas = [{"Periodo": "202609", "valor_FOB": 600_000_000}, {"Periodo": "202609", "valor_FOB": 320_400_000},
                 {"Periodo": "202609", "valor_FOB": None},   # subrubro confidencial: no suma
                 {"Periodo": "202610", "valor_FOB": "1287200000"}]
        s = fetchers.comex_por_periodo(filas, "valor_FOB")
        self.assertEqual(list(s["fecha"]), [pd.Timestamp("2026-09-01"), pd.Timestamp("2026-10-01")])
        self.assertAlmostEqual(s["valor"].iloc[0], 920.4)
        self.assertAlmostEqual(s["valor"].iloc[1], 1287.2)

    def test_mes_sin_ningun_valor_no_queda_en_cero(self):
        s = fetchers.comex_por_periodo([{"Periodo": "202609", "valor_CIF": None}], "valor_CIF")
        self.assertTrue(s.empty)

    def test_vacio(self):
        self.assertTrue(fetchers.comex_por_periodo([], "valor_FOB").empty)

    def test_filtra_pais_y_desde_y_pide_solo_dos_columnas(self):
        with mock.patch.object(fetchers, "fetch_indec_tabla", return_value=[]) as f:
            fetchers.traer({"fuente": "indec_comex", "flujo": "impo", "pais": "CN"})
        f.assert_called_once_with("comercio_exterior_importacion_bienes", {"pais_cod": "CN", "Anio": "gte.2004"},
                                  select=["Periodo", "valor_CIF"])

    def test_fuente_en_el_encabezado(self):
        self.assertIn("API del INDEC", dashboard._fuentes_de_indicador(
            {"nombre": "x", "fuente": "indec_comex", "flujo": "expo", "pais": "BR"}, {}))


class RealConFuentePropia(unittest.TestCase):
    def test_nominal_del_bcra_en_pesos_del_mes_base(self):
        nom = pd.DataFrame({"fecha": pd.to_datetime(["2026-09-01", "2026-10-01"]), "valor": [100.0, 110.0]})
        ipc = pd.DataFrame({"fecha": pd.to_datetime(["2026-09-01", "2026-10-01"]), "valor": [200.0, 220.0]})
        sub = {"fuente": "bcra", "id_variable": 114, "agregacion_mensual": "promedio_corridos"}
        ind = {"nombre": "x", "calculo": "real", "nominal": sub, "deflactor_id": "ipc", "base_fecha": "2026-10-01"}
        with mock.patch.object(run, "traer", return_value=nom) as tr, mock.patch.object(run, "_dg", return_value=ipc):
            s = run._calcular(ind, None)
        tr.assert_called_once_with(sub, None)
        self.assertEqual(list(s["valor"]), [110.0, 110.0])

    def test_indice_con_base_fija(self):
        # Pre-lanzamiento (11/12/2026): el salario real va con base nombrada (dic-2016 = 100), no "100 al inicio".
        nom = pd.DataFrame({"fecha": pd.to_datetime(["2016-11-01", "2016-12-01", "2017-01-01"]), "valor": [90.0, 100.0, 120.0]})
        ipc = pd.DataFrame({"fecha": nom["fecha"], "valor": [100.0, 100.0, 100.0]})
        ind = {"nombre": "x", "calculo": "real", "nominal_id": "n", "deflactor_id": "ipc", "base_indice": "2016-12-01"}
        with mock.patch.object(run, "_dg", side_effect=[nom, ipc]):
            s = run._calcular(ind, None)
        self.assertEqual([round(v, 6) for v in s["valor"]], [90.0, 100.0, 120.0])

    def test_fuente_en_el_encabezado(self):
        ind = {"nombre": "x", "calculo": "real", "nominal": {"fuente": "bcra", "id_variable": 114},
               "deflactor_id": "148.3_INIVELNAL_DICI_M_26"}
        self.assertIn("BCRA", dashboard._fuentes_de_indicador(ind, {}))


class PrestamosLineas(unittest.TestCase):
    """PENDIENTES #39: préstamos en pesos + dólares del BCRA, como los publicaba datos.gob.ar."""
    def test_dolares_al_a3500_del_dia_y_ultimo_publicado_si_falta(self):
        f = pd.to_datetime(["2026-09-04", "2026-09-05", "2026-09-07"])   # sábado 05/09 sin A3500
        pesos = pd.DataFrame({"fecha": f, "valor": [100.0, 100.0, 110.0]})
        usd = pd.DataFrame({"fecha": f, "valor": [2.0, 2.0, 3.0]})
        tc = pd.DataFrame({"fecha": pd.to_datetime(["2026-09-04", "2026-09-07"]), "valor": [1500.0, 1510.0]})
        s = fetchers.prestamos_en_pesos([pesos], [usd], tc)
        self.assertEqual(list(s["valor"]), [3100.0, 3100.0, 110.0 + 3 * 1510.0])

    def test_solo_dias_con_todas_las_lineas(self):
        a = pd.DataFrame({"fecha": pd.to_datetime(["2026-09-01", "2026-09-02"]), "valor": [1.0, 2.0]})
        b = pd.DataFrame({"fecha": pd.to_datetime(["2026-09-02"]), "valor": [5.0]})
        s = fetchers.prestamos_en_pesos([a, b], [], pd.DataFrame(columns=["fecha", "valor"]))
        self.assertEqual(list(s["fecha"]), [pd.Timestamp("2026-09-02")])
        self.assertEqual(list(s["valor"]), [7.0])

    def test_variacion_real_con_nominal_del_bcra(self):
        nom = pd.DataFrame({"fecha": pd.date_range("2026-07-01", periods=3, freq="MS"), "valor": [100.0, 110.0, 121.0]})
        ipc = nom.assign(valor=[100.0, 100.0, 110.0])
        sub = {"fuente": "bcra", "id_variable": 127, "agregacion_mensual": "promedio_corridos"}
        ind = {"nombre": "x", "calculo": "variacion_real_mensual", "nominal": sub, "deflactor_id": "ipc"}
        with mock.patch.object(run, "traer", return_value=nom) as tr, mock.patch.object(run, "_dg", return_value=ipc):
            s = run._calcular(ind, None)
        tr.assert_called_once_with(sub, None)
        self.assertEqual([round(v, 6) for v in s["valor"]], [10.0, 0.0])

    def test_yaml_sin_dataset_91(self):
        import yaml
        txt = (RAIZ / "indicadores.yaml").read_text(encoding="utf-8")
        cfg = yaml.safe_load(txt)
        for ind in cfg["indicadores"] + cfg["indicadores_financiera"]:
            datos = {k: v for k, v in ind.items() if k != "nota"}   # la nota cuenta de dónde salía
            self.assertNotIn("91.1_", str(datos), ind["nombre"])



class Semestral(unittest.TestCase):
    """Tanda 3: la pobreza de la EPH es semestral (frescura, titulares, agenda y descargas)."""
    def test_periodo_texto_y_calendario(self):
        import frescura as F
        p = F.periodo_de(pd.Timestamp("2026-01-01"), "semestral")
        self.assertEqual(p, F.semestre(2026, 1))
        self.assertEqual(F.texto_periodo(p), "1S-26")
        self.assertEqual(p.end_time.date().isoformat(), "2026-06-30")
        self.assertEqual(F.parsear_periodo_indec("Segundo semestre de 2026"), F.semestre(2026, 2))
        self.assertEqual(F._misma_frecuencia(F.semestre(2026, 2), "semestral"), F.semestre(2026, 2))
        self.assertEqual(F.frecuencia(pd.Series(pd.to_datetime(["2025-01-01", "2025-07-01", "2026-01-01"]))), "semestral")

    def test_periodo_str_ida_y_vuelta(self):
        import frescura as F
        for p in (F.semestre(2026, 1), F.semestre(2025, 2), pd.Period("2026-10", "M"), pd.Period("2026Q3", "Q")):
            self.assertEqual(F.periodo_desde_str(F.periodo_str(p)), p)
        self.assertEqual(F.periodo_str(F.semestre(2026, 2)), "2026-S2")

    def test_titular_contra_el_mismo_semestre_del_anio_anterior(self):
        import titulares as T
        s = pd.Series([31.6, 28.2, 32.3], index=pd.to_datetime(["2025-01-01", "2025-07-01", "2026-01-01"]))
        self.assertEqual(T.frecuencia(s.index), "semestral")
        self.assertEqual(T.periodo(s.index[-1], "semestral", 2026), "el 1.er semestre de 2026")
        self.assertEqual(T.ref_corta(s.index[0], "semestral"), "1S-25")
        c = T.cambio(s, "%", "interanual", "semestral")
        self.assertEqual(c["signo"], 1)
        self.assertIn("0,7 pp", c["texto"])

    def test_agenda_y_descargas(self):
        import agenda as A
        import descargas as D
        import frescura as F
        self.assertEqual(A.nombre_periodo(F.semestre(2026, 1), 2026), "primer semestre")
        self.assertEqual(A.nombre_periodo_en(F.semestre(2025, 2), 2026), "second half of 2025")
        self.assertEqual(A._ref(F.semestre(2026, 1), "interanual"), F.semestre(2025, 1))
        df = pd.DataFrame({"fecha": pd.to_datetime(["2025-07-01", "2026-01-01"]), "valor": [28.2, 32.3]})
        self.assertEqual(D.csv_serie(df, "semestral"), "fecha,valor\n2025-07-01,28.2\n2026-01-01,32.3\n")


if __name__ == "__main__":
    unittest.main()
