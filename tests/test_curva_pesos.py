"""Bonos en pesos (curva_pesos.py, Bloque 2.3 de la ronda Twitter). Sin red."""
import sys
import unittest
from datetime import date
from pathlib import Path

import pandas as pd
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import curva_pesos as CP  # noqa: E402

RAIZ = Path(__file__).resolve().parent.parent


def _ficha(denominacion, emision, vencimiento, interes="", isin=None, moneda="Pesos"):
    return {"denominacion": denominacion, "fechaEmision": f"{emision} 00:00:00.0",
            "fechaVencimiento": f"{vencimiento} 00:00:00.0", "moneda": moneda, "interes": interes,
            "formaAmortizacion": "Íntegra al vencimiento", "codigoIsin": isin, "emisor": "Gobierno Nacional"}


class TestClase(unittest.TestCase):
    def test_denominaciones_oficiales(self):
        casos = {
            "LETRA DEL TESORO NACIONAL CAPITALIZABLE EN PESOS CON VENCIMIENTO 26 DE FEBRERO DE 2027": "tasa_fija",
            "BONO DEL TESORO NACIONAL CAPITALIZABLE EN PESOS CON VENCIMIENTO 30 DE JUNIO 2027": "tasa_fija",
            "BONO DEL TESORO NACIONAL EN PESOS CERO CUPÓN CON AJUSTE POR CER VENCIMIENTO 30 DE JUNIO DE 2027": "cer",
            "BONO DEL TESORO NACIONAL EN PESOS CERO CUPÓN AJUSTABLE POR CER VENCIMIENTO 31 DE MAYO DE 2027": "cer",
            "LETRA DEL TESORO NACIONAL EN PESOS AJUSTADA POR CER A DESCUENTO VENCIMIENTO 29 DE ENERO DE 2027": "cer",
            "LETRA DEL TESORO NACIONAL VINCULADA AL DÓLAR ESTADOUNIDENSE CERO CUPÓN CON VENCIMIENTO 31 DE MARZO DE 2027": "dl",
            "BONO DEL TESORO NACIONAL VINCULADO AL DÓLAR ESTADOUNIDENSE CERO CUPÓN CON VENCIMIENTO 30 DE JUNIO DE 2027": "dl",
            "BONO DEL TESORO NACIONAL EN PESOS A TASA TAMAR CON VENCIMIENTO 31 DE AGOSTO DE 2027": "tamar",
            "BONO DEL TESORO NACIONAL EN PESOS DUAL CER / TAMAR CON VENCIMIENTO 29 DE JUNIO DE 2029": "dual",
            "BONO DEL TESORO NACIONAL EN MONEDA DUAL TAMAR /DÓLAR LINKED CON VENCIMIENTO 31 DE ENERO DE 2028": "dual",
            "BONOS DEL TESORO NACIONAL EN PESOS CON AJUSTE POR CER 2,25% VTO 2028": "cer_cupon",
            "BONOS DEL TESORO NACIONAL EN PESOS AJUSTADO POR CER 2,50% VENCIMIENTO 30 DE NOVIEMBRE DE 2031": "cer_cupon",
            "BONO DEL TESORO NACIONAL EN PESOS A TASA FIJA CON VENCIMIENTO 30 DE MAYO DE 2030": None,   # TY30P: sin base
            "TITULOS CUASIPAR EN PESOS CON VENCIMIENTO EN DICIEMBRE DE 2045": None,
        }
        for d, esperado in casos.items():
            self.assertEqual(CP.clase(d), esperado, d)

    def test_tem_de_ficha(self):
        self.assertEqual(CP.tem_de_ficha("... capitalizable mensualmente. Tasa efectiva mensual: 2,10 %"), 2.10)
        self.assertEqual(CP.tem_de_ficha("2,58%"), 2.58)
        self.assertIsNone(CP.tem_de_ficha("Pagarán una tasa efectiva mensual capitalizable mensualmente"))


