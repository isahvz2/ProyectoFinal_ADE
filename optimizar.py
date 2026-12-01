"""
Proyecto final ADE — Grupo 4 (Barranquilla, con venta, degradación de la batería).
Ejecuta NSGA-II sobre el modelo costo–emisiones de UNA microrred (año completo, 8760 h).

Uso:
    python optimizar.py --entradas entradas_industrial --pob 100
    python optimizar.py --entradas entradas_residencial --pob 200 --gen_max 3000
    python optimizar.py --entradas entradas_comercial --pob 100 --degradacion no     # modelo base (comparación)

Resultados en resultados/<microrred>/pob<pob>_<con|sin>_degradacion/ (o en --salida).
"""
import argparse
import json
import time
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from pymoo.algorithms.moo.nsga2 import NSGA2

from microrred.analisis_hv import analizar
from microrred.datos import construir_serie
from microrred.modelo import (CruceMixto, Microrred, MutacionMixta, Muestreo,
                              ReparacionBSS, trayectoria_soc)
from microrred.parametros import cargar_parametros


def leer_argumentos():
    ap = argparse.ArgumentParser()
    ap.add_argument("--entradas", required=True, help="carpeta con clima.csv, perfiles.csv y parametros.csv")
    ap.add_argument("--salida", help="carpeta de resultados (opcional)")
    ap.add_argument("--degradacion", choices=["si", "no"])
    for k in ["pob", "gen_max", "hv_cada", "ventana_aplanamiento", "semilla_nsga"]:
        ap.add_argument(f"--{k}", type=int)
    for k in ["umbral_aplanamiento", "presupuesto"]:
        ap.add_argument(f"--{k}", type=float)
    a = vars(ap.parse_args())
    p = cargar_parametros(a["entradas"])
    for k, v in a.items():
        if v is None or k in ("entradas", "salida"):
            continue
        p[k] = (v == "si") if k == "degradacion" else v
    return p, Path(a["entradas"]), a["salida"]


def frente_factible(pop):
    CV = pop.get("CV").ravel()
    return (CV <= 0) & (pop.get("rank") == 0)


def optimizar(p, entradas, carpeta=None, verbose=True):
    serie = construir_serie(p, entradas)
    prob = Microrred(serie, p)
    alg = NSGA2(
        pop_size=p["pob"],
        sampling=Muestreo(),
        crossover=CruceMixto(p["sbx_eta"], p["sbx_prob"]),
        mutation=MutacionMixta(p["pm_eta"], p["pm_prob_var"], p["bf_prob_var"], p["pm_prob_cap"]),
        repair=ReparacionBSS(),
        eliminate_duplicates=False,
    )
    alg.setup(prob, seed=p["semilla_nsga"], verbose=False)

    capturas, hist, t0 = [], [], time.time()
    while alg.n_gen is None or alg.n_gen < p["gen_max"]:
        alg.next()
        pop = alg.pop
        CV = pop.get("CV").ravel()
        hist.append(dict(gen=alg.n_gen, n_factibles=int((CV <= 0).sum()), cv_min=float(CV.min()),
                         tiempo_s=round(time.time() - t0, 2)))
        if alg.n_gen % p["hv_cada"] == 0 or alg.n_gen == p["gen_max"]:
            m = frente_factible(pop)
            X = pop.get("X")[m]
            r = prob.simular(X) if len(X) else dict(C_inv=np.array([]), C_om=np.array([]))
            capturas.append(dict(gen=alg.n_gen, F=pop.get("F")[m], C_inv=r["C_inv"], C_om=r["C_om"]))
        if verbose and (alg.n_gen % 100 == 0 or alg.n_gen == 1):
            print(f"gen {alg.n_gen:5d} | factibles {hist[-1]['n_factibles']:4d} "
                  f"| CV min {hist[-1]['cv_min']:.2e} | {time.time()-t0:7.1f} s", flush=True)

    pop = alg.pop
    m = frente_factible(pop)
    X = pop.get("X")[m]
    r = prob.simular(X) if len(X) else None
    tabla_hv, aplan = analizar(capturas, p) if r is not None else (None, None)
    res = dict(prob=prob, serie=serie, X=X, r=r, hist=pd.DataFrame(hist), capturas=capturas,
               tabla_hv=tabla_hv, aplanamiento=aplan, tiempo=time.time() - t0)
    if carpeta is not None:
        guardar(res, p, Path(carpeta))
    return res


