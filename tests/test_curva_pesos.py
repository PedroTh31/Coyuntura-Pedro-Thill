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
            "BONOS DEL TESORO NACIONAL EN PESOS CON AJUSTE POR CER 2,25% VTO 2028": None,   # paga cupón: etapa 2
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
        self.assertEqual(sorted(t), ["D31M7", "S26F7", "TZX27"])             # TAMAR (etapa 2) y línea en USD afuera
        self.assertEqual([f["ticker"] for f in p["faltan"]], ["S29E7"])       # sin TEM verificada: afuera
        self.assertAlmostEqual(t["S26F7"]["pago_final"], CP.pago_tasa_fija(date(2026, 10, 30), date(2027, 2, 26), 2.10), places=3)
        ref = CP.valor_en(self.cer, CP.restar_habiles(date(2026, 12, 3), 10, set()))
        base = CP.valor_en(self.cer, CP.restar_habiles(date(2024, 2, 1), 10, set()))
        self.assertAlmostEqual(t["TZX27"]["capital_ajustado"], 100 * ref / base, places=3)
        self.assertEqual(t["D31M7"]["dias"], (date(2027, 3, 31) - date(2026, 12, 3)).days)

    def test_tem_transcripta(self):
        p = CP.armar(self.vivo, self.cache, date(2026, 12, 2), set(), self.cer, 1617.59,
                     {"S29E7": {"tem": 2.25, "fuente": "https://www.argentina.gob.ar/x"}})
        t = {f["ticker"]: f for f in p["filas"]}
        self.assertEqual(t["S29E7"]["fuente_tem"], "transcripta")
        self.assertEqual(p["faltan"], [])

    def test_html(self):
        p = CP.armar(self.vivo, self.cache, date(2026, 12, 2), set(), self.cer, 1617.59, {})
        p["tasas"] = []
        h = CP.html(p)
        self.assertIn('id="curva-pesos"', h)
        self.assertIn('data-cl="tasa_fija"', h)
        self.assertIn("S29E7", h)   # nombrado en la nota como afuera
        self.assertIn("no disponible", CP.html(None))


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