class TestFlujos(unittest.TestCase):
    def test_pago_t15e7(self):
        # TEM 2,05% (resultado de la licitación de emisión), 31/01/2025 -> 15/01/2027, base 30/360: 161,10
        self.assertAlmostEqual(CP.pago_tasa_fija(date(2025, 1, 31), date(2027, 1, 15), 2.05), 161.104, places=2)

    def test_metricas(self):
        m = CP.metricas(110.0, 100.0, date(2026, 1, 1), date(2026, 7, 1))
        self.assertEqual(m["dias"], 181)
        self.assertAlmostEqual(m["tir"], (1.1 ** (365 / 181) - 1) * 100)
        self.assertAlmostEqual(m["tem"], (1.1 ** (30 / 181) - 1) * 100)
        self.assertAlmostEqual(m["tna"], 0.1 * 365 / 181 * 100)
        self.assertIsNone(CP.metricas(110.0, 100.0, date(2026, 7, 1), date(2026, 7, 1)))

    def test_restar_habiles(self):
        nh = {date(2026, 12, 8)}
        self.assertEqual(CP.restar_habiles(date(2026, 12, 10), 2, nh), date(2026, 12, 7))


class TestArmar(unittest.TestCase):
    def setUp(self):
        self.cache = {
            "S26F7": _ficha("LETRA DEL TESORO NACIONAL CAPITALIZABLE EN PESOS CON VENCIMIENTO 26 DE FEBRERO DE 2027",
                            "2026-10-30", "2027-02-26", "Tasa efectiva mensual: 2,10 %", "AR1"),
            "S29E7": _ficha("LETRA DEL TESORO NACIONAL CAPITALIZABLE EN PESOS CON VENCIMIENTO 29 DE ENERO DE 2027",
                            "2026-08-31", "2027-01-29", "capitalizable mensualmente", "AR2"),
            "TZX27": _ficha("BONO DEL TESORO NACIONAL EN PESOS CERO CUPÓN CON AJUSTE POR CER VENCIMIENTO 30 DE JUNIO DE 2027",
                            "2024-02-01", "2027-06-30", "A descuento", "AR3"),
            "TZX7D": _ficha("BONO DEL TESORO NACIONAL EN PESOS CERO CUPÓN CON AJUSTE POR CER VENCIMIENTO 30 DE JUNIO DE 2027",
                            "2024-02-01", "2027-06-30", "A descuento", "AR3"),
            "D31M7": _ficha("LETRA DEL TESORO NACIONAL VINCULADA AL DÓLAR ESTADOUNIDENSE CERO CUPÓN CON VENCIMIENTO 31 DE MARZO DE 2027",
                            "2026-05-29", "2027-03-31", "Cero cupón", "AR4", "Dólares"),
            "TMG27": _ficha("BONO DEL TESORO NACIONAL EN PESOS A TASA TAMAR CON VENCIMIENTO 31 DE AGOSTO DE 2027",
                            "2026-03-31", "2027-08-31", "Margen: 6%", "AR5"),
        }
        self.vivo = {"S26F7": {"c": 102.1, "pct_change": 0.1}, "S29E7": {"c": 107.4}, "TZX27": {"c": 427.0},
                     "TZX7D": {"c": 0.258}, "D31M7": {"c": 160500.0}, "TMG27": {"c": 123.0}, "OTRO": {"c": 5}}
        fechas = pd.date_range("2024-01-01", "2026-12-31")
        self.cer = pd.Series([100.0 * 1.001 ** k for k in range(len(fechas))], index=fechas)

    def test_panel(self):
        p = CP.armar(self.vivo, self.cache, date(2026, 12, 2), set(), self.cer, 1617.59, {})
        t = {f["ticker"]: f for f in p["filas"]}
        self.assertEqual(p["liquidacion"], "2026-12-03")
        self.assertEqual(sorted(t), ["D31M7", "S26F7", "TZX27"])             # línea en USD afuera
        self.assertEqual([f["ticker"] for f in p["faltan"]], ["TMG27", "S29E7"])   # sin margen / sin TEM: afuera
        self.assertAlmostEqual(t["S26F7"]["pago_final"], CP.pago_tasa_fija(date(2026, 10, 30), date(2027, 2, 26), 2.10), places=3)
        ref = CP.valor_en(self.cer, CP.restar_habiles(date(2026, 12, 3), 10, set()))
        base = CP.valor_en(self.cer, CP.restar_habiles(date(2024, 2, 1), 10, set()))
        self.assertAlmostEqual(t["TZX27"]["capital_ajustado"], 100 * ref / base, places=3)
        self.assertEqual(t["D31M7"]["dias"], (date(2027, 3, 31) - date(2026, 12, 3)).days)

    def test_operaciones_y_poca_liquidez(self):
        vivo = dict(self.vivo, D31M7={"c": 160500.0, "q_op": 25.0}, S26F7={"c": 102.1, "q_op": 589.0})
        p = CP.armar(vivo, self.cache, date(2026, 12, 2), set(), self.cer, 1617.59, {})
        t = {f["ticker"]: f for f in p["filas"]}
        self.assertEqual((t["D31M7"]["ops"], t["S26F7"]["ops"], t["TZX27"]["ops"]), (25.0, 589.0, None))
        self.assertEqual(p["min_ops"], CP.MIN_OPERACIONES)
        p["tasas"] = []
        self.assertIn("menos de 50 operaciones", CP.html(p))

    def test_tem_transcripta(self):
        p = CP.armar(self.vivo, self.cache, date(2026, 12, 2), set(), self.cer, 1617.59,
                     {"S29E7": {"tem": 2.25, "fuente": "https://www.argentina.gob.ar/x"}})
        t = {f["ticker"]: f for f in p["filas"]}
        self.assertEqual(t["S29E7"]["fuente_tem"], "transcripta")
        self.assertEqual([f["ticker"] for f in p["faltan"]], ["TMG27"])

    def test_html(self):
        p = CP.armar(self.vivo, self.cache, date(2026, 12, 2), set(), self.cer, 1617.59, {})
        p["tasas"] = []
        h = CP.html(p)
        self.assertIn('id="curva-pesos"', h)
        self.assertIn('data-cl="tasa_fija"', h)
        self.assertIn("S29E7", h)   # nombrado en la nota como afuera
        self.assertIn("no disponible", CP.html(None))


