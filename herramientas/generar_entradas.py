"""
Genera las entradas de las tres microrredes del Grupo 4 (Barranquilla):
    entradas_industrial/   entradas_residencial/   entradas_comercial/
cada una con clima.csv (NASA POWER 2025, igual para las tres), perfiles.csv (8760 h) y parametros.csv.

Demanda total: series horarias REALES de XM 2025 (API de datos), escaladas a la potencia pico de cada
microrred: D_t = P_pico * xm_t / max(xm). Residencial = demanda regulada de Air-e (agente CSIC);
comercial = CIIU "Comercio al por mayor y al por menor"; industrial = CIIU "Industrias manufactureras".
La fracción crítica de cada hora se toma de la caracterización de cargas de cada edificio (funciones abajo).
Uso:  python herramientas/generar_entradas.py
"""
from pathlib import Path
import shutil

import numpy as np
import pandas as pd

RAIZ = Path(__file__).resolve().parent.parent
CLIMA = RAIZ / "herramientas" / "clima_barranquilla_2025.csv"
DEMANDA_XM = RAIZ / "herramientas" / "demanda_xm_2025.csv"


# ---------------------------------------------------------------------------- factor de emisión de la red
def factor_red(fecha, ef_medio=0.220):
    """
    Perfil horario EF_t^red [kg CO2e/kWh] con media anual = 0.220 (UPME, factor del SIN 2024).
    Forma: más térmica en verano seco (dic–abr) y en la punta nocturna (18–22 h);
    menos al mediodía (más hidráulica y solar despachada).
    """
    mes = np.array([1.20, 1.25, 1.25, 1.10, 0.90, 0.85, 0.90, 0.95, 0.95, 0.85, 0.85, 1.00])
    hora = np.array([0.95] * 6 + [1.00] * 4 + [0.88] * 6 + [1.00] * 2 + [1.20] * 4 + [1.05] * 2)
    ef = mes[fecha.month - 1] * hora[fecha.hour]
    return np.round(ef * ef_medio / ef.mean(), 4)


# ---------------------------------------------------------------------------- fallas de la red
def fallas(fecha, por_mes, dur_min, dur_max, semilla):
    """Fallas aleatorias reproducibles: 'por_mes' eventos al mes de dur_min a dur_max horas."""
    rng = np.random.default_rng(semilla)
    A = np.ones(len(fecha))
    for m in range(1, 13):
        dias = np.unique(fecha.day[fecha.month == m])
        for d in rng.choice(dias, por_mes, replace=False):
            dur = int(rng.integers(dur_min, dur_max + 1))
            ini = int(rng.integers(0, 24 - dur + 1))
            A[(fecha.month == m) & (fecha.day == d) & (fecha.hour >= ini) & (fecha.hour < ini + dur)] = 0
    return A


def factor_temperatura(T, T_ref=28.0, sens=0.03):
    """Aire acondicionado: +3 % de la carga de climatización por cada °C sobre 28 °C (y −3 % por debajo)."""
    return np.clip(1 + sens * (T - T_ref), 0.8, 1.25)


# ---------------------------------------------------------------------------- perfiles de demanda
def industrial(fecha, T):
    """Planta de manufactura por turnos (3 turnos, 24/6). Pico ≈ 180 kW. Casi todo crítico."""
    h, dow = fecha.hour.values, fecha.dayofweek.values
    domingo = dow == 6
    D_C = np.where((h >= 6) & (h < 22), 150.0, 140.0)          # dos turnos diurnos algo más cargados
    D_C = np.where(domingo, 0.6 * D_C, D_C)                    # domingo: mantenimiento y cadena de frío
    admin = (dow < 5) & (h >= 7) & (h < 17)
    D_NC = np.where(admin, 25.0, 8.0) * factor_temperatura(T)  # oficinas, climatización administrativa
    return np.round(D_C, 2), np.round(D_NC, 2)


