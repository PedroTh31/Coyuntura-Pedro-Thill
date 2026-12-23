"""Ronda dic-26, Bloque 4, tanda 4: balance cambiario del BCRA (fuentes_cambiario.py). Sin red."""
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import pandas as pd
import yaml

import dashboard
import fuentes_cambiario as F
import temas

RAIZ = Path(__file__).resolve().parent.parent
CFG = yaml.safe_load((RAIZ / "indicadores.yaml").read_text(encoding="utf-8"))
IND = {i["nombre"]: i for i in CFG["indicadores"]}


def respuesta(cuadro, periodo, **montos):
    """Un mes con todos los códigos verificados; `montos` como c1013=5.0."""
    m = {int(k[1:]): v for k, v in montos.items()}
    return {"periodo": periodo, "rubros": [{"codigo": 1, "descripción": "raíz", "monto": 0.0, "hijos": [
        {"codigo": c, "descripción": n, "monto": m.get(c, 0.0), "hijos": []} for c, n in F.NOMBRES[cuadro].items()]}]}


SEP = dict(c1013=1520.9, c2003=22.6, c3014=-3185.0, c4002=-1641.5)


class TestLeer(unittest.TestCase):
    def test_mes_publicado(self):
        m = F.leer("balance", "202609", respuesta("balance", "202609", **SEP))
        self.assertEqual((m[1013], m[3014]), (1520.9, -3185.0))

    def test_mes_en_cero_no_es_un_dato(self):
        self.assertIsNone(F.leer("balance", "202610", respuesta("balance", "202610")))

    def test_cuentas_que_no_suman_fallan(self):
        with self.assertRaises(F.CambiarioFormatoError):
            F.leer("balance", "202609", respuesta("balance", "202609", **dict(SEP, c4002=-1000.0)))

    def test_codigo_renumerado_falla(self):
        r = respuesta("balance", "202609", **SEP)
        r["rubros"][0]["hijos"][0]["descripción"] = "Otra cosa"
        with self.assertRaises(F.CambiarioFormatoError):
            F.leer("balance", "202609", r)

    def test_otro_periodo_falla(self):
        with self.assertRaises(F.CambiarioFormatoError):
            F.leer("balance", "202608", respuesta("balance", "202609", **SEP))


class TestArmar(unittest.TestCase):
    def test_ceros_solo_al_final(self):
        con, sin = respuesta("balance", "202608", **SEP), respuesta("balance", "202609")
        t = F.armar({("balance", "202608"): con, ("balance", "202609"): sin})
        self.assertEqual(set(t["periodo"]), {"202608"})
        with self.assertRaises(F.CambiarioFormatoError):
            F.armar({("balance", "202608"): respuesta("balance", "202608"),
                     ("balance", "202609"): respuesta("balance", "202609", **SEP)})


class TestCache(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        self.cache = Path(self.dir.name) / "c.csv"
        for p in (mock.patch.object(F, "CACHE", self.cache), mock.patch.object(F, "_memo", None),
                  mock.patch("fetchers.hoy_ar", return_value=pd.Timestamp("2026-12-23"))):
            p.start()
            self.addCleanup(p.stop)

    def _guardar(self, bajada):
        pd.DataFrame({"cuadro": "balance", "periodo": ["202608", "202609"], "codigo": 1013, "monto": [1.0, 2.0],
                      "bajada": bajada}).to_csv(self.cache, index=False)

    def test_api_caida_usa_la_cache_y_no_la_pisa(self):
        self._guardar("2026-12-22")
        antes = self.cache.read_text()
        with mock.patch.object(F, "_bajar", side_effect=RuntimeError("caída")), mock.patch("builtins.print"):
            self.assertEqual(F.serie("balance", [1013])["valor"].tolist(), [1.0, 2.0])
        self.assertEqual(self.cache.read_text(), antes)

    def test_entre_semana_baja_solo_lo_reciente(self):
        self._guardar("2026-12-22")
        nuevo = pd.DataFrame({"cuadro": "balance", "periodo": ["202609"], "codigo": 1013, "monto": [3.0]})
        with mock.patch.object(F, "_bajar", return_value=nuevo) as b:
            s = F.serie("balance", [1013])
        self.assertEqual(b.call_args[0][0], ["202606", "202607", "202608", "202609", "202610", "202611"])
        self.assertEqual(s["valor"].tolist(), [1.0, 3.0])   # revisa septiembre, conserva agosto

    def test_a_la_semana_baja_todo(self):
        self._guardar("2026-12-10")
        nuevo = pd.DataFrame({"cuadro": "balance", "periodo": ["202608", "202609"], "codigo": 1013, "monto": [4.0, 5.0]})
        with mock.patch.object(F, "_bajar", return_value=nuevo) as b:
            F.serie("balance", [1013])
        self.assertEqual((b.call_args[0][0][0], len(b.call_args[0][0])), ("200301", 287))

    def test_codigo_sin_verificar(self):
        with self.assertRaises(ValueError):
            F.serie("balance", [9999])


class TestYaml(unittest.TestCase):
    def test_codigos_del_yaml_verificados_y_cards_en_dolar_y_reservas(self):
        n = 0
        for i in CFG["indicadores"]:
            if i.get("fuente") == "bcra_cambiario":
                n += 1
                self.assertFalse(set(i["codigos"]) - set(F.NOMBRES[i["cuadro"]]), i["nombre"])
        self.assertEqual(n, 17)
        de = temas.tema_de_item(CFG["temas"])
        self.assertEqual(de["Balance cambiario: cuentas y reservas"], "dolar-y-reservas")

    def test_la_cuenta_financiera_se_apila_entera(self):
        # Cada código de la cuenta financiera entra en una sola barra.
        cods = [c for s in IND["Cuenta financiera cambiaria por componente"]["series"] for c in IND[s]["codigos"]]
        self.assertEqual(sorted(cods), [3015, 3018, 3021, 3024, 3027, 3030, *range(3033, 3039)])

    def test_mismo_eje_en_el_grafico(self):
        h = pd.concat([pd.DataFrame({"fecha": pd.to_datetime(["2026-08-01", "2026-09-01"]), "indicador": n, "valor": [1.0, -2.0]})
                       for n in ("A", "B")])
        ind = {"nombre": "X", "bloque": "externo", "barras": [{"serie": "A"}], "linea": "B", "unidad": "millones de USD"}
        self.assertNotIn("mismo_eje", dashboard._serie_combo_barras_linea(0, ind, h)[1])
        self.assertTrue(dashboard._serie_combo_barras_linea(0, dict(ind, mismo_eje=True), h)[1]["mismo_eje"])


if __name__ == "__main__":
    unittest.main()
