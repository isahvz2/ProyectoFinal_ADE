"""
Genera las entradas de las tres microrredes del Grupo 4 (Barranquilla):
    entradas_industrial/   entradas_residencial/   entradas_comercial/
cada una con clima.csv (NASA POWER 2025, igual para las tres), perfiles.csv (8760 h) y parametros.csv.

Los perfiles son PROPUESTOS (no medidos) y se justifican en docs/fuentes_y_supuestos.md.
Uso:  python herramientas/generar_entradas.py
"""
from pathlib import Path
import shutil

import numpy as np
import pandas as pd

RAIZ = Path(__file__).resolve().parent.parent
CLIMA = RAIZ / "herramientas" / "clima_barranquilla_2025.csv"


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
    ("Horizonte", "tasa_anual", 0.12, "-", "Tasa de descuento anual i_a (se convierte a horaria)"),
    ("Inversion", "C_PV", 4000000, "COP/kW", "Costo del kW PV instalado en Barranquilla"),
    ("Inversion", "C_WT", 9900000, "COP/kW", "Costo del kW eólico instalado en Barranquilla"),
    ("Inversion", "C_BSS", 2700000, "COP/kWh", "Costo del kWh de batería LFP instalado (climatizada)"),
    ("Operacion", "Com_PV", 25, "COP/kWh", "O&M variable PV"),
    ("Operacion", "Com_WT", 55, "COP/kWh", "O&M variable WT"),
    ("Operacion", "Com_BSS_ch", 35, "COP/kWh", "O&M variable BSS en carga"),
    ("Operacion", "Com_BSS_dis", 35, "COP/kWh", "O&M variable BSS en descarga"),
    ("PV", "G_STC", 1000, "W/m2", "Irradiancia en condiciones estándar"),
    ("PV", "gamma", -0.004, "1/C", "Coeficiente de temperatura (−0.40 %/°C)"),
    ("PV", "NOCT", 45, "C", "Temperatura nominal de operación de la celda"),
    ("PV", "eta_PE_PV", 0.96, "-", "Eficiencia del inversor PV"),
    ("WT", "v_ci", 2.5, "m/s", "Velocidad de arranque"),
    ("WT", "v_r", 11, "m/s", "Velocidad nominal"),
    ("WT", "v_co", 25, "m/s", "Velocidad de corte"),
    ("WT", "eta_PE_WT", 0.95, "-", "Eficiencia del convertidor WT"),
    ("BSS", "eta_PE_BSS", 0.95, "-", "Eficiencia de la BSS (igual en carga y descarga)"),
    ("BSS", "c_rate_ch", 1, "1/h", "Potencia máxima de carga = c_rate_ch x Cap_BSS"),
    ("BSS", "c_rate_dis", 0.7, "1/h", "Potencia máxima de descarga = c_rate_dis x Cap_BSS"),
    ("BSS", "SOC_max", 1, "-", "Estado de carga máximo"),
    ("BSS", "SOC_0", 0.5, "-", "Estado de carga inicial (hora 0 del año)"),
    ("Degradacion", "degradacion", "si", "-", "si: modelo con degradación (extensión Grupo 4); no: modelo base"),
    ("Degradacion", "DoD_min", 0.5, "-", "Cota inferior de la profundidad de descarga (gen DoD)"),
    ("Degradacion", "DoD_max", 0.9, "-", "Cota superior de la profundidad de descarga (gen DoD)"),
    ("Degradacion", "DoD_base", 0.8, "-", "DoD fija del modelo base (SOC_min = 0.2) cuando degradacion = no"),
    ("Degradacion", "N_ref", 6000, "ciclos", "Ciclos equivalentes de vida a DoD_ref (LFP, fin de vida 80 % SOH)"),
    ("Degradacion", "DoD_ref", 0.8, "-", "DoD a la que se especifica N_ref"),
    ("Degradacion", "k_wohler", 1.25, "-", "Exponente de la curva de Wöhler N(DoD) = N_ref (DoD_ref/DoD)^k"),
    ("Degradacion", "C_BSS_rep", 2700000, "COP/kWh", "Costo de reposición del kWh de batería"),
    ("Degradacion", "L_min", 10, "años", "Vida útil mínima exigida a la batería (garantía)"),
    ("Degradacion", "L_cal_ref", 15, "años", "Vida calendario a 25 °C"),
    ("Degradacion", "T_ref_bss", 25, "C", "Temperatura de referencia del envejecimiento calendario"),
    ("Degradacion", "T_bss", 28, "C", "Temperatura media de operación (media anual Barranquilla, NASA POWER)"),
    ("Emisiones", "EF_PV", 0.041, "kg CO2e/kWh", "Factor de ciclo de vida PV en techo (IPCC AR5, mediana)"),
    ("Emisiones", "EF_WT", 0.040, "kg CO2e/kWh", "Ciclo de vida eólica de pequeña escala (entre IPCC 11 g y SWT 62 g)"),
    ("Emisiones", "EF_BSS", 0.023, "kg CO2e/kWh", "110 kg CO2e/kWh_cap (Peters 2017) / (6000 ciclos x 0.8 DoD)"),
    ("Red", "venta", "si", "-", "Grupo 4: con venta. -P_EG_max <= P_EG <= P_EG_max"),
    ("Red", "xnc_con_red", "si", "-", "si: con red disponible la carga no crítica siempre se atiende"),
    ("NSGA-II", "pob", 100, "-", "Tamaño de la población (sintonización: 100 y 200)"),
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
    "industrial": dict(fn=industrial, P=180, C_EG=944, C_ENS=3500, fallas=(1, 1, 3, 41),
                       tarifa="CU Air-e 936 + sobretasa 8 COP/kWh; exento de contribución (Ley 1430/2010)",
                       desc="Planta por turnos, alimentador industrial dedicado (Vía 40)"),
    "residencial": dict(fn=residencial, P=80, C_EG=944, C_ENS=2500, fallas=(3, 1, 2, 42),
                        tarifa="Estrato 4 = CU Air-e 936 + sobretasa 8 COP/kWh",
                        desc="Conjunto residencial de ~60 apartamentos (estratos 3–4)"),
    "comercial": dict(fn=comercial, P=120, C_EG=1131, C_ENS=3500, fallas=(2, 1, 2, 43),
                      tarifa="(CU Air-e 936) x 1.20 de contribución + sobretasa 8 COP/kWh",
                      desc="Edificio comercial y de oficinas (tarifa comercial con contribución)"),
}