class TestTamar(unittest.TestCase):
    def test_tamar_tem(self):
        # [(1 + (TAMAR + margen) / (365/32))^(365/32)]^(1/12) − 1, con TAMAR 24% y margen 6%
        k = 365 / 32
        self.assertAlmostEqual(CP.tamar_tem(24.0, 6.0), (((1 + 0.30 / k) ** k) ** (1 / 12) - 1) * 100)
        self.assertAlmostEqual(CP.tamar_tem(24.0, 0.0), CP.tamar_tem(20.0, 4.0))

    def test_promedio_con_tamar_constante(self):
        idx = pd.to_datetime(["2026-12-01", "2026-12-02", "2026-12-03"])   # martes a jueves
        s = pd.Series([20.0, 22.0, 24.0], index=idx)
        # ventana hasta el martes 08/12, feriado el lunes 07: proyecta viernes 04 y martes 08 con el último (24)
        tp = CP.tamar_promedio(s, date(2026, 12, 1), date(2026, 12, 8), {date(2026, 12, 7)})
        self.assertEqual((tp["publicados"], tp["proyectados"]), (3, 2))
        self.assertAlmostEqual(tp["promedio"], (20 + 22 + 24 + 24 + 24) / 5)
        self.assertAlmostEqual(CP.tamar_promedio(s, date(2026, 12, 1), date(2026, 12, 8), set(), 30.0)["promedio"],
                               (20 + 22 + 24 + 30 + 30 + 30) / 6)
        # ventana ya cerrada: sólo lo publicado
        self.assertEqual(CP.tamar_promedio(s, date(2026, 12, 1), date(2026, 12, 2), set())["promedio"], 21.0)

    def test_pago_tamar(self):
        self.assertAlmostEqual(CP.pago_tamar(date(2026, 4, 30), date(2028, 8, 31), 24.0, 6.9),
                               100 * (1 + CP.tamar_tem(24.0, 6.9) / 100) ** (CP.dias_30_360(date(2026, 4, 30), date(2028, 8, 31)) / 30))


