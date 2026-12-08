# Desestacionalización propia: validación (07/12/2026)

Método elegido por Pedro: STL robusto (statsmodels) sobre el logaritmo de la serie mensual (`desest.py`).
Validado contra las desestacionalizadas OFICIALES del INDEC (X-13ARIMA-SEATS), últimos 36 meses hasta sep-2026.

## Ventana estacional (variación mensual, promedio de los 6 pares)

| ventana | correlación m/m | dif. abs. media (pp) | signo coincide |
|---|---|---|---|
| 7  | 0,645 | 2,81 | 68,5% |
| **13** | **0,732** | **2,36** | **73,6%** |
| 25 | 0,734 | 2,48 | 73,2% |
| 35 | 0,742 | 2,45 | 73,6% |

Se usa 13: la menor diferencia media; la 7 deja centros de compras con correlación 0,28.

## Con ventana 13, por serie

| serie | corr. m/m | dif. m/m (pp) | signo m/m | corr. 3m/3m | dif. 3m/3m (pp) | volatilidad m/m de la oficial (pp) |
|---|---|---|---|---|---|---|
| IPI manufacturero | 0,632 | 3,47 | 63,9% | 0,953 | 1,03 | 1,97 |
| IPI minero | 0,711 | 1,13 | 80,6% | 0,894 | 0,63 | 1,44 |
| ISAC | 0,850 | 3,15 | 77,8% | 0,980 | 1,49 | 3,99 |
| Supermercados | 0,622 | 1,75 | 66,7% | 0,976 | 0,61 | 1,64 |
| Autoservicios mayoristas | 0,885 | 1,41 | 77,8% | 0,958 | 1,39 | 2,56 |
| Centros de compras | 0,693 | 3,25 | 75,0% | 0,950 | 1,75 | 4,09 |

(3m/3m = variación del promedio de 3 meses contra los 3 anteriores.)

## Corrección por días hábiles y Pascua (probada y descartada)

Regresión previa del log sobre los días de semana del mes (total lun-vie, o cada día contra el domingo) y la
proporción de los 8 días anteriores a Pascua que cae en el mes, centradas por mes calendario, iterada con STL.
Mejora el IPI manufacturero (2,10 pp en vez de 3,47) pero empeora ISAC, centros de compras e IPI minero: sin la
lista histórica de feriados nacionales (calendario.yaml sólo tiene los años recientes) sobreajusta. No se usa.

## Conclusión y uso

- La variación MENSUAL desestacionalizada es ruidosa por naturaleza: la diferencia con el INDEC es del orden de
  la volatilidad de la propia serie oficial (revisiones, días hábiles, Pascua). En promedios de 3 meses la
  coincidencia es muy alta (0,89-0,98).
- Donde el INDEC publica una desestacionalizada, el monitor usa la oficial. La propia (rotulada "desest.
  propia") sólo donde no hay oficial, con nota que dice que no corrige por días hábiles ni Pascua.
