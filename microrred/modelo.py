"""
Problema biobjetivo de planeación de la microrred para NSGA-II (pymoo) — Proyecto final, Grupo 4.

    min [ f1 = C_inv + C_om + C_deg ,  f2 = emisiones anuales de CO2e ]

Cromosoma (T = número de horas del horizonte):
    [ Cap^PV, Cap^WT, Cap^BSS, DoD | p_ch(T) | p_dis(T) | x_ch(T) | x_dis(T) | x_NC(T) ]
      continuas (kW, kW, kWh, -)     continuas [0,1]       binarias {0,1}

DoD (profundidad de descarga máxima) es el gen NUEVO de la extensión de degradación:
    SOC_min = 1 - DoD.  Más DoD -> más energía útil, pero menos ciclos de vida (curva de Wöhler).

p_ch y p_dis son las potencias normalizadas:
    P_t^ch  = p_ch_t  · c_rate_ch  · Cap^BSS · x_t^ch
    P_t^dis = p_dis_t · c_rate_dis · Cap^BSS · x_t^dis
con lo que 0 <= P^ch <= 1.0·Cap^BSS·x^ch y 0 <= P^dis <= 0.7·Cap^BSS·x^dis se cumplen por construcción.

P_t^EG NO es gen: se despeja del balance (A_t = 1).
"""
import numpy as np
from pymoo.core.crossover import Crossover
from pymoo.core.mutation import Mutation
from pymoo.core.problem import Problem
from pymoo.core.repair import Repair
from pymoo.core.sampling import Sampling
from pymoo.operators.crossover.sbx import cross_sbx
from pymoo.operators.mutation.pm import mut_pm


# ============================================================================ índices del cromosoma
class Indices:
    def __init__(self, T):
        self.T = T
        self.n_dis = 4                                   # genes de diseño: PV, WT, BSS, DoD
        self.cap = slice(0, 4)
        self.pch = slice(4, 4 + T)
        self.pdis = slice(4 + T, 4 + 2 * T)
        self.xch = slice(4 + 2 * T, 4 + 3 * T)
        self.xdis = slice(4 + 3 * T, 4 + 4 * T)
        self.xnc = slice(4 + 4 * T, 4 + 5 * T)
        self.n_cont = 4 + 2 * T
        self.n_var = 4 + 5 * T