def residencial(fecha, T):
    """Conjunto de ~60 apartamentos. Pico nocturno 18–22 h ≈ 80 kW."""
    h, dow = fecha.hour.values, fecha.dayofweek.values
    finde = dow >= 5
    # crítica: ascensores, bombeo de agua, iluminación de zonas comunes, neveras, portería
    D_C = np.full(len(h), 12.0)
    D_C[(h >= 18) & (h < 23)] = 20.0
    D_C[(h >= 6) & (h < 8)] = 16.0
    # no crítica: aires acondicionados, cocina eléctrica, lavado, entretenimiento
    nc = np.array([22, 20, 20, 18, 18, 16, 14, 10, 8, 8, 8, 9, 10, 10, 10, 10, 12, 20,
                   45, 58, 60, 55, 42, 30], float)
    D_NC = nc[h] + np.where(finde & (h >= 9) & (h < 18), 10.0, 0.0)
    D_NC = D_NC * factor_temperatura(T)
    return np.round(D_C, 2), np.round(D_NC, 2)


def comercial(fecha, T):
    """Edificio comercial / oficinas. L–V 8–18 h, sábado medio día, domingo cerrado. Pico ≈ 120 kW."""
    h, dow = fecha.hour.values, fecha.dayofweek.values
    lab = (dow < 5) & (h >= 8) & (h < 18)
    rampa = (dow < 5) & ((h == 7) | (h == 18))
    sab = (dow == 5) & (h >= 8) & (h < 13)
    # crítica: servidores, iluminación de emergencia, seguridad, refrigeración de alimentos
    D_C = np.full(len(h), 15.0)
    D_C[lab] = 40.0; D_C[rampa] = 28.0; D_C[sab] = 28.0
    # no crítica: climatización y equipos de oficina
    D_NC = np.full(len(h), 3.0)
    D_NC[lab] = 75.0; D_NC[rampa] = 40.0; D_NC[sab] = 40.0
    D_NC = D_NC * np.where(D_NC > 3, factor_temperatura(T), 1.0)
    return np.round(D_C, 2), np.round(D_NC, 2)


