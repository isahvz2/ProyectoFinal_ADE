"""
Lectura de los parámetros de entrada desde <carpeta de entradas>/parametros.csv.

No modifique este archivo: los valores se cambian en el CSV (o en la línea de comandos de
optimizar.py). Todo lo que hay en el CSV es un PARÁMETRO DE ENTRADA.
"""
from pathlib import Path

import pandas as pd

ENTEROS = {"pob", "semilla_nsga", "gen_max", "hv_cada", "ventana_aplanamiento"}
TEXTO = {"modo"}
SI_NO = {"venta", "degradacion", "xnc_con_red"}


def cargar_parametros(carpeta):
    df = pd.read_csv(Path(carpeta) / "parametros.csv", dtype=str, keep_default_na=False)
    p = {}
    for _, fila in df.iterrows():
        k, v = fila["parametro"].strip(), fila["valor"].strip()
        if k in SI_NO:
            p[k] = v.lower() in ("si", "sí", "true", "1")
        elif k in TEXTO:
            p[k] = v
        elif v == "":
            p[k] = None
        elif k in ENTEROS:
            p[k] = int(float(v))
        else:
            p[k] = float(v)
    p["hv_ref"] = (p.pop("hv_ref_f1"), p.pop("hv_ref_f2"))
    return p
