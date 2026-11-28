# Fuentes y supuestos de los datos de entrada · Grupo 4 (Barranquilla)

Cada valor se marca como **[Dato]** (tomado directamente de la fuente), **[Calculado]** (obtenido con una
operación explícita a partir de datos con fuente) o **[Supuesto]** (decisión del grupo, con su justificación).
Todo está en `entradas_<microrred>/parametros.csv` y `perfiles.csv`, y se regenera con
`python herramientas/generar_entradas.py`.

---

## 1. Factores de emisión (nueva función objetivo f2)

| Parámetro | Valor | Tipo | Fuente y justificación |
|---|---|---|---|
| Media anual de EF_t^red | **0,220 kg CO2e/kWh** | [Dato] | UPME, *Factores de emisión del SIN 2024*, factor para inventarios de GEI o huella de carbono: 0,220 t CO2eq/MWh. |
| Perfil horario EF_t^red | 0,165 – 0,331 kg CO2e/kWh | [Calculado] + [Supuesto] | Ver sección 1.1. La media anual se conserva exactamente en 0,220. |
| EF_PV | **0,041 kg CO2e/kWh** | [Dato] | IPCC AR5 WGIII (2014), Anexo III: PV en techo, mediana 41 g CO2eq/kWh (rango 26–60). Se usa el valor de techo porque la microrred es distribuida. |
| EF_WT | **0,040 kg CO2e/kWh** | [Supuesto acotado por datos] | IPCC AR5: eólica en tierra de gran escala, mediana 11 g (rango 7–56). Turbinas pequeñas en Austria (Zajicek et al., 2023): 62 g CO2eq/kWh (Schachner SW5). La mini-eólica tiene más material por kWh que la de gran escala, pero las emisiones por kWh bajan cuando la turbina produce más, y Barranquilla tiene viento fuerte (6,9 m/s medios a 50 m, NASA POWER 2025). Por eso se toma un valor intermedio. |
| EF_BSS | **0,023 kg CO2e/kWh descargado** | [Calculado] | Peters et al. (2017): fabricar 1 Wh de capacidad Li-ion emite en promedio 110 g CO2eq, es decir 110 kg CO2e por kWh de capacidad. Repartido entre la energía que entrega en su vida: 110 / (6 000 ciclos × 0,8 DoD) = 0,023 kg/kWh. Solo se cuenta en la **descarga** (regla del enunciado). Valor alto de referencia para sensibilidad: 0,084 kg/kWh (Jasper et al., 2022, sistema residencial con electrónica de potencia). |

### 1.1 Construcción del perfil horario de la red

El enunciado pide que cada grupo construya el perfil horario y lo justifique. La UPME publica solo el valor
anual (0,220), así que se construyó así:

    EF_t^red = 0,220 · m(mes) · h(hora) / promedio[m · h]

Así la media de las 8 760 horas sigue siendo 0,220. La forma se apoya en hechos documentados del SIN:

- **Por hora, h(hora):**
  - **Mediodía (10–15 h): 0,88.** La generación solar se concentra en esas horas y ya pesa en la matriz. Según XM, en diciembre de 2025 los parques solares aportaron el 7,17 % de la generación. Toda esa energía se produce en unas 8 horas, así que al mediodía su participación es aproximadamente el doble.
  - **Punta (18–21 h): 1,20.** XM reporta que la falta de expansión exige más al parque existente, sobre todo para atender los periodos de punta. Esa franja la cubren las plantas térmicas, que emiten más.
  - **Resto del día: 0,95 a 1,05.**
- **Por mes, m(mes):**
  - **Verano seco (diciembre–abril): 1,00 a 1,25.** En la temporada seca los embalses bajan y el sistema depende más de la generación térmica (XM, 2025–2026).
  - **Invierno (mayo–noviembre): 0,85 a 0,95.**

**Limitación y mejora posible:** el perfil es una forma justificada, no una serie medida. Se puede reemplazar
por el factor horario real calculado con la generación por recurso de XM (portal Sinergox):
EF_t = Σ_k Gen_k,t · EF_k / Σ_k Gen_k,t. El código no cambia, solo la columna `EF_red_kgkWh`.

Figura: `docs/perfil_EF_red.png`.

---

## 2. Precio de la red (f1)

| Microrred | C_EG [COP/kWh] | Tipo | Fuente y justificación |
|---|---|---|---|
| Industrial | **944** | [Calculado] | Costo unitario (CU) de Air-e para noviembre de 2026: 936 COP/kWh (RCN, 26-oct-2026). Más la sobretasa de 8 COP/kWh para pagar la deuda de Air-e, que aplica a estratos 4–6, comercio e industria (MinEnergía, abril de 2026). **Sin contribución del 20 %:** los usuarios industriales están exentos (Ley 1430 de 2010, art. 2; Decreto 2860 de 2013). |
| Residencial | **944** | [Calculado] | El estrato 4 paga exactamente el CU, sin subsidio ni contribución (La República, abril de 2026). Más la sobretasa de 8 COP/kWh. |
| Comercial | **1 131** | [Calculado] | 936 × 1,20 (contribución de solidaridad del 20 % para usuarios comerciales, Ley 142 de 1994 y Ley 143 de 1994) + 8. |