# ---------------------------------------------------------------------------- parámetros
COMUNES = [
    # grupo, parametro, valor, unidad, descripcion
    ("Horizonte", "modo", "anual", "-", "anual (8760 h). El proyecto final no permite días típicos"),
    ("Horizonte", "dt", 1, "h", "Paso de tiempo"),
    ("Horizonte", "tasa_anual", 0.09, "-", "Tasa social de descuento DNP, Resolución 1092 de 2022 (9 % efectiva anual)"),
    ("Inversion", "C_PV", 3871000, "COP/kW", "Superservicios (ago-2026), Canasta de Costos de Generación: CAPEX mediano solar 3871 M COP/MW"),
    ("Inversion", "C_WT", 22970000, "COP/kW", "NREL Cost of Wind Energy Review 2023: turbina comercial (100 kW) 6327 USD/kW x tasa DIAN 3630.89"),
    ("Inversion", "C_BSS", 1645000, "COP/kWh", "NREL ATB 2024, BESS comercial de 2 h (Moderado): 453 USD/kWh x tasa DIAN 3630.89"),
    ("Operacion", "Com_PV", 30, "COP/kWh", "NREL: O&M fijo = 1.2 % del CAPEX/año = 46 450 COP/kW-año / 1538 kWh/kW-año (Barranquilla)"),
    ("Operacion", "Com_WT", 50, "COP/kWh", "NREL Cost of Wind Energy Review 2023: OpEx 39 USD/kW-año / 2846 kWh/kW-año x tasa DIAN"),
    ("Operacion", "Com_BSS_ch", 70, "COP/kWh", "NREL ATB 2024 BESS comercial: O&M fijo 2.5 % CAPEX/año, ~1 ciclo/día a DoD 0.8; mitad en carga"),
    ("Operacion", "Com_BSS_dis", 70, "COP/kWh", "NREL ATB 2024 BESS comercial: O&M fijo 2.5 % CAPEX/año, ~1 ciclo/día a DoD 0.8; mitad en descarga"),
    ("PV", "G_STC", 1000, "W/m2", "Irradiancia en condiciones estándar"),
    ("PV", "gamma", -0.0029, "1/C", "Jinko Tiger Neo JKM580N-72HL4-V, ficha técnica: -0.29 %/°C"),
    ("PV", "NOCT", 45, "C", "Jinko JKM580N-72HL4-V, ficha técnica: NOCT 45 ± 2 °C"),
    ("PV", "eta_PE_PV", 0.846, "-", "Huawei SUN2000-100KTL-M2: eficiencia europea 98.4 % x (1 - 14 % pérdidas del sistema, NREL PVWatts) = 0.846"),
    ("WT", "v_ci", 3.0, "m/s", "TUGE150, especificación técnica v1.2: arranque 3-4 m/s (la curva produce desde 4 m/s)"),
    ("WT", "v_r", 12, "m/s", "TUGE150: velocidad nominal 12 m/s"),
    ("WT", "v_co", 25, "m/s", "TUGE150: velocidad de corte 25 m/s"),
    ("WT", "eta_PE_WT", 1.0, "-", "TUGE150: curva de potencia eléctrica del fabricante y conexión directa a red (sin convertidor)"),
    ("BSS", "eta_PE_BSS", 0.922, "-", "NREL ATB 2024 BESS comercial: eficiencia ida y vuelta 85 % -> raíz = 0.922 por sentido"),
    ("BSS", "c_rate_ch", 0.5, "1/h", "BSLBATT ESS-GRID HV PACK: corriente nominal 68 A / 135 Ah = 0.5C"),
    ("BSS", "c_rate_dis", 0.5, "1/h", "BSLBATT ESS-GRID HV PACK: corriente nominal 68 A / 135 Ah = 0.5C"),
    ("BSS", "SOC_max", 1, "-", "Estado de carga máximo"),
    ("BSS", "SOC_0", 0.5, "-", "Estado de carga inicial (hora 0 del año)"),
    ("Degradacion", "degradacion", "si", "-", "si: modelo con degradación (extensión Grupo 4); no: modelo base"),
    ("Degradacion", "DoD_min", 0.5, "-", "Cota inferior de la profundidad de descarga (gen DoD)"),
    ("Degradacion", "DoD_max", 0.8, "-", "BSLBATT ESS-GRID HV PACK, ficha: vida garantizada a 80 % DoD (6000 ciclos)"),
    ("Degradacion", "DoD_base", 0.8, "-", "Modelo base: DoD de la ficha BSLBATT HV PACK (80 %, SOC_min = 0.2)"),
    ("Degradacion", "N_ref", 6000, "ciclos", "BSLBATT ESS-GRID HV PACK, ficha: 6000 ciclos a 80 % DoD"),
    ("Degradacion", "DoD_ref", 0.8, "-", "DoD a la que BSLBATT especifica N_ref"),
    ("Degradacion", "k_wohler", 1.47, "-", "Victron Lithium NG (LFP): 2500 ciclos a 80 % y 5000 a 50 % -> k = ln2/ln1.6"),
    ("Degradacion", "C_BSS_rep", 1645000, "COP/kWh", "Igual a C_BSS (NREL ATB 2024)"),
    ("Degradacion", "L_min", 10, "años", "BSLBATT ESS-GRID HV PACK, ficha: garantía de 10 años"),
    ("Degradacion", "L_cal_ref", 15, "años", "BSLBATT ESS-GRID HV PACK, ficha: vida útil > 15 años"),
    ("Degradacion", "T_ref_bss", 25, "C", "Temperatura de referencia del envejecimiento calendario"),
    ("Degradacion", "T_bss", 28, "C", "Temperatura media de operación (media anual Barranquilla, NASA POWER)"),
    ("Emisiones", "EF_PV", 0.041, "kg CO2e/kWh", "Factor de ciclo de vida PV en techo (IPCC AR5, mediana)"),
    ("Emisiones", "EF_WT", 0.040, "kg CO2e/kWh", "Ciclo de vida eólica de pequeña escala (entre IPCC 11 g y SWT 62 g)"),
    ("Emisiones", "EF_BSS", 0.0229, "kg CO2e/kWh", "110 kg CO2e/kWh_cap (Peters 2017) / (6000 ciclos x 0.8 DoD, BSLBATT HV PACK)"),
    ("Red", "venta", "si", "-", "Grupo 4: con venta. -P_EG_max <= P_EG <= P_EG_max"),
    ("Red", "xnc_con_red", "si", "-", "si: con red disponible la carga no crítica siempre se atiende"),
    ("NSGA-II", "pob", 100, "-", "Tamaño de la población (indicación del docente: 100 y 200)"),
    ("NSGA-II", "sbx_eta", 15, "-", "Índice de distribución del cruce SBX"),
    ("NSGA-II", "sbx_prob", 0.9, "-", "Probabilidad de cruce por pareja"),
    ("NSGA-II", "pm_eta", 20, "-", "Índice de distribución de la mutación polinomial"),
    ("NSGA-II", "pm_prob_cap", 0.25, "-", "Probabilidad de mutar cada gen de diseño (PV, WT, BSS, DoD)"),
    ("NSGA-II", "pm_prob_var", "", "-", "Prob. de mutar cada potencia normalizada (vacío = 1/(2T))"),
    ("NSGA-II", "bf_prob_var", "", "-", "Prob. de invertir cada gen binario (vacío = 1/(3T))"),
    ("NSGA-II", "p_xnc_inicial", 0.9, "-", "Prob. inicial de que la carga no crítica esté conectada"),
    ("NSGA-II", "semilla_nsga", 1, "-", "Semilla del algoritmo"),
    ("HV", "gen_max", 3000, "-", "Número de generaciones de la corrida"),
    ("HV", "hv_cada", 10, "-", "Captura del frente cada n generaciones"),
    ("HV", "hv_ref_f1", 1.1, "-", "Punto de referencia del HV (f1 normalizado)"),
    ("HV", "hv_ref_f2", 1.1, "-", "Punto de referencia del HV (f2 normalizado)"),
    ("HV", "ventana_aplanamiento", 300, "-", "Se analizan las últimas n generaciones"),
    ("HV", "umbral_aplanamiento", 1, "%", "Crecimiento acumulado máximo del HV en la ventana"),
]

