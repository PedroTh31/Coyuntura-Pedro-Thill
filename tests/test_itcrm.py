"""Tipo de cambio real (planilla del BCRA + estimación propia) y monedas del mundo. Sin red."""
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np
import openpyxl
import pandas as pd

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))
import dashboard  # noqa: E402
import fuentes_itcrm as F  # noqa: E402
import monedas  # noqa: E402

DIAS = pd.date_range("2025-01-01", "2026-06-30")
FIN_PRECIOS = pd.Timestamp("2026-04-30")   # en la planilla sintética, los precios se congelan el 01/05/2026
MESES = pd.period_range("2024-12", "2026-06", freq="M")


def _mundo():
    """Un mundo sintético con la convención verificada de la planilla: bilateral = cotización × precios relativos."""
    fx, ipc = {}, {}
    for i, (mon, pais) in enumerate(F.SOCIOS.values()):
        fx[mon] = pd.Series(100 * np.exp(0.0004 * (i + 1) * np.arange(len(DIAS)) + 0.01 * np.sin(np.arange(len(DIAS)) / (5 + i))),
                            index=DIAS)
        ipc[pais] = pd.Series(100 * 1.002 ** np.arange(len(MESES)) * (1 + i / 1000), index=MESES)
    arg = pd.Series(100 * 1.02 ** np.arange(len(MESES)), index=MESES)
    w = pd.DataFrame({s: 1.0 for s in F.SOCIOS}, index=pd.date_range("2025-01-01", "2026-04-01", freq="MS"))
    w = w.div(w.sum(axis=1), axis=0)
    base = pd.DataFrame({c: [100.0] for c in (F.MULTI, *F.SOCIOS)}, index=[DIAS[0]])
    verdad = pd.concat([base, F.extender(base, w, fx, ipc, arg, None, DIAS[0], DIAS[-1])])
    congelada = verdad.copy()
    for s, (mon, _) in F.SOCIOS.items():   # después del ancla, sólo se mueve por el tipo de cambio
        t = congelada.index > FIN_PRECIOS
        congelada.loc[t, s] = verdad.at[FIN_PRECIOS, s] * (fx[mon] / fx[mon][FIN_PRECIOS]).reindex(congelada.index[t]).values
    return fx, ipc, arg, w, verdad, congelada


