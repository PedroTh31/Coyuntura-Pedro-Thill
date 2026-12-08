"""Organismos sólo con publicados (ronda post-Twitter, Bloque 0.8): comunicaciones del BCRA y CPI/empleo de la BLS.
Sin red: fixtures reales bajadas el 08/12/2026."""
import json
import sys
import unittest
from datetime import date
from pathlib import Path

import yaml

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))
import cal_publicados as P  # noqa: E402
import calendario_externo as X  # noqa: E402

FIX = Path(__file__).resolve().parent / "fixtures"
CFG = yaml.safe_load((RAIZ / "calendario.yaml").read_text(encoding="utf-8"))
ORG = {o["id"]: o for o in X.organismos(CFG)}
PDF = {("A", 8490): (FIX / "cal_bcra_com_A8490.pdf").read_bytes(), ("B", 13269): (FIX / "cal_bcra_com_B13269.pdf").read_bytes()}


class _Resp:
    def __init__(self, status, contenido=b"", tipo="application/pdf"):
        self.status_code, self.content, self.headers = status, contenido, {"Content-Type": tipo}

    def raise_for_status(self):
        if self.status_code != 200:
            raise RuntimeError(self.status_code)


class _Sesion:
    """HEAD/GET sobre un conjunto de PDFs: {(letra, número): bytes}."""
    def __init__(self, pdfs):
        self.pdfs, self.headers, self.pedidos = pdfs, {}, []

    def _clave(self, url):
        nombre = url.rsplit("/", 1)[1][:-4]
        return nombre[0], int(nombre[1:])

    def head(self, url, **kw):
        self.pedidos.append(url)
        return _Resp(200) if self._clave(url) in self.pdfs else _Resp(404, tipo="text/html")

    def get(self, url, **kw):
        return _Resp(200, self.pdfs[self._clave(url)])


def org_bcra(desde):
    return dict(ORG["bcra_com"], publicados=dict(ORG["bcra_com"]["publicados"], desde=desde))


class TestBcra(unittest.TestCase):
    def test_lee_encabezado_y_asunto(self):
        a = P.leer_comunicacion(PDF[("A", 8490)], "A", 8490)
        self.assertEqual(a["fecha"], "2026-10-08")
        self.assertEqual(a["url"], "https://www.bcra.gob.ar/archivos/Pdfs/comytexord/A8490.pdf")
        self.assertTrue(a["titulo"].startswith("Comunicación “A” 8490: Operaciones al Contado a Liquidar y a Término"), a["titulo"])
        self.assertNotIn("CONAU", a["titulo"])
        self.assertNotIn("Capi- tales", a["titulo"])
        b = P.leer_comunicacion(PDF[("B", 13269)], "B", 13269)
        self.assertEqual(b["fecha"], "2026-12-03")
        self.assertEqual(b["titulo_fuente"], "OPASI 2 – Garantía de los depósitos – Tasas de referencia")
        self.assertTrue(b["titulo_en"].startswith("BCRA Communication “B” 13269 (in Spanish): OPASI 2"))

    def test_numero_que_no_coincide_falla(self):
        with self.assertRaises(X.ExternoFormatoError):
            P.leer_comunicacion(PDF[("A", 8490)], "A", 8491)

    def test_busca_desde_el_ultimo_conocido(self):
        s = _Sesion({("A", 8489): b"", ("A", 8490): PDF[("A", 8490)], ("B", 13268): b"", ("B", 13269): PDF[("B", 13269)]})
        items = P.bajar_bcra(org_bcra({"A": 8489, "B": 13268}), sesion=s)
        self.assertEqual([(i["tipo"], i["numero"]) for i in items], [("A", 8490), ("B", 13269)])
        # con la caché, la corrida siguiente no vuelve a bajar nada
        self.assertEqual(P.bajar_bcra(org_bcra({"A": 8489, "B": 13268}), previos=items, sesion=s), [])

    def test_tolera_un_numero_salteado(self):
        s = _Sesion({("A", 8488): b"", ("A", 8490): PDF[("A", 8490)]})
        self.assertEqual([i["numero"] for i in P.bajar_bcra(org_bcra({"A": 8488}), sesion=s)], [8490])

    def test_ultimo_conocido_que_no_responde_falla(self):
        with self.assertRaises(X.ExternoFormatoError):
            P.bajar_bcra(org_bcra({"A": 8490}), sesion=_Sesion({}))


class TestBls(unittest.TestCase):
    def setUp(self):
        self.json = json.loads((FIX / "cal_bls_2026-12-08.json").read_text(encoding="utf-8"))

    def post(self, cuerpo):
        class R:
            def raise_for_status(self): pass
            def json(self_): return cuerpo
        return lambda url, **kw: R()

    def org(self, cpi, empleo):
        o = ORG["bls"]
        series = [dict(s, desde=cpi if s["tipo"] == "cpi" else empleo) for s in o["publicados"]["series"]]
        return dict(o, publicados=dict(o["publicados"], series=series))

    def test_mes_nuevo_se_marca_publicado_con_la_fecha_de_deteccion(self):
        items = P.bajar_bls(self.org("2026-09", "2026-11"), hoy=date(2026, 12, 8), post=self.post(self.json))
        self.assertEqual(len(items), 1)
        i = items[0]
        self.assertEqual((i["tipo"], i["periodo_iso"], i["fecha"]), ("cpi", "2026-10", "2026-12-08"))
        self.assertEqual(i["titulo"], "CPI de EE.UU. de octubre de 2026: ya publicado (detectado el 08/12)")
        self.assertEqual(i["url"], "https://www.bls.gov/news.release/cpi.nr0.htm#2026-10")

    def test_ya_conocido_no_se_repite(self):
        previos = [{"tipo": "cpi", "periodo_iso": "2026-10"}]
        self.assertEqual(P.bajar_bls(self.org("2026-09", "2026-11"), previos, hoy=date(2026, 12, 9), post=self.post(self.json)), [])

    def test_api_con_error_falla(self):
        with self.assertRaises(X.ExternoFormatoError):
            P.bajar_bls(self.org("2026-09", "2026-11"), hoy=date(2026, 12, 8),
                        post=self.post({"status": "REQUEST_NOT_PROCESSED", "message": ["límite diario"]}))


class TestIntegracion(unittest.TestCase):
    def test_actualizar_y_eventos(self):
        item = P.leer_comunicacion(PDF[("B", 13269)], "B", 13269)

        class Mod:
            USA_PREVIOS = True
            def bajar_anunciados(self, org, hoy): return [], []
            def bajar_publicados(self, org, previos=()): return [item] if org["id"] == "bcra_com" else []

        cfg = {"externos": [o for o in CFG["externos"] if o["id"] in ("bcra_com", "bls")]}
        cache = {"anunciados": {}, "publicados": {}}
        diarios, semanales, _ = X.actualizar(cache, cfg, date(2026, 12, 8), modulos={"bcra_com": Mod(), "bls": Mod()})
        self.assertEqual((diarios, semanales), ([], []))   # solo_publicados: sin alerta de "no tiene fechas"
        ev = X.eventos(cache, cfg, date(2026, 12, 8))
        self.assertEqual(len(ev), 1)
        e = ev[0]
        self.assertEqual((e["estado"], e["fecha_ar"], e["org"], e["en_mail"]), ("publicado", "2026-12-03", "bcra_com", False))
        self.assertTrue(e["titulo"].startswith("Comunicación “B” 13269: OPASI 2"))
        self.assertTrue(e["titulo_en"].startswith("BCRA Communication"))
        self.assertEqual(e["link"], item["url"])


if __name__ == "__main__":
    unittest.main()