# ---------------------------------------------------------------------------- utilidades de salida
def guardar_capturas(capturas, ruta):
    """Guarda todos los frentes capturados (para sintonizar.py) en un solo .npz."""
    gens = np.array([c["gen"] for c in capturas])
    n = np.array([len(c["F"]) for c in capturas])
    F = np.vstack([c["F"] for c in capturas if len(c["F"])]) if n.sum() else np.zeros((0, 2))
    np.savez_compressed(ruta, gens=gens, n=n, F=F)


def indice_rodilla(F):
    """Solución más cercana al punto ideal en el frente normalizado min–max (punto de equilibrio)."""
    Fn = (F - F.min(0)) / np.maximum(F.max(0) - F.min(0), 1e-12)
    return int(np.argmin(np.linalg.norm(Fn, axis=1)))


def dia_tipico(serie):
    """Día hábil sin fallas cuyo perfil horario (G, T, demanda) está más cerca del promedio anual."""
    df = pd.DataFrame(dict(f=serie.fecha, G=serie.eta_G, T=serie.T_amb, D=serie.D_C + serie.D_NC, A=serie.A))
    df["dia"], df["h"] = df.f.dt.day_of_year, df.f.dt.hour
    z = df[["G", "T", "D"]].std()
    medio = df.groupby("h")[["G", "T", "D"]].mean() / z
    mejor, dmin = None, np.inf
    for d, dd in df.groupby("dia"):
        if dd.f.iloc[0].dayofweek >= 5 or (dd.A == 0).any():
            continue
        dist = (((dd.set_index("h")[["G", "T", "D"]] / z) - medio) ** 2).values.sum()
        if dist < dmin:
            mejor, dmin = d, dist
    return mejor


def dia_falla(serie):
    """Día con la falla de red más larga."""
    f = pd.Series(serie.A == 0, index=serie.fecha)
    horas = f.groupby(f.index.day_of_year).sum()
    return int(horas.idxmax()) if horas.max() > 0 else None


def graficar_dia(desp, dia, titulo, ruta):
    d = desp[desp.fecha.dt.day_of_year == dia].reset_index(drop=True)
    h = d.fecha.dt.hour.values
    fig, (a1, a2) = plt.subplots(2, 1, figsize=(9, 6), sharex=True, gridspec_kw=dict(height_ratios=[2, 1]))
    a1.plot(h, d.P_PV, color="#E9A23B", lw=2, label="PV")
    a1.plot(h, d.P_WT, color="#2A6F97", lw=2, label="WT")
    a1.plot(h, d.P_EG, color="#6C757D", lw=2, label="Red (+compra / −venta)")
    a1.plot(h, d.P_dis - d.P_ch, color="#C8553D", lw=2, label="BSS (+desc / −carga)")
    a1.plot(h, d.D_C + d.D_NC, color="#BBBBBB", lw=1, ls=":", label="Demanda total")
    a1.plot(h, d.D_C + d.D_NC * d.x_NC, "k--", lw=1.5, label="Demanda atendida")
    y0, y1 = a1.get_ylim()
    a1.fill_between(h, y0, y1, where=d.A == 0, color="r", alpha=.12, step="mid", label="Falla (isla)")
    a1.set_ylim(y0, y1); a1.axhline(0, color="k", lw=.5)
    a1.set_ylabel("Potencia [kW]"); a1.legend(ncol=3, fontsize=8, loc="upper left"); a1.grid(alpha=.3)
    a2.plot(h, d.SOC * 100, color="#2A9D8F", lw=2, label="SOC")
    a2.axhline(d.SOC_min.iloc[0] * 100, color="#C8553D", ls="--", lw=1, label="SOC mínimo = 1 − DoD")
    a2b = a2.twinx()
    a2b.bar(h, d.EF_red, color="#6C757D", alpha=.18, width=.8)
    a2.set_zorder(a2b.get_zorder() + 1); a2.patch.set_visible(False)
    a2b.set_ylabel("EF red [kg CO2e/kWh]", fontsize=8)
    a2.set_ylabel("SOC [%]"); a2.set_xlabel("Hora del día"); a2.set_ylim(0, 105)
    a2.legend(fontsize=8, loc="lower left"); a2.grid(alpha=.3); a2.set_xticks(range(0, 24, 2))
    fig.suptitle(titulo, fontsize=10)
    fig.tight_layout(); fig.savefig(ruta, dpi=150); plt.close(fig)