class TestCerProyectado(unittest.TestCase):
    def test_metodologia_bcra(self):
        # del 15/11 al 15/12 el CER crece con el IPC de octubre, geométrico en los 30 días de noviembre
        s = pd.Series([100.0], index=pd.to_datetime(["2026-11-15"]))
        ipc = {pd.Period("2026-10", "M"): 2.2}
        self.assertAlmostEqual(CP.cer_proyectado(s, date(2026, 12, 15), ipc, {}), 102.2)
        self.assertAlmostEqual(CP.cer_proyectado(s, date(2026, 11, 30), ipc, {}), 100 * 1.022 ** 0.5)
        # después del 15/12 usa noviembre: sin IPC publicado, el esperado
        v = CP.cer_proyectado(s, date(2027, 1, 15), ipc, {pd.Period("2026-11", "M"): 1.5})
        self.assertAlmostEqual(v, 102.2 * 1.015)
        self.assertAlmostEqual(CP.cer_proyectado(s, date(2027, 1, 15), ipc, lambda m: 1.5), 102.2 * 1.015)

    def test_inflacion_rem(self):
        rem = pd.DataFrame({
            "variable": CP.VARIABLE_REM_IPC,
            "referencia": ["var. % mensual", "var. % mensual", "var. % i.a.; dic-26", "var. % i.a.; dic-27",
                           "var. % i.a.; ago-27"],
            "periodo": ["2027-01-01", "2027-02-01", "2026", "2027", "Próx. 12 meses"],
            "valor": [2.0, 1.5, 30.0, 20.0, 21.0]})
        e = CP.inflacion_rem(rem, {pd.Period(f"2026-{m:02d}", "M"): 2.0 for m in range(1, 13)})
        self.assertEqual(e[pd.Period("2027-01", "M")], 2.0)
        resto = [e[pd.Period(f"2027-{m:02d}", "M")] for m in range(3, 13)]
        self.assertTrue(all(abs(r - resto[0]) < 1e-12 for r in resto))
        f = 1.02 * 1.015
        for r in resto:
            f *= 1 + r / 100
        self.assertAlmostEqual(f, 1.20)                                    # cierra el 20% dic-27
        self.assertAlmostEqual(e["_resto"], (1.2 ** (1 / 12) - 1) * 100)  # años siguientes
        self.assertNotIn(pd.Period("2026-05", "M"), e)                     # 2026 completo con IPC publicado
        self.assertEqual(CP.inflacion_rem(None, {}), {})


class TestCupon(unittest.TestCase):
    COND = {"tasa": 2.25, "fechas_pago": ["05-09", "11-09"], "primer_interes": "2021-05-09",
            "amortizacion": {"cuotas": 10, "desde": "2024-05-09"}}

    def test_flujos_tx28(self):
        fl = CP.flujos_cupon(self.COND)
        self.assertEqual(fl[0]["fecha"], date(2021, 5, 9))
        self.assertEqual(fl[-1]["fecha"], date(2028, 11, 9))
        self.assertAlmostEqual(sum(x["amortizacion"] for x in fl), 100.0)
        self.assertAlmostEqual(fl[0]["interes"], 1.125)
        nov26 = next(x for x in fl if x["fecha"] == date(2026, 11, 9))
        self.assertAlmostEqual(nov26["interes"], 1.125 * 0.5)            # saldo 50% antes de la cuota de nov-26

    def test_tir_flujos(self):
        liq = date(2026, 1, 1)
        fl = [(date(2027, 1, 1), 110.0)]
        self.assertAlmostEqual(CP.tir_flujos(100.0, fl, liq), 10.0, places=6)
        self.assertIsNone(CP.tir_flujos(100.0, [(date(2025, 1, 1), 110.0)], liq))


