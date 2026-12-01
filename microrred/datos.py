"""
Preparación de los datos de entrada que dependen del tiempo t.

Nada de lo que se calcula aquí depende de las variables de decisión, por eso se
precalcula una sola vez antes de optimizar:
  - eficiencias η_t^G, η_t^T (PV) y η_t^v (WT) a partir de las series de NASA POWER
  - perfiles de demanda crítica P_t^D,C y no crítica P_t^D,NC
  - perfil de disponibilidad de la red A_t (fallas)
  - perfil horario del factor de emisión de la red EF_t^red [kg CO2e/kWh]  (NUEVO, proyecto final)
  - selección de días representativos, pesos y factores de descuento
"""
from dataclasses import dataclass
import io
from pathlib import Path

import numpy as np
import pandas as pd

DIAS_MES = np.array([31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31])


@dataclass
class Serie:
    """Series horarias del horizonte que se va a optimizar (T horas)."""
    T: int
    hora_anio: np.ndarray   # índice t dentro del año (0..8759), para el descuento
    peso: np.ndarray        # nº de días que representa cada hora (1 en modo anual)
    reinicio: np.ndarray    # True en las horas donde el SOC vuelve a E_0
    eta_G: np.ndarray
    eta_T: np.ndarray
    eta_v: np.ndarray
    D_C: np.ndarray         # [kW]
    D_NC: np.ndarray        # [kW]
    A: np.ndarray           # 1 red disponible, 0 falla
    EF_red: np.ndarray      # factor de emisión horario de la red [kg CO2e/kWh]
    T_amb: np.ndarray       # temperatura ambiente [°C]
    descuento: np.ndarray   # 1/(1+i_h)^t
    fecha: pd.DatetimeIndex


# ---------------------------------------------------------------------------- clima
def cargar_clima(ruta):
    """Lee el CSV de NASA POWER tal como se descarga (ignora el encabezado -BEGIN HEADER-)."""
    lineas = Path(ruta).read_text(encoding="utf-8", errors="ignore").splitlines()
    ini = next(i for i, l in enumerate(lineas) if l.strip().upper().startswith("YEAR"))
    df = pd.read_csv(io.StringIO("\n".join(lineas[ini:])))
    df = df.rename(columns={"ALLSKY_SFC_SW_DWN": "G", "T2M": "T_amb", "WS50M": "v"})
    df = df[~((df.MO == 2) & (df.DY == 29))].reset_index(drop=True)   # año bisiesto -> se quita el 29-feb
    df["fecha"] = pd.to_datetime(dict(year=df.YEAR, month=df.MO, day=df.DY, hour=df.HR))
    if len(df) != 8760:
        raise ValueError(f"clima.csv debe tener 8760 horas (tiene {len(df)})")
    if (df[["G", "T_amb", "v"]] <= -999).any().any():
        raise ValueError("clima.csv tiene datos faltantes (-999)")
    df["G"] = df["G"].clip(lower=0)
    return df[["fecha", "G", "T_amb", "v"]]


def cargar_perfiles(ruta):
    """D_C [kW], D_NC [kW], A (1 red disponible, 0 falla) y EF_red [kg CO2e/kWh], 8760 h en orden MO, DY, HR."""
    df = pd.read_csv(ruta)
    if len(df) != 8760:
        raise ValueError(f"perfiles.csv debe tener 8760 filas (tiene {len(df)})")
    if not set(df.A.unique()) <= {0, 1}:
        raise ValueError("La columna A de perfiles.csv solo admite 0 y 1")
    if "EF_red_kgkWh" not in df or (df.EF_red_kgkWh < 0).any():
        raise ValueError("perfiles.csv debe tener la columna EF_red_kgkWh (>= 0)")
    return (df.D_C_kW.values.astype(float), df.D_NC_kW.values.astype(float), df.A.values.astype(float),
            df.EF_red_kgkWh.values.astype(float))


def eficiencias_pv(G, T_amb, p):
    eta_G = G / p["G_STC"]
    T_cel = T_amb + (p["NOCT"] - 20.0) / 800.0 * G          # modelo NOCT
    eta_T = 1.0 + p["gamma"] * (T_cel - 25.0)
    return eta_G, eta_T, T_cel


def eficiencia_wt(v, p):
    eta = np.zeros_like(v, dtype=float)
    tramo = (v >= p["v_ci"]) & (v < p["v_r"])
    eta[tramo] = (v[tramo] - p["v_ci"]) / (p["v_r"] - p["v_ci"])
    eta[(v >= p["v_r"]) & (v <= p["v_co"])] = 1.0
    return eta