def guardar(res, p, carpeta):
    carpeta.mkdir(parents=True, exist_ok=True)
    prob, serie, X, r, hist = res["prob"], res["serie"], res["X"], res["r"], res["hist"]
    hist.to_csv(carpeta / "historial_factibilidad.csv", index=False)
    guardar_capturas(res["capturas"], carpeta / "capturas_frente.npz")
    tabla, aplan = res["tabla_hv"], res["aplanamiento"]
    resumen = dict(microrred=carpeta.parent.name, degradacion=p["degradacion"], venta=p["venta"],
                   pob=p["pob"], semilla=p["semilla_nsga"], generaciones=int(hist.gen.max()),
                   evaluaciones=int(p["pob"] * hist.gen.max()), tiempo_s=round(res["tiempo"], 1),
                   soluciones_pareto=int(len(X)))
    if tabla is not None:
        tabla.to_csv(carpeta / "experimento_generaciones.csv", index=False)
        aplan.to_csv(carpeta / "analisis_aplanamiento_hv.csv", index=False)
        a = aplan.iloc[0]
        resumen.update(hv_norm_01_final=float(tabla.hypervolume_norm_01.iloc[-1]),
                       ventana=f"{int(a.start_gen)}-{int(a.end_gen)}",
                       hv_crec_ventana_pct=float(a.delta_hv_percent), hv_aplanado=bool(a.hv_aplanado))
        fig, ax = plt.subplots(figsize=(6.5, 3.8))
        ax.plot(tabla.n_gen, tabla.hypervolume_norm_01, lw=1.4)
        ax.axvspan(a.start_gen, a.end_gen, color="tab:green", alpha=.08, label="últimas 300 generaciones")
        ax.set_xlabel("Generación"); ax.set_ylabel("HV normalizado (HV / 1.21)")
        ax.set_title(f"{carpeta.parent.name} · población {p['pob']}", fontsize=10)
        ax.set_ylim(0, 1.02); ax.grid(alpha=.3); ax.legend(loc="lower right", fontsize=8)
        fig.tight_layout(); fig.savefig(carpeta / "hv.png", dpi=150); plt.close(fig)

    if r is None:
        (carpeta / "resumen.json").write_text(json.dumps(resumen, indent=2, ensure_ascii=False))
        print("Sin soluciones factibles."); return

    F = np.column_stack([r["f1"], r["f2"]])
    orden = np.argsort(r["f2"])
    df = pd.DataFrame(dict(Cap_PV_kW=r["Cap_PV"], Cap_WT_kW=r["Cap_WT"], Cap_BSS_kWh=r["Cap_BSS"],
                           DoD=r["DoD"], C_inv_COP=r["C_inv"], C_om_COP=r["C_om"], C_deg_COP=r["C_deg"],
                           f1_COP=r["f1"], f2_tCO2e=r["f2"], E_red_tCO2e=r["emis"]["red"],
                           EFC_anual=r["EFC"], vida_ciclica_anios=r["L_cic"])).iloc[orden]
    df.to_csv(carpeta / "frente_pareto.csv", index=False)

    k = indice_rodilla(F)
    fig, ax = plt.subplots(figsize=(6.5, 4.2))
    ax.scatter(r["f2"], r["f1"] / 1e6, s=16, color="#0F4C5C", label="Frente de Pareto")
    ax.scatter(r["f2"][k], r["f1"][k] / 1e6, s=90, facecolor="none", edgecolor="#C8553D", lw=2,
               label="Solución seleccionada (rodilla)")
    ax.set_xlabel("f2: emisiones anuales [t CO2e/año]"); ax.set_ylabel("f1: costo total [M COP]")
    ax.set_title(f"{carpeta.parent.name} · población {p['pob']}", fontsize=10)
    ax.grid(alpha=.3); ax.legend(fontsize=8); fig.tight_layout()
    fig.savefig(carpeta / "frente_pareto.png", dpi=150); plt.close(fig)

    # ---------------- solución seleccionada (rodilla) y su despacho
    E = trayectoria_soc(prob, X[k])
    cap = max(r["Cap_BSS"][k], 1e-9)
    desp = pd.DataFrame(dict(fecha=serie.fecha, A=serie.A, D_C=serie.D_C, D_NC=serie.D_NC,
                             x_NC=X[k, prob.ix.xnc], P_PV=r["P_PV"][k], P_WT=r["P_WT"][k],
                             P_ch=r["P_ch"][k], P_dis=r["P_dis"][k], P_EG=r["P_EG"][k], E_BSS=E,
                             SOC=E / cap, SOC_min=1 - r["DoD"][k], EF_red=serie.EF_red))
    desp.to_csv(carpeta / "despacho_rodilla.csv", index=False)
    rod = dict(Cap_PV_kW=r["Cap_PV"][k], Cap_WT_kW=r["Cap_WT"][k], Cap_BSS_kWh=r["Cap_BSS"][k],
               DoD=r["DoD"][k], f1_MCOP=r["f1"][k] / 1e6, C_inv_MCOP=r["C_inv"][k] / 1e6,
               C_om_MCOP=r["C_om"][k] / 1e6, C_deg_MCOP=r["C_deg"][k] / 1e6, f2_tCO2e=r["f2"][k],
               emisiones_tCO2e={kk: float(v[k]) for kk, v in r["emis"].items()},
               c_deg_COP_kWh=r["c_deg"][k], ciclos_vida_N=r["N_vida"][k], E_descargada_kWh=r["E_dis"][k],
               EFC_anual=r["EFC"][k], vida_ciclica_anios=r["L_cic"][k], vida_calendario_anios=prob.L_cal,
               vida_bss_anios=r["L_bss"][k],
               energia_compra_MWh=float(desp.P_EG.clip(lower=0).sum() / 1e3),
               energia_venta_MWh=float(-desp.P_EG.clip(upper=0).sum() / 1e3),
               desbalance_max_kW=float((np.maximum(r["residuo"][k], 0) * (1 - serie.A)).max()),
               energia_vertida_isla_kWh=float(np.sum(r["P_vert"][k]) * p["dt"]),
               SOC_min_obs=float(desp.SOC.min()), SOC_max_obs=float(desp.SOC.max()),
               P_EG_en_isla_max=float(np.abs(desp.P_EG[desp.A == 0]).max() if (desp.A == 0).any() else 0))
    rod = {kk: (float(v) if isinstance(v, (np.floating, float, int)) else v) for kk, v in rod.items()}
    resumen["rodilla"] = rod
    (carpeta / "resumen.json").write_text(json.dumps(resumen, indent=2, ensure_ascii=False, default=float))

    for dia, nombre, etiqueta in [(dia_tipico(serie), "despacho_dia_tipico.png", "día típico"),
                                  (dia_falla(serie), "despacho_dia_falla.png", "día con la falla más larga")]:
        if dia is None:
            continue
        fecha = serie.fecha[serie.fecha.day_of_year == dia][0].strftime("%d-%b")
        graficar_dia(desp, dia, f"{carpeta.parent.name} · {etiqueta} ({fecha}) · PV {rod['Cap_PV_kW']:.0f} kW, "
                     f"WT {rod['Cap_WT_kW']:.0f} kW, BSS {rod['Cap_BSS_kWh']:.0f} kWh, DoD {rod['DoD']:.2f}",
                     carpeta / nombre)


if __name__ == "__main__":
    p, entradas, salida = leer_argumentos()
    micro = entradas.name.replace("entradas_", "")
    carpeta = Path(salida) if salida else (Path("resultados") / micro /
                                           f"pob{p['pob']}_{'con' if p['degradacion'] else 'sin'}_degradacion")
    print(f"Microrred: {micro} | población {p['pob']} | {p['gen_max']} generaciones | "
          f"degradación: {'sí' if p['degradacion'] else 'no'} -> {carpeta}", flush=True)
    res = optimizar(p, entradas, carpeta)
    print(f"Fin: {len(res['X'])} soluciones de Pareto | {res['tiempo']:.1f} s")
    if res["aplanamiento"] is not None:
        print(res["aplanamiento"].drop(columns="criterio").T.to_string(header=False))