# ============================================================================ problema
class Microrred(Problem):
    def __init__(self, serie, p):
        self.s, self.p = serie, p
        self.ix = Indices(serie.T)
        xl = np.zeros(self.ix.n_var)
        xu = np.ones(self.ix.n_var)
        xu[0:3] = [p["Cap_PV_max"], p["Cap_WT_max"], p["Cap_BSS_max"]]
        xl[3], xu[3] = p["DoD_min"], p["DoD_max"]
        super().__init__(n_var=self.ix.n_var, n_obj=2, n_ieq_constr=4, xl=xl, xu=xu)

        # Potencia disponible por kW instalado (parámetros calculados, no dependen de x)
        self.k_PV = serie.eta_G * serie.eta_T * p["eta_PE_PV"]
        self.k_WT = serie.eta_v * p["eta_PE_WT"]
        # Energía anual equivalente (para escalar las violaciones a fracciones)
        self.E_dem = np.sum(serie.peso * (serie.D_C + serie.D_NC)) * p["dt"]
        # Vida calendario de la batería a la temperatura de Barranquilla (Arrhenius: se reduce a la
        # mitad por cada 10 °C sobre la referencia). Parámetro calculado, no depende de x.
        self.L_cal = p["L_cal_ref"] * 2.0 ** (-(p["T_bss"] - p["T_ref_bss"]) / 10.0)
        # Reserva de resiliencia: horas con red en las que una falla empieza en las próximas 6 h.
        # En ellas la reparación carga la batería al máximo (se prepara para operar en isla).
        A = np.asarray(serie.A)
        self.precarga = np.zeros(len(A), dtype=bool)
        for k in range(1, 7):
            self.precarga[:-k] |= (A[:-k] == 1) & (A[k:] == 0)

    def dod(self, X):
        """DoD de cada individuo: gen 4 si hay degradación; DoD_base fija en el modelo base."""
        if self.p["degradacion"]:
            return X[:, 3:4]
        return np.full((len(X), 1), self.p["DoD_base"])

    # ------------------------------------------------------------------ simulación de una población
    def simular(self, X):
        """Devuelve un diccionario con todos los términos del modelo para cada individuo."""
        s, p, ix = self.s, self.p, self.ix
        Cap_PV, Cap_WT, Cap_BSS = X[:, 0:1], X[:, 1:2], X[:, 2:3]
        DoD = self.dod(X)
        xch, xdis, xnc = X[:, ix.xch], X[:, ix.xdis], X[:, ix.xnc]
        P_ch = X[:, ix.pch] * p["c_rate_ch"] * Cap_BSS * xch
        P_dis = X[:, ix.pdis] * p["c_rate_dis"] * Cap_BSS * xdis

        P_PV = Cap_PV * self.k_PV                       # P_t^PV  [kW]
        P_WT = Cap_WT * self.k_WT                       # P_t^WT  [kW]
        D_NC = s.D_NC * xnc                             # P_t^D,NC · x_t^NC

        # Balance: P_PV + P_WT + P_EG·A + P_dis - D_C - D_NC·x_NC - P_ch = 0
        residuo = s.D_C + D_NC + P_ch - P_PV - P_WT - P_dis
        P_EG = residuo * s.A                            # con A_t = 0 la red no aporta
        if p["venta"]:
            # La exportación por encima del límite de la conexión se recorta (limitación de inyección
            # del inversor); solo la COMPRA por encima de la capacidad de la conexión es violación.
            P_EG = np.maximum(P_EG, -p["P_EG_max"])
        # En isla (A_t = 0) el déficit debe ser 0. El EXCEDENTE que la batería no absorbe se vierte
        # (curtailment): el inversor Huawei limita la potencia FV y el aerogenerador regula por pérdida
        # aerodinámica; así operan las microrredes reales en isla, en vez de declarar infactible el diseño.
        desbalance_isla = np.maximum(residuo, 0.0) * (1 - s.A)   # solo el déficit es violación
        desbalance_isla[desbalance_isla < 1e-6] = 0.0            # tolerancia numérica [kW]
        P_vert = np.maximum(-residuo, 0.0) * (1 - s.A)            # potencia vertida en isla [kW]

        # Inversión
        C_inv = (Cap_PV * p["C_PV"] + Cap_WT * p["C_WT"] + Cap_BSS * p["C_BSS"]).ravel()

        # Operación (C_t^om) y su valor presente
        C_t = (P_EG * p["C_EG"] + P_PV * p["Com_PV"] + P_WT * p["Com_WT"]
               + P_ch * p["Com_BSS_ch"] + P_dis * p["Com_BSS_dis"]
               + s.D_NC * (1 - xnc) * p["C_ENS"]) * p["dt"]
        C_om = np.sum(C_t * s.descuento * s.peso, axis=1)

        # ---------------- f2: emisiones anuales [t CO2e/año] (NUEVO)
        # Batería: solo la descarga. Red: solo la compra (P_EG > 0); la venta aporta 0.
        P_compra = np.maximum(P_EG, 0.0)
        e_t = (P_PV * p["EF_PV"] + P_WT * p["EF_WT"] + P_dis * p["EF_BSS"]
               + P_compra * s.EF_red) * p["dt"]                                  # [kg CO2e] en la hora t
        f2 = np.sum(e_t * s.peso, axis=1) / 1000.0                               # [t CO2e/año]
        emis = dict(PV=np.sum(P_PV * s.peso, 1) * p["dt"] * p["EF_PV"] / 1e3,
                    WT=np.sum(P_WT * s.peso, 1) * p["dt"] * p["EF_WT"] / 1e3,
                    BSS=np.sum(P_dis * s.peso, 1) * p["dt"] * p["EF_BSS"] / 1e3,
                    red=np.sum(P_compra * s.EF_red * s.peso, 1) * p["dt"] / 1e3)

        # ---------------- degradación de la batería (extensión Grupo 4)
        N_vida = p["N_ref"] * (p["DoD_ref"] / DoD) ** p["k_wohler"]               # ciclos equivalentes de vida
        c_deg = p["C_BSS_rep"] / (N_vida * DoD)                                   # [COP/kWh descargado]
        E_dis = np.sum(P_dis * s.peso, axis=1) * p["dt"]                          # [kWh/año]
        with np.errstate(divide="ignore", invalid="ignore"):
            EFC = np.where(Cap_BSS.ravel() > 1e-9, E_dis / (DoD.ravel() * Cap_BSS.ravel()), 0.0)
            L_cic = np.where(EFC > 1e-12, N_vida.ravel() / EFC, np.inf)          # [años]
        if p["degradacion"]:
            C_deg = np.sum(c_deg * P_dis * p["dt"] * s.descuento * s.peso, axis=1)
            viol_vida = np.maximum(0.0, (p["L_min"] - L_cic) / p["L_min"])
        else:
            C_deg = np.zeros(len(X))
            viol_vida = np.zeros(len(X))

        # Límite de intercambio con la red (escenario regulatorio)
        if p["venta"]:
            # La exportación por encima del límite se recorta (limitación de inyección del inversor);
            # solo la compra por encima de la capacidad de la conexión es violación.
            viol_red = np.maximum(0.0, P_EG - p["P_EG_max"])
        else:
            viol_red = np.maximum(0.0, -P_EG)

        return dict(Cap_PV=Cap_PV.ravel(), Cap_WT=Cap_WT.ravel(), Cap_BSS=Cap_BSS.ravel(),
                    P_PV=P_PV, P_WT=P_WT, P_ch=P_ch, P_dis=P_dis, P_EG=P_EG,
                    D_NC_atendida=D_NC, residuo=residuo, desbalance_isla=desbalance_isla, P_vert=P_vert,
                    viol_red=viol_red, C_inv=C_inv, C_om=C_om, C_deg=C_deg,
                    DoD=DoD.ravel(), c_deg=c_deg.ravel(), N_vida=N_vida.ravel(), E_dis=E_dis, EFC=EFC,
                    L_cic=L_cic, L_bss=np.minimum(L_cic, self.L_cal), viol_vida=viol_vida, emis=emis,
                    f1=C_inv + C_om + C_deg, f2=f2)

    def _evaluate(self, X, out, *args, **kwargs):
        r = self.simular(X)
        s, p = self.s, self.p
        out["F"] = np.column_stack([r["f1"], r["f2"]])           # min [f1, f2]
        out["G"] = np.column_stack([
            (r["C_inv"] - p["presupuesto"]) / p["presupuesto"],  # presupuesto
            np.sum(r["viol_red"] * s.peso, axis=1) * p["dt"] / self.E_dem,        # límite de red
            np.sum(r["desbalance_isla"] * s.peso, axis=1) * p["dt"] / self.E_dem,  # balance en isla
            r["viol_vida"],                                                         # vida mínima BSS
        ])


