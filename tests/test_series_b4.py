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

    def test_fuente_en_el_encabezado(self):
        ind = {"nombre": "x", "calculo": "real", "nominal": {"fuente": "bcra", "id_variable": 114},
               "deflactor_id": "148.3_INIVELNAL_DICI_M_26"}
        self.assertIn("BCRA", dashboard._fuentes_de_indicador(ind, {}))


if __name__ == "__main__":
    unittest.main()