class TestDuales(unittest.TestCase):
    def setUp(self):
        fechas = pd.date_range("2025-01-01", "2026-12-15")
        self.cer = pd.Series([100.0 * 1.0007 ** k for k in range(len(fechas))], index=fechas)
        self.tamar = pd.Series(24.0, index=pd.bdate_range("2025-01-01", "2026-12-03"))
        self.cache = {
            "TXMJ8": _ficha("BONO DEL TESORO NACIONAL EN PESOS DUAL CER / TAMAR CON VENCIMIENTO 30 DE JUNIO DE 2028",
                            "2026-05-15", "2028-06-30", "", "AR6"),
            "TXMJ8D": _ficha("BONO DEL TESORO NACIONAL EN PESOS DUAL CER / TAMAR CON VENCIMIENTO 30 DE JUNIO DE 2028",
                             "2026-05-15", "2028-06-30", "", "AR6"),
            "TMVE8": _ficha("BONO DEL TESORO NACIONAL EN MONEDA DUAL TAMAR / DÓLAR LINKED CON VENCIMIENTO 31 DE ENERO DE 2028",
                            "2026-07-31", "2028-01-31", "", "AR7", "Dólares"),
            "TTD26": _ficha("BONO DEL TESORO NACIONAL EN PESOS A TASA DUAL CON VENCIMIENTO 15 DE DICIEMBRE DE 2026",
                            "2025-01-29", "2026-12-15", "", "AR8"),
        }
        self.vivo = {"TXMJ8D": {"c": 104.0}, "TMVE8": {"c": 95.0}, "TTD26": {"c": 180.0}}

    def _armar(self, rem):
        cond = {"TXMJ8": {"margen": 3.0}, "TTD26": {"margen": 0.0, "tasa_fija": 2.14}}
        return CP.armar(self.vivo, self.cache, date(2026, 12, 3), set(), self.cer, None, {}, tamar=self.tamar,
                        ipc_real={}, rem=rem, cond_tamar=cond)

    def test_dual_cer_tamar(self):
        rem = pd.DataFrame({"encuesta": pd.Timestamp("2026-08-31"), "variable": CP.VARIABLE_REM_IPC,
                            "referencia": ["var. % i.a.; dic-27"], "periodo": ["2027"], "valor": [20.0]})
        p = self._armar(rem)
        t = {f["ticker"]: f for f in p["filas"]}
        self.assertIn("TXMJ8D", t)                                   # condición encontrada por ISIN
        d = t["TXMJ8D"]
        self.assertEqual(d["clase"], "dual")
        # en el breakeven las dos patas pagan lo mismo
        base = CP.valor_en(self.cer, CP.restar_habiles(date(2026, 5, 15), 10, set()))
        obj = CP.restar_habiles(date(2028, 6, 30), 10, set())
        be = d["breakeven_mensual"]
        self.assertAlmostEqual(100 * CP.cer_proyectado(self.cer, obj, {}, lambda m: be) / base, d["pago_tamar"], places=2)
        self.assertEqual(d["pago_final"], max(d["pago_tamar"], d["pago_cer_rem"]))
        self.assertEqual(d["pata"], "CER" if d["pago_cer_rem"] > d["pago_tamar"] else "TAMAR")
        self.assertEqual(p["rem_encuesta"], "2026-08-31")
        self.assertIn("TMVE8", [f["ticker"] for f in p["faltan"]])  # dual TAMAR / DL: NO VERIFICADO

    def test_sin_rem(self):
        d = {f["ticker"]: f for f in self._armar(None)["filas"]}["TXMJ8D"]
        self.assertIsNone(d["pata"])
        self.assertEqual(d["pago_final"], d["pago_tamar"])

    def test_dual_fija_tamar(self):
        t = {f["ticker"]: f for f in self._armar(None)["filas"]}["TTD26"]
        self.assertEqual((t["clase"], t["subclase"]), ("tamar", "fija_tamar"))
        self.assertEqual(t["pago_final"], max(t["pago_tamar"], t["pago_fija"]))


