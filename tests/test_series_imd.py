"""Ronda dic-26, Bloque 4, tanda 3: series del Informe Monetario Diario del BCRA. Sin red."""
import unittest
from pathlib import Path
from unittest import mock

import pandas as pd
import yaml

import fetchers
import run
import temas

RAIZ = Path(__file__).resolve().parent.parent
CFG = yaml.safe_load((RAIZ / "indicadores.yaml").read_text(encoding="utf-8"))
IND = {i["nombre"]: i for i in CFG["indicadores"]}


class TestSeriesImd(unittest.TestCase):
    def test_ids_verificados_en_el_catalogo_del_bcra(self):
        # Verificados contra /estadisticas/v4.0/Monetarias el 23/12/2026.
        for nombre, idv in (("M1 (circulante + cta. cte.)", 1232), ("M2 privado", 1239), ("M3 (agregado amplio)", 1234),
                            ("Liquidez de los bancos: en pesos", 1221), ("Liquidez de los bancos: total", 1228),
                            ("Depósitos del Gobierno en el BCRA en pesos", 1265), ("Líneas del exterior: comerciales", 1201),
                            ("Líneas del exterior: financieras", 1202), ("Tasa de plazo fijo UVA", 1227),
                            ("Tasa de hipotecarios UVA", 1240), ("Reservas internacionales desde 1940", 1605)):
            self.assertEqual((IND[nombre]["fuente"], IND[nombre]["id_variable"]), ("bcra", idv), nombre)

    def test_depositos_en_moneda_extranjera_se_pasan_a_dolares(self):
        # La variable 1266 viene en millones de PESOS: sin dividir por el A3500 la card diría USD millones por pesos.
        ind = IND["Depósitos del Gobierno en el BCRA en dólares"]
        self.assertEqual((ind["numerador"]["id_variable"], ind["denominador"]["id_variable"]), (1266, 5))
        datos = {1266: [1_500_000.0, 3_000_000.0], 5: [1500.0, 1500.0]}
        f = pd.to_datetime(["2026-12-17", "2026-12-18"])
        with mock.patch.object(fetchers, "fetch_bcra_historia",
                               side_effect=lambda i, *a, **k: pd.DataFrame({"fecha": f, "valor": datos[i]})):
            self.assertEqual(run._calcular(ind, "2004-01-01")["valor"].tolist(), [1000.0, 2000.0])

    def test_las_dos_tasas_uva_caen_en_la_misma_fecha(self):
        # Una llega fechada a fin de mes y la otra es diaria: el overlay las necesita en el mismo día del mes.
        mensual = pd.DataFrame({"fecha": pd.to_datetime(["2026-09-30", "2026-10-31"]), "valor": [6.81, 6.65]})
        diaria = pd.DataFrame({"fecha": pd.date_range("2026-09-01", "2026-10-31"), "valor": 1.0})
        a = fetchers.agregar_mensual(mensual, IND["Tasa de hipotecarios UVA"]["agregacion_mensual"])
        b = fetchers.agregar_mensual(diaria, IND["Tasa de plazo fijo UVA"]["agregacion_mensual"])
        self.assertEqual(list(a["fecha"]), list(b["fecha"]))
        self.assertEqual(a["valor"].tolist(), [6.81, 6.65])

    def test_cards_en_su_tema(self):
        de = temas.tema_de_item(CFG["temas"])
        for n, t in (("Agregados monetarios (M1, M2, M3)", "dinero"), ("Liquidez de los bancos (% de los depósitos)", "dinero"),
                     ("Líneas de crédito del exterior a los bancos", "credito"), ("Tasas UVA: hipotecarios y plazo fijo", "tasas"),
                     ("Depósitos del Gobierno en el BCRA en pesos", "fiscal-y-deuda"),
                     ("Depósitos del Gobierno en el BCRA en dólares", "fiscal-y-deuda"),
                     ("Reservas internacionales desde 1940", "estructural")):
            self.assertEqual(de[n], t, n)


if __name__ == "__main__":
    unittest.main()