# ============================================================================ reparación
class ReparacionBSS(Repair):
    """
    1) Redondea las binarias.
    2) Si x_ch = x_dis = 1, conserva la de mayor potencia normalizada (x_ch + x_dis <= 1).
    3) Recorre las horas y recorta P_ch / P_dis para que
       SOC_min·Cap <= E_t <= SOC_max·Cap.
    0) (Proyecto final) Con red disponible (A_t = 1) la carga no crítica se conecta (x_NC = 1):
       desconectarla cuesta C_ENS > C_EG y "reduciría" emisiones sin servir la demanda.
    4) En las horas de falla (A_t = 0) usa la batería y x_NC para cerrar el balance en isla.
    5) En las 6 h previas a una falla carga la batería al máximo (reserva de resiliencia).
       Lo que no se pueda cerrar queda como violación de restricción.
    Los genes se sobrescriben (reparación lamarckiana).
    """

    def _do(self, problem, X, **kwargs):
        p, s, ix = problem.p, problem.s, problem.ix
        X = X.copy()
        for sl in (ix.xch, ix.xdis, ix.xnc):
            X[:, sl] = np.round(np.clip(X[:, sl], 0, 1))

        ambas = (X[:, ix.xch] == 1) & (X[:, ix.xdis] == 1)
        gana_carga = X[:, ix.pch] >= X[:, ix.pdis]
        X[:, ix.xdis][ambas & gana_carga] = 0
        X[:, ix.xch][ambas & ~gana_carga] = 0

        if p["xnc_con_red"]:
            X[:, ix.xnc.start + np.where(s.A == 1)[0]] = 1.0

        Cap = X[:, 2]
        SOC_min = 1.0 - problem.dod(X).ravel()                  # SOC_min = 1 - DoD (por individuo)
        eta, dt = p["eta_PE_BSS"], p["dt"]
        E_min, E_max = SOC_min * Cap, p["SOC_max"] * Cap
        Pch_lim, Pdis_lim = p["c_rate_ch"] * Cap, p["c_rate_dis"] * Cap
        con_bss = Cap > 1e-9
        E = np.zeros(len(X))
        o_ch, o_dis = ix.pch.start, ix.pdis.start
        o_xch, o_xdis = ix.xch.start, ix.xdis.start
        for t in range(ix.T):
            if s.reinicio[t]:
                E = np.maximum(p["SOC_0"], SOC_min) * Cap
            P_ch = X[:, o_ch + t] * Pch_lim * X[:, o_xch + t]
            P_dis = X[:, o_dis + t] * Pdis_lim * X[:, o_xdis + t]
            Pch_disp = np.minimum(Pch_lim, np.maximum(0.0, (E_max - E) / (dt * eta)))
            Pdis_disp = np.minimum(Pdis_lim, np.maximum(0.0, (E - E_min) * eta / dt))
            P_ch = np.minimum(P_ch, Pch_disp)
            P_dis = np.minimum(P_dis, Pdis_disp)

            if problem.precarga[t]:
                # 5) Reserva de resiliencia: antes de una falla la batería se carga al máximo.
                gen_t = X[:, 0] * problem.k_PV[t] + X[:, 1] * problem.k_WT[t]
                holgura = p["P_EG_max"] - (s.D_C[t] + s.D_NC[t] - gen_t)   # sin pasar el límite de red
                P_ch = np.minimum(Pch_disp, np.maximum(holgura, 0.0))
                P_dis = np.zeros_like(P_dis)
                X[:, o_xch + t] = (P_ch > 0).astype(float)
                X[:, o_xdis + t] = 0.0
            if s.A[t] == 0:
                # 4) Hora de falla (isla): no hay red que cierre el balance, así que la batería y
                #    x_NC se ajustan para que P_PV + P_WT + P_dis - D_C - D_NC·x_NC - P_ch = 0.
                gen = X[:, 0] * problem.k_PV[t] + X[:, 1] * problem.k_WT[t]
                xnc = X[:, ix.xnc.start + t]
                R = s.D_C[t] + s.D_NC[t] * xnc - gen            # >0 déficit, <0 excedente
                # déficit que la batería no cubre -> se desconecta la carga no crítica
                deshacer = (R > Pdis_disp + 1e-9) & (xnc == 1)
                xnc = np.where(deshacer, 0.0, xnc)
                # excedente que la batería no absorbe -> se conecta la carga no crítica (el resto se vierte)
                conectar = (-R > Pch_disp + 1e-9) & (xnc == 0)
                xnc = np.where(conectar, 1.0, xnc)
                X[:, ix.xnc.start + t] = xnc
                R = s.D_C[t] + s.D_NC[t] * xnc - gen
                P_dis = np.clip(R, 0.0, Pdis_disp)
                P_ch = np.clip(-R, 0.0, Pch_disp)
                X[:, o_xdis + t] = (P_dis > 0).astype(float)
                X[:, o_xch + t] = (P_ch > 0).astype(float)
            # se reescriben las potencias normalizadas solo donde hay batería y la binaria está activa
            m_ch = con_bss & (X[:, o_xch + t] == 1)
            m_dis = con_bss & (X[:, o_xdis + t] == 1)
            X[m_ch, o_ch + t] = P_ch[m_ch] / Pch_lim[m_ch]
            X[m_dis, o_dis + t] = P_dis[m_dis] / Pdis_lim[m_dis]
            E = E + P_ch * dt * eta - P_dis * dt / eta
        return X


