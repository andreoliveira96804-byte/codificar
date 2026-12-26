"""Motor: resíduos PCA -> sinal Ornstein-Uhlenbeck (OU) -> regra de limiar -> carteira de ações.

Convenção de tempo: tudo que decide a posição do dia t usa só dados até o fechamento de t-1.
"""
import os

os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
from concurrent.futures import ThreadPoolExecutor

import numpy as np

JAN_CORR, JAN_BETA, L = 252, 60, 30        # artigo, seção III.B; slides 16 e 52
KS = (0, 1, 3, 5, 8, 10, 15)               # nº de fatores PCA testados no slide 19
CUSTO_GIRO, CUSTO_VENDIDO = 0.0005, 0.0001  # slide 25: 5 pb por giro, 1 pb por dia sobre o vendido


def _fatores(args):
    """Para cada dia t: pesos W dos fatores, betas B e resíduo realizado, por nº de fatores K."""
    R, ok, dias_t, intercepto = args
    out = []
    for t in dias_t:
        jan = R[t - JAN_CORR:t]
        u = np.flatnonzero(ok[t] & np.isfinite(jan).all(0))
        X = jan[:, u]
        dp = X.std(0)
        u, X, dp = u[dp > 0], X[:, dp > 0], dp[dp > 0]
        Z = (X - X.mean(0)) / dp
        # autovetores da matriz de correlação via matriz 252x252 (equivalente e muito mais rápido)
        val, vec = np.linalg.eigh(Z @ Z.T)
        k = max(KS)
        W = (Z.T @ vec[:, ::-1][:, :k] / np.sqrt(val[::-1][:k])) / dp[:, None]
        Y = X[-JAN_BETA:]
        F = Y @ W
        B = {}
        for K in KS[1:]:
            f = F[:, :K]
            if intercepto:
                B[K] = np.linalg.lstsq(f - f.mean(0), Y - Y.mean(0), rcond=None)[0].T
            else:
                B[K] = np.linalg.lstsq(f, Y, rcond=None)[0].T
        out.append((t, u, W, B))
    return out


def fatores(R, ok, intercepto=False, nproc=4):
    dias_t = np.arange(JAN_CORR + 1, len(R))   # R[0] é sempre NaN (não há dia anterior)
    blocos = [b for b in np.array_split(dias_t, nproc * 4) if len(b)]
    with ThreadPoolExecutor(nproc) as ex:
        partes = ex.map(_fatores, [(R, ok, b, intercepto) for b in blocos])
        return [x for p in partes for x in p]


def residuos(R, Fz):
    """Resíduo fora da amostra: eps_t = R_t - B_{t-1} (W_{t-1}' R_t)."""
    E = {K: np.full(R.shape, np.nan) for K in KS}
    for t, u, W, B in Fz:
        r = R[t, u]
        r0 = np.nan_to_num(r)
        E[0][t, u] = r
        for K in KS[1:]:
            E[K][t, u] = r - B[K] @ (W[:, :K].T @ r0)
    return E


def sinal_ou(eps):
    """eps [L x n] -> (razão s = (x_L - mu)/(sigma/raiz(2k)), R² da regressão, b), pelo AR(1)
    X_{t+1} = a + b X_t + e   (apêndice B do artigo). s = NaN se não há reversão (b fora de (0,1))."""
    X = np.cumsum(eps, axis=0)
    x, y = X[:-1], X[1:]
    dx, dy = x - x.mean(0), y - y.mean(0)
    sxx, syy, sxy = (dx * dx).sum(0), (dy * dy).sum(0), (dx * dy).sum(0)
    with np.errstate(all="ignore"):
        b = sxy / sxx
        a = y.mean(0) - b * x.mean(0)
        r2 = sxy ** 2 / (sxx * syy)
        var_e = syy * (1 - r2) / len(x)
        s = (X[-1] - a / (1 - b)) / np.sqrt(var_e / (1 - b * b))
    s = np.where((b > 0) & (b < 1), s, np.nan)
    return s, r2, b


def regra(s, r2, c, crit):
    """Slide 11 + filtro de R² do slide 52: -1 (vende) se s > c; +1 (compra) se s < -c; 0 senão."""
    s = np.nan_to_num(s)
    return np.where(r2 > crit, np.where(s > c, -1.0, np.where(s < -c, 1.0, 0.0)), 0.0)


def pesos(R, Fz, E, variantes, jan=L):
    """variantes = {nome: (K, c, crit)} -> {nome: matriz de pesos [dia x ação] com soma |w| = 1}."""
    Wt = {v: np.zeros(R.shape, np.float32) for v in variantes}
    conta = {v: np.zeros(len(R), int) for v in variantes}
    for t, u, W, B in Fz:
        cache = {}
        for nome, (K, c, crit) in variantes.items():
            if K not in cache:
                janela = E[K][t - jan:t][:, u]
                bom = np.isfinite(janela).all(0)
                s, r2 = np.zeros(len(u)), np.zeros(len(u))
                if bom.any():
                    s[bom], r2[bom], _ = sinal_ou(janela[:, bom])
                cache[K] = s, r2
            we = regra(*cache[K], c, crit)
            w = we - W[:, :K] @ (B[K].T @ we) if K else we       # w_R = Phi' w_eps
            bruto = np.abs(w).sum()
            if bruto > 0:
                Wt[nome][t, u] = w / bruto
            conta[nome][t] = int(np.count_nonzero(we))
    return Wt, conta


def resultado(w, R, ini, atraso=0):
    """Retornos diários bruto e líquido, giro e fração vendida. R ausente (ação já encerrada) = 0."""
    if atraso:
        w = np.vstack([np.zeros((atraso, w.shape[1]), w.dtype), w[:-atraso]])
    r = np.nan_to_num(R)
    bruto = (w * r).sum(1)
    giro = np.abs(np.diff(w, axis=0, prepend=np.zeros((1, w.shape[1])))).sum(1)
    vend = -np.minimum(w, 0).sum(1)
    liq = bruto - CUSTO_GIRO * giro - CUSTO_VENDIDO * vend
    return dict(bruto=bruto[ini:], liquido=liq[ini:], giro=giro[ini:], vendido=vend[ini:],
                liquida_exp=w.sum(1)[ini:])


def metricas(x):
    mu, sd = 252 * x.mean(), np.sqrt(252) * x.std()
    curva = np.cumprod(1 + x)
    pico = np.maximum.accumulate(np.r_[1.0, curva])[1:]
    return dict(retorno=mu, vol=sd, sharpe=mu / sd if sd else np.nan, t=mu / sd * np.sqrt(len(x) / 252) if sd else np.nan,
                queda_max=(curva / pico - 1).min(), acum=curva[-1] - 1)