El código de clase usa un solo precio para compra y venta. Ese precio diferenciado es la extensión del
Grupo 1, no la nuestra, así que se mantiene igual.

## 3. Indisponibilidad de la red (fallas)

Air-e cerró 2025 con **SAIDI = 38,21 h/año** y **SAIFI = 29,96 interrupciones/año** (Air-e Intervenida, vía
Blu Radio). Es decir, muchas fallas cortas, de aproximadamente 1,3 h cada una.

| Microrred | Fallas | Horas al año | Supuesto |
|---|---|---|---|
| Industrial | 1 al mes de 1–3 h | 26 | Alimentador industrial dedicado: menos expuesto que la red urbana, queda por debajo del SAIDI |
| Comercial | 2 al mes de 1–2 h | 33 | Circuito urbano: cerca del SAIDI de Air-e |
| Residencial | 3 al mes de 1–2 h | 52 | Red de baja tensión de barrio: más expuesta, queda por encima del promedio |

Las fallas son aleatorias pero reproducibles (semillas 41, 42 y 43).

## 4. Perfiles de demanda (8 760 h)

Los perfiles son **propuestos** y siguen los rasgos que pide el enunciado. Se generan en
`herramientas/generar_entradas.py` (figura: `docs/perfiles_demanda.png`).

| Microrred | Escala | Rasgos |
|---|---|---|
| Industrial | Pico 179 kW · 1 328 MWh/año · 91 % crítica | Planta con 3 turnos (24/6): 140–150 kW crítica todo el día; domingo al 60 % (mantenimiento y cadena de frío). La no crítica es la climatización administrativa de lunes a viernes de 7 a 17 h. |
| Residencial | Pico 82 kW · 324 MWh/año · 38 % crítica | Conjunto de unos 60 apartamentos. La crítica son ascensores, bombeo, zonas comunes y neveras. La no crítica es aire acondicionado y electrodomésticos, con pico entre las 18 y las 22 h (≈60 kW) y uso diurno bajo, algo mayor el fin de semana. |
| Comercial | Pico 128 kW · 459 MWh/año · 45 % crítica | Oficinas y comercio de lunes a viernes de 8 a 18 h, sábado de 8 a 13 h y domingo cerrado. La crítica son servidores, seguridad y refrigeración; la no crítica, climatización y equipos. |

**Efecto del clima de Barranquilla:** la carga de climatización cambia un 3 % por cada °C de diferencia
con 28 °C, usando la temperatura horaria de NASA POWER. Es un supuesto.

**Coherencia de escala** (pedida por el profesor), con P = pico de cada microrred [Supuesto]:
- Cap_PV_max = 2·P
- Cap_WT_max = P
- Cap_BSS_max = 4 h·P
- P_EG_max = 1,5·P
- Presupuesto = 20 M COP por kW pico, el mismo que en la tarea anterior: 1 400 M COP para 70 kW.

## 5. Degradación de la batería (extensión del Grupo 4)

| Parámetro | Valor | Tipo | Fuente y justificación |
|---|---|---|---|
| Química | LFP (LiFePO4) | [Supuesto] | Es la química dominante en almacenamiento estacionario por su vida en ciclos y su estabilidad térmica, algo importante en el clima de Barranquilla. |
| N_ref a DoD_ref | 6 000 ciclos a 80 % DoD | [Dato] | Hojas de datos de baterías LFP comerciales: más de 6 000 ciclos a 80 % DoD (25 °C, 0,5C) en EPEVER y Rolls S48-100LFP. |
| k_wohler | 1,25 | [Calculado] | Curva N(DoD) = N_ref·(DoD_ref/DoD)^k. Las fuentes de la industria muestran que pasar de 80 % a 50 % de DoD multiplica los ciclos por 1,7–2,0: 4 000–6 000 frente a 8 000–10 000 (Great Power, 2026), y 2 500 frente a 5 000 (Victron). Con k = 1,25 sale 1,6^1,25 = 1,80. Comprobación: a 100 % de DoD da 4 520 ciclos, coherente con los más de 3 500 que garantiza Rolls a 100 %. |
| DoD (gen) | entre 0,5 y 0,9 | [Supuesto] | Rango típico de operación de LFP. El algoritmo escoge el valor. |
| L_cal_ref | 15 años a 25 °C | [Supuesto] | Vida calendario típica que declaran los fabricantes de LFP estacionarias (por ejemplo, BSL: más de 15 años con ciclado diario). |
| Efecto de la temperatura | la vida se reduce a la mitad por cada +10 °C | [Supuesto] | Regla de Arrhenius de uso común. La temperatura es uno de los factores principales de degradación de las LFP (Energy-Storage.news). Con T = 28,0 °C (media de NASA POWER 2025 en Barranquilla), la vida calendario baja a 12,2 años. |
| L_min | 10 años | [Supuesto] | Garantía típica de un sistema de baterías (BESS). |
| C_BSS_rep | 2,7 M COP/kWh | [Supuesto] | Igual al costo de inversión de la tarea anterior; es un supuesto conservador. |

