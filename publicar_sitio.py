"""Chequeo del sitio antes de publicarlo en el repo público (ronda post-Twitter, Bloque 9).

El código vive en un repo privado; coyuntura.yml copia `docs/` a un repo público aparte (sólo el sitio, sin
historial) con una clave de despliegue (secret SITIO_DEPLOY_KEY). Antes de cada subida, `python publicar_sitio.py
docs` revisa que en la carpeta haya sólo archivos del sitio y nada que no deba salir: tokens, claves, direcciones de
mail completas (salvo la de contacto, sitio.MAIL_CONTACTO, que va a propósito desde el 11/12/2026) ni el valor de ningún secret de la corrida. Si encuentra
algo, sale con error y no se publica.
"""
from __future__ import annotations

import os
import re
import sys
from pathlib import Path

EXTENSIONES = {".html", ".csv", ".ics", ".js", ".json", ".css", ".png", ".svg", ".ico", ".txt", ".xml", ".webmanifest"}
ARCHIVOS_SIN_EXT = {".nojekyll", "CNAME"}
BINARIOS = {".png", ".ico"}
PATRONES = [
    ("token de GitHub", re.compile(r"\b(gh[pousr]_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,})")),
    ("JWT (ej. token del INDEC)", re.compile(r"\beyJ[A-Za-z0-9_-]{10,}\.eyJ[A-Za-z0-9_-]{10,}")),
    ("clave privada", re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----")),
    ("dirección de mail", re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}\b")),
]
MAIL_CONTACTO = "pedrothill31@gmail.com"   # el de sitio.MAIL_CONTACTO (pedido de Pedro): el único mail permitido
# Secrets de la corrida: su valor nunca puede aparecer en el sitio (MAIL_TO puede traer varias direcciones).
SECRETS = ("INDEC_API_TOKEN", "GMAIL_APP_PASSWORD", "GMAIL_USER", "MAIL_TO", "KIT_API_KEY", "SITIO_DEPLOY_KEY")


def _valores_secretos(env: dict) -> list[str]:
    out = []
    for k in SECRETS:
        v = (env.get(k) or "").strip()
        out += [p.strip() for p in re.split(r"[,;\s]+", v) if len(p.strip()) >= 6] if k == "MAIL_TO" else ([v] if len(v) >= 6 else [])
    return out


def chequear(carpeta: Path, env: dict | None = None) -> list[str]:
    """Problemas encontrados (lista vacía = se puede publicar)."""
    env = os.environ if env is None else env
    secretos = _valores_secretos(env)
    problemas = []
    for f in sorted(p for p in carpeta.rglob("*") if p.is_file()):
        rel = f.relative_to(carpeta).as_posix()
        if any(parte.startswith(".") and parte != ".nojekyll" for parte in f.relative_to(carpeta).parts):
            problemas.append(f"{rel}: archivo oculto")
            continue
        if f.suffix.lower() not in EXTENSIONES and f.name not in ARCHIVOS_SIN_EXT:
            problemas.append(f"{rel}: tipo de archivo que no es del sitio")
            continue
        if f.suffix.lower() in BINARIOS:
            continue
        texto = f.read_text(encoding="utf-8", errors="replace").replace(MAIL_CONTACTO, "")
        for nombre, rx in PATRONES:
            m = rx.search(texto)
            if m:
                problemas.append(f"{rel}: {nombre} ({m.group(0)[:4]}…)")
        for s in secretos:
            if s in texto and s != MAIL_CONTACTO:
                problemas.append(f"{rel}: contiene el valor de un secret")
                break
    return problemas


def main(argv: list[str]) -> int:
    carpeta = Path(argv[1] if len(argv) > 1 else "docs")
    problemas = chequear(carpeta)
    if problemas:
        for p in problemas:
            print(f"::error title=Publicar sitio::{p}")
        print(f"{len(problemas)} problema(s): el sitio NO se publica.")
        return 1
    n = sum(1 for p in carpeta.rglob("*") if p.is_file())
    print(f"Sitio OK para publicar: {n} archivos en {carpeta}/")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