def parametros_caso(c):
    P = c["P"]
    filas = list(COMUNES)
    filas[6:6] = [("Inversion", "presupuesto", int(20e6 * P), "COP", f"Presupuesto = 20 M COP por kW pico ({P} kW)")]
    filas += [
        ("Operacion", "C_EG", c["C_EG"], "COP/kWh", c["tarifa"]),
        ("Operacion", "C_ENS", c["C_ENS"], "COP/kWh", "Costo de la demanda no crítica desconectada"),
        ("Cotas", "Cap_PV_max", 2 * P, "kW", "Capacidad PV máxima = 2 x pico"),
        ("Cotas", "Cap_WT_max", P, "kW", "Capacidad eólica máxima = 1 x pico"),
        ("Cotas", "Cap_BSS_max", 4 * P, "kWh", "Capacidad de batería máxima = 4 h x pico"),
        ("Red", "P_EG_max", int(1.5 * P), "kW", "Límite de intercambio con la red = 1.5 x pico"),
    ]
    return pd.DataFrame(filas, columns=["grupo", "parametro", "valor", "unidad", "descripcion"])


def main():
    clima = pd.read_csv(CLIMA)
    fecha = pd.DatetimeIndex(pd.to_datetime(dict(year=clima.YEAR, month=clima.MO, day=clima.DY, hour=clima.HR)))
    T = clima.T2M.values
    ef = factor_red(fecha)
    for nombre, c in CASOS.items():
        d = RAIZ / f"entradas_{nombre}"
        d.mkdir(exist_ok=True)
        shutil.copy(CLIMA, d / "clima.csv")
        D_C, D_NC = c["fn"](fecha, T)
        A = fallas(fecha, *c["fallas"])
        pd.DataFrame(dict(MO=clima.MO, DY=clima.DY, HR=clima.HR, D_C_kW=D_C, D_NC_kW=D_NC,
                          A=A.astype(int), EF_red_kgkWh=ef)).to_csv(d / "perfiles.csv", index=False)
        parametros_caso(c).to_csv(d / "parametros.csv", index=False)
        tot = D_C + D_NC
        print(f"{nombre:12s} pico {tot.max():6.1f} kW | energía {tot.sum()/1e3:7.1f} MWh/año | "
              f"crítica {D_C.sum()/tot.sum():5.1%} | horas sin red {int((A == 0).sum())}")


if __name__ == "__main__":
    main()