# ---------------------------------------------------------------------------- días representativos
def dias_representativos(clima):
    """Para cada mes, el día hábil cuyo perfil (G, T, v) está más cerca del perfil medio del mes."""
    df = clima.copy()
    df["mes"], df["dia"], df["hora"] = df.fecha.dt.month, df.fecha.dt.day, df.fecha.dt.hour
    escala = df[["G", "T_amb", "v"]].std()
    elegidos = []
    for m in range(1, 13):
        dm = df[df.mes == m]
        medio = dm.groupby("hora")[["G", "T_amb", "v"]].mean() / escala
        mejor, dist_min = None, np.inf
        for d, dd in dm.groupby("dia"):
            if dd.fecha.iloc[0].dayofweek >= 5:      # solo días hábiles
                continue
            dist = (((dd.set_index("hora")[["G", "T_amb", "v"]] / escala) - medio) ** 2).values.sum()
            if dist < dist_min:
                mejor, dist_min = d, dist
        elegidos.append((m, mejor))
    return elegidos


def trasladar_fallas(fecha, A, elegidos):
    """
    Modo representativo: el patrón horario del primer día con falla de cada mes se copia al día
    representativo de ese mes, para que la falla no se pierda al reducir el horizonte.
    """
    A = A.copy()
    for m, d in elegidos:
        dias_falla = sorted(set(fecha.day[(fecha.month == m) & (A == 0)]))
        idx_rep = np.where((fecha.month == m) & (fecha.day == d))[0]
        if dias_falla:
            idx_f = np.where((fecha.month == m) & (fecha.day == dias_falla[0]))[0]
            A[idx_rep] = A[idx_f]
    return A


# ---------------------------------------------------------------------------- serie final
def construir_serie(p, carpeta):
    carpeta = Path(carpeta)
    clima = cargar_clima(carpeta / "clima.csv")
    fecha = pd.DatetimeIndex(clima.fecha)
    eta_G, eta_T, _ = eficiencias_pv(clima.G.values, clima.T_amb.values, p)
    eta_v = eficiencia_wt(clima.v.values, p)
    curva = carpeta / "curva_wt.csv"                     # curva de potencia del fabricante (opcional)
    if curva.exists():
        c = pd.read_csv(curva)                            # columnas: v_ms, P_kW
        P_nom = float(c.P_kW.max()) if "P_nom_kW" not in c else float(c.P_nom_kW.iloc[0])
        v = clima.v.values
        eta_v = np.interp(v, c.v_ms.values, c.P_kW.values / P_nom, left=0.0, right=0.0)
        eta_v[(v < p["v_ci"]) | (v > p["v_co"])] = 0.0
    D_C, D_NC, A, EF_red = cargar_perfiles(carpeta / "perfiles.csv")
    elegidos = dias_representativos(clima)
    if p["modo"] == "representativo":
        A = trasladar_fallas(fecha, A, elegidos)

    i_h = (1.0 + p["tasa_anual"]) ** (1.0 / 8760.0) - 1.0
    t_anio = np.arange(8760)

    if p["modo"] == "anual":
        idx = t_anio
        peso = np.ones(8760)
        reinicio = np.zeros(8760, bool)
        reinicio[0] = True
    elif p["modo"] == "representativo":
        idx, peso = [], []
        for m, d in elegidos:
            sel = np.where((fecha.month == m) & (fecha.day == d))[0]
            idx.extend(sel)
            peso.extend([DIAS_MES[m - 1]] * 24)
        idx, peso = np.array(idx), np.array(peso, float)
        reinicio = np.zeros(len(idx), bool)
        reinicio[::24] = True                 # cada día típico arranca en E_0
    else:
        raise ValueError("modo debe ser 'anual' o 'representativo'")

    return Serie(
        T=len(idx), hora_anio=t_anio[idx], peso=peso, reinicio=reinicio,
        eta_G=eta_G[idx], eta_T=eta_T[idx], eta_v=eta_v[idx],
        D_C=D_C[idx], D_NC=D_NC[idx], A=A[idx], EF_red=EF_red[idx], T_amb=clima.T_amb.values[idx],
        descuento=1.0 / (1.0 + i_h) ** t_anio[idx], fecha=fecha[idx],
    )