class TestCalculo(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.fx, cls.ipc, cls.arg, cls.w, cls.verdad, cls.congelada = _mundo()

    def test_ancla_detecta_los_precios_congelados(self):
        self.assertEqual(F.ancla(self.congelada, self.fx), FIN_PRECIOS)

    def test_ancla_con_precios_al_dia_es_el_ultimo_dia(self):
        self.assertEqual(F.ancla(self.verdad.loc[:"2026-06-15"], self.fx), pd.Timestamp("2026-06-15"))

    def test_extender_recupera_la_verdad(self):
        e = F.extender(self.congelada, self.w, self.fx, self.ipc, self.arg, None, FIN_PRECIOS, DIAS[-1])
        self.assertEqual(e.index[0], FIN_PRECIOS + pd.Timedelta(days=1))
        dif = (e / self.verdad.loc[e.index] - 1).abs().max().max()
        self.assertLess(dif, 1e-9)
        # la planilla congelada queda por encima: no descuenta la inflación argentina
        self.assertGreater(self.congelada["Brasil"].iloc[-1], e["Brasil"].iloc[-1] * 1.02)

    def test_mes_sin_ipc_repite_la_ultima_variacion(self):
        v = F.variaciones(self.arg.loc[:"2026-04"], pd.period_range("2026-04", "2026-06", freq="M"))
        np.testing.assert_allclose(v.values, np.log(1.02))

    def test_rem_para_el_mes_sin_publicar_y_nunca_para_el_publicado(self):
        rem = {pd.Period("2026-04", "M"): 9.0, pd.Period("2026-05", "M"): 3.0}
        v = F.variaciones(self.arg.loc[:"2026-04"], pd.period_range("2026-04", "2026-06", freq="M"), rem)
        np.testing.assert_allclose(v.values, np.log([1.02, 1.03, 1.03]))

    def test_hueco_interno_se_reparte(self):
        s = self.arg.drop(pd.Period("2026-02", "M"))
        v = F.variaciones(s, pd.period_range("2026-01", "2026-04", freq="M"))
        np.testing.assert_allclose(v.values, np.log(1.02))

    def test_socio_chico_sin_ipc_se_tolera_y_uno_grande_no(self):
        w = self.w.copy()
        w.loc[:, "Vietnam"] = 0.01
        w = w.div(w.sum(axis=1), axis=0)
        sin_vnm = {k: v for k, v in self.ipc.items() if k != "VNM"}
        e = F.extender(self.congelada, w, self.fx, sin_vnm, self.arg, None, FIN_PRECIOS, DIAS[-1])
        self.assertNotIn("Vietnam", e.columns)
        self.assertFalse(e[F.MULTI].isna().any())
        with self.assertRaises(F.ItcrmError):
            F.extender(self.congelada, self.w, self.fx, {k: v for k, v in self.ipc.items() if k != "BRA"}, self.arg,
                       None, FIN_PRECIOS, DIAS[-1])

    def test_mensual_sin_el_mes_en_curso(self):
        m = F.mensual(self.verdad["Brasil"], pd.Timestamp("2026-06-30"))
        self.assertEqual(m.index[-1], pd.Timestamp("2026-05-01"))


class TestPlanilla(unittest.TestCase):
    def _xlsx(self, quitar=None):
        socios = [s for s in F.SOCIOS if s != quitar]
        wb = openpyxl.Workbook()
        a = wb.active
        a.title = "ITCRM y bilaterales"
        a.append(["Índices con base 17-12-15=100"])
        a.append(["Período", "ITCRM "] + [f"ITCRB {s}" for s in socios])
        a.append([pd.Timestamp("2026-07-31").to_pydatetime(), 85.3] + [90.0] * len(socios))
        a.append(["Fuente: INDEC"])
        b = wb.create_sheet("Ponderadores")
        b.append(["En porcentaje"])
        b.append(["Período"] + socios + [None])
        b.append([pd.Timestamp("2026-08-01").to_pydatetime()] + [100 / len(socios)] * len(socios) + [None])
        f = io.BytesIO()
        wb.save(f)
        return f.getvalue()

    def test_lee_indices_y_ponderadores(self):
        d, w = F.leer_planilla(self._xlsx())
        self.assertEqual(d.at[pd.Timestamp("2026-07-31"), F.MULTI], 85.3)
        self.assertAlmostEqual(float(w.iloc[0].sum()), 1)

    def test_columna_faltante_falla(self):
        with self.assertRaises(F.ItcrmError):
            F.leer_planilla(self._xlsx(quitar="China"))

    def test_fmi_y_ocde(self):
        x = ('<DataSet><Series COUNTRY="URY" FREQUENCY="M"><Obs TIME_PERIOD="2026-M07" OBS_VALUE="118.1"/>'
             '<Obs TIME_PERIOD="2026-M08" OBS_VALUE="118.49"/></Series></DataSet>')
        self.assertEqual(F.leer_fmi(x)["URY"][pd.Period("2026-08", "M")], 118.49)
        o = F.leer_ocde("REF_AREA,TIME_PERIOD,OBS_VALUE\nBRA,2026-10,178.8\nBRA,2026-11,179.4\nBRA,2026-12,\n")
        self.assertEqual(o["BRA"].index[-1], pd.Period("2026-11", "M"))
        with self.assertRaises(F.ItcrmError):
            F.leer_ocde("<html>error</html>")


class TestMarca(unittest.TestCase):
    def test_marcar_y_tramo_punteado(self):
        with tempfile.TemporaryDirectory() as d:
            viejo, F.ESTADO = F.ESTADO, Path(d) / "e.json"
            try:
                F.ESTADO.write_text(json.dumps({"ancla": "2026-07-31", "hasta": "2026-12-23"}), encoding="utf-8")
                ind = {"nombre": "X", "bloque": "b", "vista": "overlay", "series": ["of", "est"], "estimadas": ["est"],
                       "estimado": "itcrm", "unidad": "índice"}
                F.marcar([ind])
            finally:
                F.ESTADO = viejo
        self.assertIn("31/07/2026", ind["subtitulo"])
        f = pd.date_range("2026-07-01", "2026-08-31")
        h = pd.concat([pd.DataFrame({"fecha": f, "indicador": n, "valor": 1.0}) for n in ("of", "est")])
        card, sj = dashboard._serie_overlay(0, ind, h)
        card.update(slug="x")
        self.assertIn("estimación propia", dashboard._card_compacta(card))
        self.assertEqual(sj["full_dates"][sj["estimado_i"]][:10], "2026-08-01")
        self.assertEqual([x["estimada"] for x in sj["datasets"]], [False, True])


class TestMonedas(unittest.TestCase):
    def setUp(self):
        d = pd.bdate_range("2025-11-20", "2026-12-23")
        self.fx = {c: pd.Series(100.0, index=d) for c in ("USD", *monedas.MONEDAS)}
        self.fx["USD"] = pd.Series(1000.0, index=d)
        self.fx["BRL"] = pd.Series(200.0, index=d)
        self.fx["BRL"].iloc[-1] = 220.0    # el real sube 10% en pesos y contra el dólar
        self.real = {"Brasil": {"1": 25.0, "3": None, "12": -20.0}}

    def test_signos(self):
        p = monedas.armar(self.fx, self.real)
        r = p["filas"][0]
        self.assertAlmostEqual(r["cotiz"], 1000 / 220)
        for k in ("dia", "semana", "anio"):
            self.assertAlmostEqual(r[k], 10)
        m = next(x for x in p["mapa"] if x["iso"] == "BRL")
        self.assertAlmostEqual(m["nominal"][1], (200 / 220 - 1) * 100)   # el peso se deprecia: negativo
        self.assertAlmostEqual(m["real"][1], -20)
        self.assertAlmostEqual(m["real"][12], 25)
        self.assertIsNone(m["real"][3])

    def test_html(self):
        h = monedas.html(monedas.armar(self.fx, self.real), {"ancla": "2026-07-31", "hasta": "2026-12-23"}, "../serie/x/")
        self.assertIn("MXN", h)
        self.assertNotIn("MXP", h)
        self.assertIn("estimación propia", h)
        self.assertIn('data-en="The peso against each currency"', h)
        self.assertNotIn("nan", h)


if __name__ == "__main__":
    unittest.main()