## 6. Costos, clima y recursos (heredados de la tarea anterior)

- **Costos de inversión y de operación y mantenimiento** (PV 4,0 M COP/kW, eólica 9,9 M COP/kW, batería 2,7 M COP/kWh): son los mismos de la tarea, ya justificados para Barranquilla. Incluyen protección contra corrosión costera, cimentación en arena, técnicos eólicos que vienen del interior y climatización de la batería.
- **Clima:** NASA POWER, Barranquilla, 2025 (año no bisiesto), datos horarios: ALLSKY_SFC_SW_DWN, T2M y WS50M. El modelo de PV con NOCT y γ = −0,4 %/°C captura la penalización por la alta temperatura, que es la razón por la que se asignó esta ubicación.

---

## Referencias

1. UPME (2025). *Factores de emisión del Sistema Interconectado Nacional – SIN 2024*. https://docs.upme.gov.co/SIMEC/Cambio-Climatico/Documents/Calculo-FE-del-SIN/Factores_de_emision_SIN_2024.pdf
2. UPME. *Soporte del cálculo del factor de emisión 2024*. https://docs.upme.gov.co/Normatividad/Soporte_calculo_Factor_de_Emision_2024.pdf
3. IPCC (2014). *Climate Change 2014: Mitigation*, WGIII AR5, Annex III, Tabla A.III.2. https://www.ipcc.ch/site/assets/uploads/2018/02/ipcc_wg3_ar5_annex-iii.pdf
4. Zajicek, L. et al. (2023). Energy efficiency and environmental impacts of horizontal small wind turbines in Austria. *Sustainable Energy Technologies and Assessments*, 59, 103411. https://tethys.pnnl.gov/publications/energy-efficiency-environmental-impacts-horizontal-small-wind-turbines-austria
5. Peters, J. F. et al. (2017). The environmental impact of Li-Ion batteries and the role of key parameters – A review. *Renewable and Sustainable Energy Reviews*, 67, 491–506. doi:10.1016/j.rser.2016.08.039
6. Jasper, F. B. et al. (2022). Life cycle assessment (LCA) of a battery home storage system based on primary data. KIT. https://publikationen.bibliothek.kit.edu/1000148250/149191979
7. El Tiempo (2026). Parques solares generaron el 7,17 % de la energía en diciembre de 2025 (datos XM). https://www.eltiempo.com/economia/sectores/parques-solares-generaron-el-7-17-de-la-energia-electrica-consumida-en-colombia-durante-diciembre-de-3525475
8. Portafolio (2025). Informe XM sobre la exigencia al parque de generación en los periodos de punta. https://www.portafolio.co/energia/solo-el-17-5-de-la-capacidad-esperada-de-energia-ha-entrado-al-sistema-en-2025-634391
9. Noticias RCN (26-oct-2026). Tarifa de Air-e sube a $936/kWh. https://www.noticiasrcn.com/economia/tarifa-de-energia-de-air-e-aumenta-a-936-por-kilovatio-en-barranquilla-desde-cuando-1075419
10. La República (24-abr-2026). Sobretasa de $8/kWh a estratos 4, 5 y 6; el estrato 4 paga el CU. https://www.larepublica.co/economia/los-estratos-4-5-y-6-tendran-un-recibo-de-energia-mas-caro-por-una-nueva-sobretasa-4378441
11. Ley 1430 de 2010, art. 2, y Decreto 2860 de 2013: exención de la contribución para usuarios industriales. Superservicios, Concepto 234 de 2025. https://gestornormativo.creg.gov.co/gestor/entorno/docs/concepto_superservicios_0000234_2025.htm
12. Blu Radio (2026). SAIDI de Air-e 2025 = 38,21 h y SAIFI = 29,96. https://www.bluradio.com/regiones/caribe/cuantas-horas-en-promedio-se-fue-la-luz-en-atlantico-magdalena-y-la-guajira-en-2025-rs15
13. EPEVER, hoja de datos LFP 25,6 V: más de 6 000 ciclos a 80 % DoD. https://www.epever.com/wp-content/uploads/2023/10/LFP3.07KWH25.6V-P65L3-EN.pdf
14. Rolls S48-100LFP: más de 6 000 ciclos a 80 % DoD y más de 3 500 a 100 % DoD. https://www.solar-electric.com/lib/wind-sun/Rolls_S48-100LFP_STACK-LV.pdf
15. Victron Energy, Lithium NG: 2 500 ciclos a 80 % DoD y 5 000 a 50 % DoD. https://www.victronenergy.com/media/pg/Lithium_NG_battery_51%2C2_V/en/technical-data.html
16. Great Power (2026). *Understanding Battery Cycle Life*. https://www.greatpower.net/en/news/635.html
17. Energy-Storage.news. *The degradation of LFP cells in BESS*. https://www.energy-storage.news/the-degradation-of-lfp-cells-in-bess/
18. NASA POWER, Hourly API, Barranquilla (2025).
