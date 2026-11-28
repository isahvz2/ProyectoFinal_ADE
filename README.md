# Proyecto final ADE · Grupo 4 · Barranquilla

**Planeación biobjetivo costo–emisiones de tres microrredes con degradación de la batería (NSGA-II, año completo).**

Distribución y Almacenamiento de Energía, Fundación Universidad de América, Prof. José Luis Paternina Durán.
Integrantes: Nicolás Álvarez y Laura Isabella Bernal Sánchez.

    min [ f1 = C_inv + C_om + C_deg ,  f2 = emisiones anuales de CO2e (t CO2e/año) ]

Se trabaja con tres microrredes (industrial, residencial y comercial) en Barranquilla, con venta de
excedentes a la red y las 8 760 horas del año. La extensión del Grupo 4 es la **degradación de la batería**,
que se modela con cuatro elementos:

- un gen DoD (profundidad de descarga) que fija el SOC mínimo en 1 − DoD;
- un costo de desgaste por kWh descargado, que depende de la DoD según la curva de Wöhler;
- una restricción de vida útil mínima de 10 años;
- la vida calendario corregida por la temperatura de Barranquilla.

## Cambios respecto al código de clase

| Archivo | Cambio |
|---|---|
| `microrred/modelo.py` | f2 = emisiones hora a hora con `EF_t^red`; gen DoD; término `C_deg` en f1; restricción de vida mínima (g4); reparación con SOC_min = 1 − DoD y x_NC = 1 cuando hay red |
| `microrred/datos.py` | Lee las entradas de la carpeta de cada microrred y la nueva columna `EF_red_kgkWh` |
| `microrred/parametros.py` | Lee `parametros.csv` de la carpeta indicada |
| `microrred/analisis_hv.py` | Los dos objetivos se minimizan |
| `optimizar.py` | Opciones `--entradas`, `--degradacion si/no` y `--salida`. Guarda todos los frentes capturados y grafica el despacho en un día típico y en el día de falla |
| `sintonizar.py` | **Nuevo.** Calcula el G mínimo a partir de una corrida larga por población (NSGA-II es determinista con semilla fija) |
| `herramientas/generar_entradas.py` | **Nuevo.** Construye las tres carpetas de entradas |

## Estructura

```
entradas_industrial/  entradas_residencial/  entradas_comercial/
    clima.csv        NASA POWER 2025 Barranquilla (ALLSKY_SFC_SW_DWN, T2M, WS50M), 8760 h
    perfiles.csv     MO, DY, HR, D_C_kW, D_NC_kW, A, EF_red_kgkWh
    parametros.csv   costos, cotas, emisiones, degradación, NSGA-II
docs/                fuentes_y_supuestos.md (fuentes de todos los datos) y figuras de entrada
resultados/<microrred>/
    pob50|pob100|pob200_con_degradacion/       corridas de sintonización (3000 generaciones)
    sintonizacion_con_degradacion.csv/png      G mínimo, evaluaciones, tiempo y HV por población
    final_pob<N>_G<G>_con_degradacion/         configuración elegida (frentes del informe)
    final_pob<N>_G<G>_sin_degradacion/         modelo base, para comparar
```

## Configuración elegida (sintonización por número de evaluaciones)

| Microrred | Población | G | Evaluaciones | Rodilla: PV / WT / BSS · DoD | f1 [M COP] | f2 [t CO2e/año] |
|---|---|---|---|---|---|---|
| Industrial | 200 | 1050 | 210 000 | 140 kW / 180 kW / 250 kWh · 0,90 | 3 345 | 120,9 |
| Residencial | 100 | 1000 | 100 000 | 6 kW / 39 kW / 31 kWh · 0,89 | 633 | 43,4 |
| Comercial | 100 | 1210 | 121 000 | 91 kW / 41 kW / 104 kWh · 0,90 | 1 203 | 54,7 |

## Reproducir los resultados (Windows, PowerShell)

```powershell
pip install -r requirements.txt
python herramientas/generar_entradas.py                                  # (opcional) regenera las entradas

# 1) Sintonización: corridas largas de 3000 generaciones en paralelo (pob 100 y 200, y modelo base con pob 200)
powershell -ExecutionPolicy Bypass -File .\lanzar_todo.ps1
powershell -ExecutionPolicy Bypass -File .\lanzar_pob50.ps1               # población 50
powershell -ExecutionPolicy Bypass -File .\terminar_sintonizacion.ps1     # G mínimo de cada microrred

# 2) Corridas finales con la configuración elegida, con y sin degradación
powershell -ExecutionPolicy Bypass -File .\lanzar_finales.ps1
```

Corrida individual:

```powershell
python optimizar.py --entradas entradas_industrial --pob 200 --gen_max 1050 --degradacion si
```

Cada corrida genera `frente_pareto.csv/png`, `hv.png`, `despacho_dia_tipico.png`,
`despacho_dia_falla.png`, `despacho_rodilla.csv` (8760 h), `resumen.json`, `historial_factibilidad.csv`
y `capturas_frente.npz`.

Requisitos: Python 3.10 o superior, numpy, pandas, matplotlib y pymoo 0.6.2. Las corridas usan semilla 1.