# Escala de cada microrred: pico de demanda P [kW]. Cotas y presupuesto proporcionales a P.
CASOS = {
    "industrial": dict(fn=industrial, serie_xm="industrial_kWh", P=180, C_EG=894.52, C_ENS=1881, fallas=(1, 1, 3, 41),
                       tarifa="Air-e nov-2026: CU Nivel 2 = 894.52 COP/kWh; industrial exento de contribución (Ley 1430/2010)",
                       desc="Planta por turnos, alimentador industrial dedicado (Vía 40)"),
    "residencial": dict(fn=residencial, serie_xm="residencial_kWh", P=80, C_EG=1012.63, C_ENS=1881, fallas=(3, 1, 2, 42),
                        tarifa="Air-e nov-2026: estrato 4 = CU pleno Nivel 1 (activos del OR) = 1012.63 COP/kWh",
                        desc="Conjunto residencial de ~60 apartamentos (estratos 3–4)"),
    "comercial": dict(fn=comercial, serie_xm="comercial_kWh", P=120, C_EG=1215.16, C_ENS=1881, fallas=(2, 1, 2, 43),
                      tarifa="Air-e nov-2026: CU Nivel 1 x 1.20 (contribución 20 % comercial) = 1215.16 COP/kWh",
                      desc="Edificio comercial y de oficinas (tarifa comercial con contribución)"),
}


# Rendimientos específicos del año 2025 en Barranquilla (NASA POWER), con los equipos elegidos
Y_PV = 1538.0     # kWh/kW-año: Jinko JKM580N (gamma -0.29 %/°C, NOCT 45 °C), eta_PE_PV 0.846
Y_WT = 3545.0     # kWh/kW-año: curva de potencia TUGE150 con viento NASA a 50 m (= altura de torre), viento a 50 m, eta_PE_WT 0.95
FVP_15 = (1 - 1.09 ** -15) / 0.09   # valor presente de 15 años (vida útil BSLBATT HV PACK) a la tasa DNP 9 %


