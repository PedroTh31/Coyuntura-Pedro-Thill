"""Calendario de pagos de los títulos públicos (pagos.py, Bloque 2.6 de la ronda Twitter). Sin red."""
import json
import sys
import unittest
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import pagos as P  # noqa: E402

FIX = json.loads((Path(__file__).resolve().parent / "fixtures" / "mae_flujos_soberanos.json").read_text(encoding="utf-8"))
OFI = {"AOXX": {"emision": "2026-10-30", "vencimiento": "2027-01-29", "tna": 6.0, "base": "30/360",
                "amortizacion": "integra_al_vencimiento", "fechas_interes": ["2026-11-30", "2026-12-30", "2027-01-29"]}}


class TestUsd(unittest.TestCase):
    def test_mae_y_oficiales(self):
        uni = [{"ticker": "AL30", "familia": "Bonares"}, {"ticker": "AOXX", "familia": "Bonares"},
               {"ticker": "NADA", "familia": "Globales"}]
        ev, faltan = P.eventos_usd(uni, lambda t: FIX.get(t), OFI, date(2026, 12, 4), date(2027, 12, 4))
        al = [e for e in ev if e["ticker"] == "AL30"]
        self.assertEqual(al[0]["fecha"], "2027-01-09")
        self.assertEqual((al[0]["concepto"], al[0]["renta"] + al[0]["amortizacion"]), ("renta_amortizacion", al[0]["monto"]))
        ao = {e["fecha"]: e for e in ev if e["ticker"] == "AOXX"}
        self.assertNotIn("2026-11-30", ao)                       # antes de la ventana
        self.assertAlmostEqual(ao["2026-12-30"]["renta"], 0.5)   # 6% × 30/360
        self.assertEqual(ao["2027-01-29"]["concepto"], "vencimiento")
        self.assertEqual(ao["2027-01-29"]["amortizacion"], 100.0)
        self.assertEqual(faltan, [{"ticker": "NADA", "motivo": "sin flujo de fondos"}])


class TestPesos(unittest.TestCase):
    def test_tasa_fija_indexados_y_cupon(self):
        filas = [{"ticker": "S29E7", "clase": "tasa_fija", "vencimiento": "2027-01-29", "pago_final": 121.5},
                 {"ticker": "TZX27", "clase": "cer", "vencimiento": "2027-06-30"},
                 {"ticker": "TZX30", "clase": "cer", "vencimiento": "2030-06-28"},
                 {"ticker": "TX28", "clase": "cer_cupon", "vencimiento": "2028-11-09"}]
        cond = {"TX28": {"tasa": 2.25, "primer_interes": "2021-05-09",
                         "amortizacion": {"cuotas": 10, "desde": "2024-05-09"}}}
        ev = P.eventos_pesos(filas, cond, date(2026, 12, 4), date(2027, 12, 4))
        por = {(e["ticker"], e["fecha"]): e for e in ev}
        self.assertEqual(por[("S29E7", "2027-01-29")]["monto"], 121.5)
        self.assertEqual(por[("TZX27", "2027-06-30")]["ajuste"], "cer")
        self.assertNotIn("monto", por[("TZX27", "2027-06-30")])     # índice futuro: sin monto
        self.assertFalse(any(e["ticker"] == "TZX30" for e in ev))   # fuera de la ventana
        tx = por[("TX28", "2027-05-09")]
        self.assertAlmostEqual(tx["amortizacion"], 10.0)
        self.assertAlmostEqual(tx["renta"], 2.25 / 2 * 40 / 100)    # saldo 40 antes de la cuota 7


class TestArmar(unittest.TestCase):
    def test_no_habil_y_sin_rueda(self):
        ev = [{"fecha": "2027-01-09", "ticker": "AL30", "moneda": "usd"}, {"fecha": "2026-12-30", "ticker": "AO27", "moneda": "usd"}]
        fer = {date(2026, 12, 25): "Navidad", date(2027, 1, 1): "Año Nuevo", date(2026, 12, 26): "sábado"}
        p = P.armar(ev, fer, {2027}, date(2026, 12, 4), date(2027, 12, 4))
        self.assertEqual([e["ticker"] for e in p["eventos"]], ["AO27", "AL30"])
        self.assertTrue(p["eventos"][1]["no_habil"])          # sábado
        self.assertFalse(p["eventos"][0]["no_habil"])
        self.assertEqual([(s["fecha"], s["provisorio"]) for s in p["sin_rueda"]],
                         [("2026-12-25", False), ("2027-01-01", True)])   # sin el sábado
        self.assertIn('id="calendario-pagos"', P.html(p))


if __name__ == "__main__":
    unittest.main()


class TestEventosAgenda(unittest.TestCase):
    def test_un_evento_por_dia(self):
        panel = {"eventos": [{"fecha": "2027-01-09", "ticker": "GD30", "moneda": "usd", "concepto": "renta_amortizacion"},
                             {"fecha": "2027-01-09", "ticker": "AL30", "moneda": "usd", "concepto": "renta_amortizacion"},
                             {"fecha": "2027-01-15", "ticker": "T15E7", "moneda": "ars", "concepto": "vencimiento"}]}
        ev = P.eventos_agenda(panel, "https://sitio/pagos/")
        self.assertEqual([(e["fecha_ar"], e["titulo"]) for e in ev],
                         [("2027-01-09", "Pagos de deuda: en dólares: GD30, AL30"), ("2027-01-15", "Pagos de deuda: vencen T15E7")])
        self.assertEqual(ev[0]["titulo_en"], "Debt payments: in dollars: GD30, AL30")
        self.assertEqual((ev[0]["estado"], ev[0]["link"], ev[0]["en_mail"]), ("fijo", "https://sitio/pagos/", True))
        self.assertEqual(P.eventos_agenda(None, "x"), [])
