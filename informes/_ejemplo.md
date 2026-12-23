---
# Plantilla (no se publica: los archivos que empiezan con "_" quedan afuera).
# Copiala a informes/coyuntura/ o informes/financiero/ con otro nombre (ej. 2026-12-inflacion.md).
titulo: "Título del informe"
fecha: 2026-12-23          # AAAA-MM-DD. Con fecha futura se publica ese día.
resumen: "Una o dos líneas que van en el índice y en la tarjeta al compartir."
autor: Pedro Thill         # opcional (por defecto Pedro Thill)
tags: [inflación, actividad]
idioma: es                 # es o en
# pdf: informe.pdf         # opcional: versión descargable, en la misma carpeta que este archivo
# imagen: tapa.png         # opcional: imagen para compartir (1200 x 630); si no, la del sitio
# slug: mi-url             # opcional: la URL queda /informes/<sección>/<slug>/ (por defecto año-mes + título)
# traduccion: 2026-12-inflation   # opcional: slug o nombre de archivo de la versión en el otro idioma
# borrador: true           # opcional: no se publica
---

Texto en **Markdown** común: párrafos, *itálicas*, [links](https://radareconomico.com.ar/), listas, tablas y
notas al pie[^1].

## Un subtítulo

Un gráfico del sitio se embebe con su ID, el de la dirección de la página de la serie
(radareconomico.com.ar/serie/**inflacion-mensual**/), en una línea sola:

{{grafico: inflacion-mensual, desde: 2023-12}}

`desde` y `hasta` son opcionales (AAAA-MM o AAAA-MM-DD) y fijan el rango con el que abre el gráfico:

{{grafico: riesgo-pais, desde: 2024-01, hasta: 2025-12}}

| Indicador | Último | Anterior |
|-----------|-------:|---------:|
| Ejemplo   | 1,9%   | 2,1%     |

Una imagen propia, guardada en la misma carpeta: `![Descripción](grafico.png)`.

[^1]: Las notas al pie van al final del informe.