def parametros_caso(c, E, P_pico):
    """E: energía anual [kWh]; P_pico: demanda pico [kW]. Cotas y presupuesto calculados, no supuestos."""
    filas = list(COMUNES)
    factura = E * c["C_EG"]
    filas[6:6] = [("Inversion", "presupuesto", int(round(FVP_15 * factura, -6)), "COP",
                   f"Valor presente (9 %, 15 años) de la factura anual a la red ({factura/1e6:.0f} M COP/año)")]
    filas += [
        ("Operacion", "C_EG", c["C_EG"], "COP/kWh", c["tarifa"]),
        ("Operacion", "C_ENS", c["C_ENS"], "COP/kWh", "CRO estrato 4 UPME, junio 2026 (CREG, doc. 0901-377 de 2026)"),
        ("Cotas", "Cap_PV_max", int(min(round(E / Y_PV), 1000)), "kW", "PV que produce el 100 % de la energía anual (máx. 1 MW, AGPE menor escala, CREG 174/2021)"),
        ("Cotas", "Cap_WT_max", int(min(round(E / Y_WT), 1000)), "kW", "Eólica que produce el 100 % de la energía anual (máx. 1 MW)"),
        ("Cotas", "Cap_BSS_max", int(round(E / 365)), "kWh", "Energía de un día promedio (la BSS hace como máximo ~1 ciclo diario, NREL ATB)"),
        ("Red", "P_EG_max", int(np.ceil(P_pico)), "kW", "Capacidad de la conexión existente = demanda pico (redondeada hacia arriba)"),
    ]
    return pd.DataFrame(filas, columns=["grupo", "parametro", "valor", "unidad", "descripcion"])


CURVA_TUGE150 = [0, 0, 0, 0, 3, 16, 24.9, 51.3, 80.5, 109.7, 124.8, 139.8, 148.1, 154.8, 152.2,
                 151.2, 150.9, 151.1, 150.8, 150.4, 150.1, 149.9, 149.9, 150.1, 150.1, 150.1]


def main():
    clima = pd.read_csv(CLIMA)
    fecha = pd.DatetimeIndex(pd.to_datetime(dict(year=clima.YEAR, month=clima.MO, day=clima.DY, hour=clima.HR)))
    T = clima.T2M.values
    ef = factor_red(fecha)
    for nombre, c in CASOS.items():
        d = RAIZ / f"entradas_{nombre}"
        d.mkdir(exist_ok=True)
        shutil.copy(CLIMA, d / "clima.csv")
        # Curva de potencia TUGE150 (especificación técnica v1.2, condiciones estándar 1.225 kg/m3)
        pd.DataFrame(dict(v_ms=list(range(26)), P_kW=CURVA_TUGE150, P_nom_kW=150)).to_csv(d / "curva_wt.csv", index=False)
        D_C0, D_NC0 = c["fn"](fecha, T)                    # caracterización de cargas: fracción crítica por hora
        frac_C = D_C0 / (D_C0 + D_NC0)
        xm = pd.read_csv(DEMANDA_XM)[c["serie_xm"]].values
        total = c["P"] * xm / xm.max()                     # forma real XM, escalada a la potencia pico
        D_C = np.round(total * frac_C, 2)
        D_NC = np.round(total - D_C, 2)
        A = fallas(fecha, *c["fallas"])
        pd.DataFrame(dict(MO=clima.MO, DY=clima.DY, HR=clima.HR, D_C_kW=D_C, D_NC_kW=D_NC,
                          A=A.astype(int), EF_red_kgkWh=ef)).to_csv(d / "perfiles.csv", index=False)
        tot = D_C + D_NC
        parametros_caso(c, tot.sum(), tot.max()).to_csv(d / "parametros.csv", index=False)
        print(f"{nombre:12s} pico {tot.max():6.1f} kW | energía {tot.sum()/1e3:7.1f} MWh/año | "
              f"crítica {D_C.sum()/tot.sum():5.1%} | horas sin red {int((A == 0).sum())}")


if __name__ == "__main__":
    main()
