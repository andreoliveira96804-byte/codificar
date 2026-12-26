"""Testes do motor com dados simulados, onde a resposta certa é conhecida.   python testes.py"""
import motor as m  # antes do numpy: fixa 1 thread por operação
import numpy as np

T, N = 700, 120
rng = np.random.default_rng(7)


def simula(reversao, seed):
    """Retornos = 3 fatores comuns + parte própria; com reversao=True o preço próprio segue um OU."""
    g = np.random.default_rng(seed)
    F = g.normal(0, .01, (T, 3)) * [1, .5, .4]
    B = np.c_[g.normal(1, .3, N), g.normal(0, .8, (N, 2))]
    if reversao:
        X = np.zeros((T, N))
        for t in range(1, T):
            X[t] = .85 * X[t - 1] + g.normal(0, .012, N)
        e = np.diff(X, axis=0, prepend=0)
    else:
        e = g.normal(0, .012, (T, N))
    R = F @ B.T + e
    R[0] = np.nan
    return R


def roda(R, **k):
    ok = np.ones(R.shape, bool)
    Fz = m.fatores(R, ok)
    E = m.residuos(R, Fz)
    W, _ = m.pesos(R, Fz, E, {"v": (3, 1.25, .25)})
    return W["v"], Fz, E


INI = m.JAN_CORR + m.L + 1

# 1) o AR(1) recupera parâmetros OU conhecidos, e confere com uma regressão "de livro"
X = np.zeros(20001)
for t in range(1, len(X)):
    X[t] = .3 + .9 * X[t - 1] + rng.normal(0, .5)
eps = np.diff(X, prepend=0)[:, None]
s, r2, b = m.sinal_ou(eps)
s_teo = (X[-1] - 3) / np.sqrt(.25 / (1 - .81))
assert abs(b[0] - .9) < .02 and abs(s[0] - s_teo) < .1
e30 = rng.normal(0, .01, (30, 1))
s, r2, b = m.sinal_ou(e30)
x = np.cumsum(e30[:, 0])
b1, a1 = np.polyfit(x[:-1], x[1:], 1)
res = x[1:] - a1 - b1 * x[:-1]
if 0 < b1 < 1:
    assert np.isclose(s[0], (x[-1] - a1 / (1 - b1)) / np.sqrt(res.var() / (1 - b1 ** 2)))
assert np.isclose(r2[0], np.corrcoef(x[:-1], x[1:])[0, 1] ** 2)
print("1 ok  estimação OU")

# 2) regra do slide
assert m.regra(np.array([2, -2, 1, -2, np.nan]), np.array([.9, .9, .9, .1, .9]), 1.25, .25).tolist() == [-1, 1, 0, 0, 0]
print("2 ok  regra de limiar")

# 3) carteira: |w| soma 1, neutra aos fatores estimados, e w_R'R = w_eps'eps (a carteira de ações replica os resíduos)
R = simula(True, 1)
w, Fz, E = roda(R)
t, u, W, B = Fz[200]
sg, rr, _ = m.sinal_ou(E[3][t - m.L:t][:, u])
we = m.regra(sg, rr, 1.25, .25)
wr = we - W[:, :3] @ (B[3].T @ we)
assert np.isclose(np.abs(w[t]).sum(), 1, atol=1e-5) and np.isclose(wr @ R[t, u], we @ E[3][t, u])
print("3 ok  carteira replica os resíduos")

# 4) sem olhar o futuro: trocar todos os dados de t0 em diante não muda nenhum peso até t0
t0 = 500
R2 = R.copy()
R2[t0:] = rng.normal(0, .05, R2[t0:].shape)
w2, _, _ = roda(R2)
assert np.array_equal(w[:t0 + 1], w2[:t0 + 1]) and not np.array_equal(w[t0 + 1:], w2[t0 + 1:])
print("4 ok  sem viés de futuro")

# 5) implementação literal (matriz Phi do slide 8, kappa/mu/sigma explícitos) dá os mesmos pesos
def phi(t):
    X = R[t - 252:t]
    Q = np.linalg.eigh(np.corrcoef(X.T))[1][:, -3:] / X.std(0)[:, None]
    F = X[-60:] @ Q
    return np.eye(N) - np.linalg.solve(F.T @ F, F.T @ X[-60:]).T @ Q.T


for t in (290, 420, 650):
    eps = np.array([phi(s) @ R[s] for s in range(t - 30, t)])
    we = np.zeros(N)
    for j in range(N):
        X = np.cumsum(eps[:, j])
        b, a = np.polyfit(X[:-1], X[1:], 1)
        e = X[1:] - a - b * X[:-1]
        if 0 < b < 1 and 1 - e.var() / X[1:].var() > .25:
            kappa, mu = -np.log(b), a / (1 - b)
            sigma = np.sqrt(e.var() * 2 * kappa / (1 - b * b))
            razao = (X[-1] - mu) / (sigma / np.sqrt(2 * kappa))
            we[j] = -1 if razao > 1.25 else 1 if razao < -1.25 else 0
    ref = phi(t).T @ we
    assert np.allclose(ref / np.abs(ref).sum(), w[t], atol=1e-6)
print("5 ok  confere com a implementação literal")

# 6) ganha quando a reversão existe; fica perto de zero em ruído puro
rev = m.metricas(m.resultado(w, R, INI)["bruto"])["sharpe"]
nulos = []
for sd in range(20, 28):
    Rn = simula(False, sd)
    nulos.append(m.metricas(m.resultado(roda(Rn)[0], Rn, INI)["bruto"])["sharpe"])
print(f"6     Sharpe com reversão simulada = {rev:.1f}; em ruído puro, média = {np.mean(nulos):.2f} (8 simulações, erro ±{np.std(nulos)/8**.5:.2f})")
assert rev > 5 and abs(np.mean(nulos)) < 3 * np.std(nulos) / 8 ** .5 + .3
print("6 ok")