class TestRemLinks(unittest.TestCase):
    def test_links_de_la_pagina(self):
        import fetchers
        html = ('<a href="/archivos/Pdfs/PublicacionesEstadisticas/informes/relevamiento-expectativas-mercado-2026-10.pdf">'
                '<a href="/archivos/Pdfs/PublicacionesEstadisticas/informes/relevamiento-expectativas-mercado-historico.xlsx">'
                '<a href="/archivos/Pdfs/PublicacionesEstadisticas/informes/relevamiento-expectativas-mercado-ranking.xlsx">'
                '<a href="/archivos/Pdfs/PublicacionesEstadisticas/informes/relevamiento-expectativas-mercado-tablas-2026-09.xlsx">'
                '<a href="/archivos/Pdfs/PublicacionesEstadisticas/informes/relevamiento-expectativas-mercado-tablas-2026-10.xlsx">')
        l = fetchers.parsear_rem_links(html)
        self.assertEqual(l["historico"], "https://www.bcra.gob.ar/archivos/Pdfs/PublicacionesEstadisticas/informes/"
                                         "relevamiento-expectativas-mercado-historico.xlsx")
        self.assertEqual(l["mes_tablas"], "2026-10")
        self.assertTrue(l["tablas"].endswith("tablas-2026-10.xlsx"))
        self.assertEqual(fetchers.parsear_rem_links("<p>sin links</p>"), {"historico": None, "tablas": None, "mes_tablas": None})


class TestCondiciones(unittest.TestCase):
    def test_yaml_con_fuente(self):
        for ruta in (CP.TAMAR_COND, CP.CUPONES_COND):
            tit = CP.cargar_condiciones(ruta)
            self.assertTrue(tit)
            for k, v in tit.items():
                self.assertTrue(str(v.get("fuente", "")).startswith("https://"), k)


class TestTasas(unittest.TestCase):
    def test_tem(self):
        h = pd.DataFrame({"fecha": pd.to_datetime(["2026-12-01", "2026-12-02"]), "indicador": "Caución en pesos (1 día)",
                          "valor": [23.0, 24.0]})
        t = CP.tasas_referencia(h, [{"serie": "Caución en pesos (1 día)", "etiqueta": "Caución en pesos a 1 día", "plazo": 1},
                                    {"serie": "No existe", "etiqueta": "x", "plazo": 30}])
        self.assertEqual(len(t), 1)
        self.assertAlmostEqual(t[0]["tem"], round(((1 + 0.24 / 365) ** 30 - 1) * 100, 2))
        self.assertEqual(t[0]["etiqueta_en"], "1-day peso repo")

    def test_yaml(self):
        cfg = yaml.safe_load((RAIZ / "indicadores.yaml").read_text(encoding="utf-8"))
        import i18n
        for s in cfg["bonos_pesos"]["tasas"]:
            self.assertIsNotNone(i18n.traducir(s["etiqueta"]), s["etiqueta"])
            self.assertTrue(any(i["nombre"] == s["serie"] for i in cfg["indicadores"] + cfg["indicadores_financiera"]), s["serie"])


if __name__ == "__main__":
    unittest.main()
