"""
Sintonización del número de generaciones G a partir de UNA corrida larga por población.

Por qué basta una corrida: con la misma semilla, NSGA-II es determinista, así que la población de
la generación G de una corrida de 3000 generaciones es idéntica a la de una corrida con gen_max = G.
Para cada G candidato (múltiplo de hv_cada) se repite exactamente lo que haría analisis_hv.py si la
corrida hubiera parado en G:
    1. ideal y nadir del frente en G (el "frente final" de esa corrida hipotética);
    2. HV normalizado / 1.21 de todas las capturas hasta G con esos límites, r = (1.1, 1.1);
    3. aplanado si (HV(G) − HV(G−300)) / HV(G−300) <= 1 %.
G mínimo = primer G que cumple. Evaluaciones = población × G. Tiempo = tiempo acumulado hasta G.

Uso:
    python sintonizar.py resultados/industrial            # compara todas las pobXXX_con_degradacion
    python sintonizar.py resultados/industrial --sufijo sin_degradacion
"""
import argparse
import json
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

REF = np.array([1.1, 1.1])
AREA = float(np.prod(REF))
COLORES = {100: "#2A9D8F", 200: "#0F4C5C", 50: "#E9A23B"}


def hv2d(Fn):
    """Hipervolumen exacto 2D (minimización) respecto a REF."""
    P = Fn[(Fn[:, 0] < REF[0]) & (Fn[:, 1] < REF[1])]
    if len(P) == 0:
        return 0.0
    P = P[np.argsort(P[:, 0])]
    hv, y_prev = 0.0, REF[1]
    for x, y in P:
        if y < y_prev:
            hv += (REF[0] - x) * (y_prev - y)
            y_prev = y
    return hv


def cargar(carpeta):
    z = np.load(carpeta / "capturas_frente.npz")
    gens, n, F = z["gens"], z["n"], z["F"]
    cortes = np.concatenate([[0], np.cumsum(n)])
    frentes = [F[cortes[i]:cortes[i + 1]] for i in range(len(gens))]
    hist = pd.read_csv(carpeta / "historial_factibilidad.csv")
    pob = json.loads((carpeta / "resumen.json").read_text())["pob"]
    return gens, frentes, hist, pob


def curva_hv(frentes, hasta, ideal, nadir):
    rango = np.where(np.abs(nadir - ideal) < 1e-12, 1.0, nadir - ideal)
    return np.array([hv2d((f - ideal) / rango) / AREA if len(f) else 0.0 for f in frentes[:hasta + 1]])


def sintonizar(carpeta, ventana=300, umbral=1.0):
    gens, frentes, hist, pob = cargar(carpeta)
    paso = int(gens[1] - gens[0]) if len(gens) > 1 else 10
    w = ventana // paso
    filas = []
    for i in range(w, len(gens)):
        if len(frentes[i]) == 0:
            continue
        ideal, nadir = frentes[i].min(0), frentes[i].max(0)
        hv = curva_hv(frentes, i, ideal, nadir)
        h0, h1 = hv[i - w], hv[i]
        crec = 100 * (h1 - h0) / h0 if h0 > 0 else np.inf
        G = int(gens[i])
        filas.append(dict(G=G, hv_final=h1, hv_G_menos_300=h0, crec_pct=crec, cumple=crec <= umbral,
                          evaluaciones=pob * G, tiempo_s=float(hist.loc[hist.gen == G, "tiempo_s"].iloc[0])))
    tabla = pd.DataFrame(filas)
    tabla.to_csv(carpeta / "sintonizacion_G.csv", index=False)
    ok = tabla[tabla.cumple]
    g_min = int(ok.G.iloc[0]) if len(ok) else None
    return dict(pob=pob, tabla=tabla, G_min=g_min, gens=gens, frentes=frentes, carpeta=carpeta)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("microrred", help="carpeta resultados/<microrred>")
    ap.add_argument("--sufijo", default="con_degradacion")
    a = ap.parse_args()
    raiz = Path(a.microrred)
    corridas = sorted(raiz.glob(f"pob*_{a.sufijo}"), key=lambda c: int(c.name[3:].split("_")[0]))
    if not corridas:
        raise SystemExit(f"No hay corridas pob*_{a.sufijo} en {raiz}")

    res = [sintonizar(c) for c in corridas]
    fig, (a1, a2) = plt.subplots(1, 2, figsize=(12, 4.3))
    filas = []
    for s in res:
        col = COLORES.get(s["pob"], None)
        if s["G_min"] is None:
            print(f"pob {s['pob']}: el HV NO se aplana en la corrida -> alargar gen_max")
            fila = dict(poblacion=s["pob"], G_min=None)
        else:
            i = int(np.where(s["gens"] == s["G_min"])[0][0])
            f = s["frentes"][i]
            hv = curva_hv(s["frentes"], i, f.min(0), f.max(0))
            t = s["tabla"].set_index("G").loc[s["G_min"]]
            antes = s["tabla"][(s["tabla"].G < s["G_min"])]
            ultimo_no = antes[~antes.cumple].tail(1)
            fila = dict(poblacion=s["pob"], ultimo_G_no_cumple=int(ultimo_no.G.iloc[0]) if len(ultimo_no) else None,
                        crec_ultimo_no_pct=float(ultimo_no.crec_pct.iloc[0]) if len(ultimo_no) else None,
                        G_min=s["G_min"], crec_pct=float(t.crec_pct), HV_final=float(t.hv_final),
                        evaluaciones=int(t.evaluaciones), tiempo_min=round(float(t.tiempo_s) / 60, 1))
            a1.plot(s["gens"][:i + 1], hv, color=col, lw=1.6,
                    label=f"pob {s['pob']}: G = {s['G_min']} · {int(t.evaluaciones):,} eval.".replace(",", " "))
            a1.axvspan(s["G_min"] - 300, s["G_min"], color=col, alpha=.07)
            a2.scatter(f[:, 1], f[:, 0] / 1e6, s=12, color=col, label=f"pob {s['pob']} (G = {s['G_min']})")
        filas.append(fila)
    a1.set_xlabel("Generación"); a1.set_ylabel("HV normalizado (HV / 1.21)"); a1.set_ylim(0, 1.02)
    a1.set_title("Curvas de HV cortadas en su G mínimo (franja: últimas 300 gen.)", fontsize=10)
    a1.grid(alpha=.3); a1.legend(fontsize=8, loc="lower right")
    a2.set_xlabel("f2: emisiones [t CO2e/año]"); a2.set_ylabel("f1: costo total [M COP]")
    a2.set_title("Frentes de Pareto en el G mínimo de cada población", fontsize=10)
    a2.grid(alpha=.3); a2.legend(fontsize=8)
    fig.suptitle(f"Sintonización · {raiz.name}", fontsize=11)
    fig.tight_layout(); fig.savefig(raiz / f"sintonizacion_{a.sufijo}.png", dpi=150); plt.close(fig)
    tab = pd.DataFrame(filas)
    tab.to_csv(raiz / f"sintonizacion_{a.sufijo}.csv", index=False)
    print(tab.to_string(index=False))


if __name__ == "__main__":
    main()