def trayectoria_soc(problem, x):
    """E_t^BSS [kWh] de un individuo ya reparado."""
    p, s, ix = problem.p, problem.s, problem.ix
    r = problem.simular(x[None, :])
    soc_min = 1.0 - problem.dod(x[None, :])[0, 0]
    E, out = 0.0, np.zeros(ix.T)
    for t in range(ix.T):
        if s.reinicio[t]:
            E = max(p["SOC_0"], soc_min) * x[2]
        E = E + r["P_ch"][0, t] * p["dt"] * p["eta_PE_BSS"] - r["P_dis"][0, t] * p["dt"] / p["eta_PE_BSS"]
        out[t] = E
    return out


# ============================================================================ operadores mixtos
class Muestreo(Sampling):
    def _do(self, problem, n_samples, random_state=None, **kwargs):
        ix, p = problem.ix, problem.p
        X = random_state.random((n_samples, ix.n_var))
        X[:, 0:4] = problem.xl[0:4] + X[:, 0:4] * (problem.xu[0:4] - problem.xl[0:4])
        X[:, ix.xch] = random_state.random((n_samples, ix.T)) < 0.5
        X[:, ix.xdis] = random_state.random((n_samples, ix.T)) < 0.5
        X[:, ix.xnc] = random_state.random((n_samples, ix.T)) < p["p_xnc_inicial"]
        return X


