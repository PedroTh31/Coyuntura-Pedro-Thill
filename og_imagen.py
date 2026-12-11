"""Imagen fija para compartir (og:image / tarjeta de Twitter), ronda Twitter, Bloque 1, opción (a) de Pedro:
sin datos (no es un gráfico; la regla dura #2 sigue: los gráficos son Chart.js). 1200 × 630 px, colores de
tema.py. Se corre a mano UNA vez (`python og_imagen.py`, necesita Pillow, que NO está en requirements.txt:
el pipeline no la regenera) y la imagen queda versionada en docs/img/compartir.png. Volver a correrla si
cambia el nombre, la paleta o la tipografía. Desde el Bloque 11 post-Twitter también arma el favicon
(docs/img/favicon.svg, favicon-32.png y apple-touch-icon.png).
"""
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from sitio import AUTOR, BAJADA_SITIO, NOMBRE_SITIO
from tema import TEMA

SALIDA = Path(__file__).parent / "docs" / "img" / "compartir.png"
FUENTES = Path("C:/Windows/Fonts")


def _fuente(nombres, tam):
    for n in nombres:
        for base in (FUENTES, Path("/usr/share/fonts/truetype/dejavu")):
            if (base / n).exists():
                return ImageFont.truetype(str(base / n), tam)
    raise FileNotFoundError(f"ninguna de {nombres}")


def _radar(d, cx, cy, r, ancho):
    """Anillos y ejes de radar en el color de contexto, con un barrido en principal_2 (Bloque 11)."""
    for k in (1, 2 / 3, 1 / 3):
        rr = r * k
        d.ellipse([cx - rr, cy - rr, cx + rr, cy + rr], outline=TEMA["principal_3"], width=ancho)
    d.line([cx, cy - r, cx, cy + r], fill=TEMA["principal_3"], width=ancho)
    d.line([cx - r, cy, cx + r, cy], fill=TEMA["principal_3"], width=ancho)
    d.pieslice([cx - r, cy - r, cx + r, cy + r], start=-30, end=0, fill=TEMA["principal_2"])


def generar(salida: Path = SALIDA) -> Path:
    """Tarjeta para compartir (Bloque 11 post-Twitter): nombre, bajada y autor sobre el azul marino, y un radar."""
    W, H = 1200, 630
    img = Image.new("RGB", (W, H), TEMA["principal_1"])
    d = ImageDraw.Draw(img)
    serif = lambda t: _fuente(["georgiab.ttf", "DejaVuSerif-Bold.ttf"], t)
    serif_i = lambda t: _fuente(["georgiai.ttf", "DejaVuSerif.ttf"], t)
    sans = lambda t: _fuente(["arial.ttf", "DejaVuSans.ttf"], t)
    # "radAR" (11/12/2026): el AR en el celeste de contexto, como en la cabecera; debajo, el subtítulo.
    base = NOMBRE_SITIO[:-2]
    d.text((88, 150), base, font=serif(128), fill="#FFFFFF")
    d.text((88 + d.textlength(base, font=serif(128)), 150), NOMBRE_SITIO[-2:], font=serif(128),
           fill=TEMA["principal_contexto"])
    d.text((94, 322), BAJADA_SITIO.upper(), font=sans(38), fill=TEMA["principal_contexto"])
    d.text((92, 508), "por ", font=serif_i(36), fill="#FFFFFF")
    d.text((92 + d.textlength("por ", font=serif_i(36)), 508), AUTOR, font=serif(36), fill="#FFFFFF")
    _radar(d, 940, 300, 200, 4)
    d.ellipse([1046 - 10, 230 - 10, 1046 + 10, 230 + 10], fill="#FFFFFF")
    d.ellipse([850 - 8, 380 - 8, 850 + 8, 380 + 8], fill="#FFFFFF")
    salida.parent.mkdir(parents=True, exist_ok=True)
    img.save(salida, optimize=True)
    return salida


FAVICON_SVG = (
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64"><rect width="64" height="64" rx="10" fill="{p1}"/>'
    '<path d="M44 6 A14 14 0 0 1 58 20 M44 13 A7 7 0 0 1 51 20" fill="none" stroke="{p3}" stroke-width="3" '
    'stroke-linecap="round"/><circle cx="44" cy="20" r="2.5" fill="{p3}"/>'
    '<text x="28" y="50" text-anchor="middle" font-family="Georgia,serif" font-weight="700" '
    'font-size="40" fill="#fff">R</text></svg>' + chr(10))


def generar_favicon(carpeta: Path = SALIDA.parent) -> list[Path]:
    """Favicon (Bloque 11): una R en serif sobre el azul marino con arcos de radar. SVG + PNG de 32 y 180 px."""
    svg = carpeta / "favicon.svg"
    svg.write_text(FAVICON_SVG.format(p1=TEMA["principal_1"], p3=TEMA["principal_3"]), encoding="utf-8")
    salidas = [svg]
    for tam, nombre in ((32, "favicon-32.png"), (180, "apple-touch-icon.png")):
        n = 512
        img = Image.new("RGBA", (n, n), (0, 0, 0, 0))
        d = ImageDraw.Draw(img)
        d.rounded_rectangle([0, 0, n - 1, n - 1], radius=80, fill=TEMA["principal_1"])
        cx, cy = 352, 160   # arcos de radar en la esquina (con un círculo entero parecería el signo de marca registrada)
        for r in (112, 56):
            d.arc([cx - r, cy - r, cx + r, cy + r], start=270, end=360, fill=TEMA["principal_3"], width=24)
        d.ellipse([cx - 20, cy - 20, cx + 20, cy + 20], fill=TEMA["principal_3"])
        f = _fuente(["georgiab.ttf", "DejaVuSerif-Bold.ttf"], 330)
        d.text((224, 290), "R", font=f, fill="#FFFFFF", anchor="mm")
        ruta = carpeta / nombre
        img.resize((tam, tam), Image.LANCZOS).save(ruta, optimize=True)
        salidas.append(ruta)
    return salidas


if __name__ == "__main__":
    print(generar())
    print(*generar_favicon(), sep=chr(10))
