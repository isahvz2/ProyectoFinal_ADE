"""
Análisis del hipervolumen (HV) por generación, para la sintonización del número de generaciones.

Procedimiento (el mismo para todas las corridas):
  1. Durante la corrida se guarda, cada `hv_cada` generaciones, el frente factible (F = [f1, f2],
     costo [COP] y emisiones [t CO2e/año], ambos a minimizar).
  2. Al terminar, se toman el punto ideal y el nadir del FRENTE FINAL y se fijan.
  3. Todos los frentes guardados se normalizan con esos mismos límites:
         f1_n = (f1 - f1_ideal) / (f1_nadir - f1_ideal)
         f2_n = (f2 - f2_ideal) / (f2_nadir - f2_ideal)
     de modo que en el espacio normalizado 0 es lo mejor y 1 lo peor en ambos ejes.
  4. HV con punto de referencia r = (1.1, 1.1). Área máxima posible: 1.1 x 1.1 = 1.21.
     hypervolume_norm_01 = HV / 1.21  (vale 1 solo si una solución es ideal en ambos objetivos).
  5. delta_hv = cambio de hypervolume_norm_01 entre capturas; delta_hv_percent = cambio relativo [%].
  6. Aplanamiento: el HV se considera aplanado en la ventana [G - 300, G] si su crecimiento
     ACUMULADO en la ventana es <= umbral (1 %):  (HV(G) - HV(G-300)) / HV(G-300) <= 1 %.
     También se reporta el máximo incremento entre capturas consecutivas (informativo).
"""
import numpy as np
import pandas as pd
from pymoo.indicators.hv import HV


def normalizar(F, ideal, nadir):
    """F = [f1, f2] (ambos a minimizar). Devuelve el frente en [0,1] (0 = mejor)."""
    rango = np.where(np.abs(nadir - ideal) < 1e-12, 1.0, nadir - ideal)
    return (F - ideal) / rango


def analizar(capturas, p, ideal=None, nadir=None):
    """
    capturas: lista de dict(gen, F, C_inv, C_om) con el frente factible de cada captura
              (F vacío si aún no hay soluciones factibles).
    Devuelve (tabla_por_generacion, tabla_aplanamiento).
    """
    ref = np.array(p["hv_ref"], float)
    area_max = float(np.prod(ref))
    ind = HV(ref_point=ref)

    if ideal is None:
        F_fin = capturas[-1]["F"]
        if len(F_fin) == 0:
            raise ValueError("La última generación no tiene soluciones factibles: no hay frente para normalizar.")
        ideal, nadir = F_fin.min(axis=0), F_fin.max(axis=0)

    filas, hv_prev = [], None
    for c in capturas:
        F = c["F"]
        if len(F):
            Fn = normalizar(F, ideal, nadir)
            hv_raw = float(ind(Fn))
            k = int(np.argmin(np.linalg.norm(np.clip(Fn, 0, None), axis=1)))   # solución más cercana al ideal
            sel = dict(selected_solution_id=k, selected_cost=F[k, 0], selected_f2_tCO2=F[k, 1],
                       selected_c_inv=c["C_inv"][k], selected_c_om=c["C_om"][k], n_soluciones=len(F))
        else:
            hv_raw = 0.0
            sel = dict(selected_solution_id=-1, selected_cost=np.nan, selected_f2_tCO2=np.nan,
                       selected_c_inv=np.nan, selected_c_om=np.nan, n_soluciones=0)
        hv01 = hv_raw / area_max
        if hv_prev is None:
            d, dp = 0.0, 0.0
        else:
            d = hv01 - hv_prev
            dp = 100.0 * d / hv_prev if hv_prev > 0 else (np.inf if d > 0 else 0.0)
        hv_prev = hv01
        filas.append(dict(n_gen=c["gen"], hypervolume_raw=hv_raw, hypervolume_norm_01=hv01,
                          hv_ref_point_f1=ref[0], hv_ref_point_f2=ref[1], hv_max_area=area_max,
                          ideal_f1_costo=ideal[0], nadir_f1_costo=nadir[0],
                          ideal_f2_tCO2=ideal[1], nadir_f2_tCO2=nadir[1],
                          **sel, seed=p["semilla_nsga"], pop_size=p["pob"],
                          delta_hv=d, delta_hv_percent=dp))
    tabla = pd.DataFrame(filas)

    g_fin = int(tabla.n_gen.iloc[-1])
    g_ini = max(int(tabla.n_gen.iloc[0]), g_fin - int(p["ventana_aplanamiento"]))
    v = tabla[(tabla.n_gen > g_ini) & (tabla.n_gen <= g_fin)]
    hv_ini = float(tabla.loc[tabla.n_gen == g_ini, "hypervolume_norm_01"].iloc[0]) \
        if (tabla.n_gen == g_ini).any() else float("nan")
    hv_fin = float(tabla.hypervolume_norm_01.iloc[-1])
    umbral = float(p["umbral_aplanamiento"])
    aplan = pd.DataFrame([dict(
        start_gen=g_ini, end_gen=g_fin, analisis_disponible=len(v) > 0,
        hv_start=hv_ini, hv_end=hv_fin, delta_hv=hv_fin - hv_ini,
        delta_hv_percent=100 * (hv_fin - hv_ini) / hv_ini if hv_ini > 0 else float("nan"),
        mean_delta_hv_percent=float(v.delta_hv_percent.mean()) if len(v) else float("nan"),
        max_delta_hv_percent=float(v.delta_hv_percent.max()) if len(v) else float("nan"),
        threshold_percent=umbral,
        hv_aplanado=bool(hv_ini > 0 and 100 * (hv_fin - hv_ini) / hv_ini <= umbral),
        criterio=f"HV aplanado si su crecimiento acumulado en la ventana es <= {umbral:g} %.",
    )])
    return tabla, aplan