class CruceMixto(Crossover):
    """SBX en los genes continuos y cruce uniforme (UX) en los binarios."""

    def __init__(self, eta, prob):
        super().__init__(2, 2, prob=prob)
        self.eta = eta

    def _do(self, problem, X, random_state=None, **kwargs):
        nc = problem.ix.n_cont
        _, n_m, _ = X.shape
        Y = X.astype(float).copy()
        eta = np.full((n_m, 1), self.eta)
        Y[:, :, :nc] = cross_sbx(X[:, :, :nc].astype(float), problem.xl[:nc], problem.xu[:nc],
                                 eta, np.full((n_m, 1), 0.5), np.full((n_m, 1), 0.5),
                                 random_state=random_state)
        M = random_state.random((n_m, X.shape[2] - nc)) < 0.5
        a, b = X[0, :, nc:], X[1, :, nc:]
        Y[0, :, nc:] = np.where(M, b, a)
        Y[1, :, nc:] = np.where(M, a, b)
        return Y


class MutacionMixta(Mutation):
    """Mutación polinomial en los continuos e inversión de bit en los binarios."""

    def __init__(self, eta, prob_cont=None, prob_bin=None, prob_cap=1/3):
        super().__init__(prob=1.0)
        self.eta, self.prob_cont, self.prob_bin, self.prob_cap = eta, prob_cont, prob_bin, prob_cap

    def _do(self, problem, X, random_state=None, **kwargs):
        ix = problem.ix
        nc, nb = ix.n_cont, ix.n_var - ix.n_cont
        nd = ix.n_dis
        pc = self.prob_cont if self.prob_cont is not None else 1.0 / (nc - nd)
        pb = self.prob_bin if self.prob_bin is not None else 1.0 / nb
        Y = X.astype(float).copy()
        n = len(X)
        # genes de diseño (PV, WT, BSS, DoD) con su propia probabilidad; potencias normalizadas con pc
        Y[:, :nd] = mut_pm(Y[:, :nd], problem.xl[:nd], problem.xu[:nd],
                           np.full(n, self.eta), np.full(n, self.prob_cap), at_least_once=False,
                           random_state=random_state)
        Y[:, nd:nc] = mut_pm(Y[:, nd:nc], problem.xl[nd:nc], problem.xu[nd:nc],
                            np.full(n, self.eta), np.full(n, pc), at_least_once=False,
                            random_state=random_state)
        flip = random_state.random((n, nb)) < pb
        Y[:, nc:] = np.where(flip, 1 - Y[:, nc:], Y[:, nc:])
        return Y
