"""Backtest da regra Ornstein-Uhlenbeck + limiar (slides 11, 16, 19, 25 e 52 de Pelger et al.).

Uso:  python backtest.py [pasta_dados]      (antes: python baixar_dados.py)
"""
import motor as m  # antes do numpy: fixa 1 thread por operação de álgebra
import json
import pickle
import sys
from pathlib import Path

import numpy as np
import pandas as pd

import painel

AQUI = Path(__file__).parent
SAIDA = AQUI / "resultados"
# Configuração principal, fixada ANTES de ver resultados: valores "Chosen" do slide 52 e K = 5 (destaque dos slides)
K0, C0, R20 = 5, 1.25, 0.25
# Slide 19, linha OU+Thresh, coluna PCA (2002-2016, sem custos): K -> (Sharpe, retorno, volatilidade)
SLIDE = {0: (-.18, -.024, .133), 1: (.21, .021, .104), 3: (.77, .052, .068), 5: (.73, .044, .061),
         8: (.87, .044, .051), 10: (.63, .029, .046), 15: (.62, .024, .038)}


def carrega(raiz):
    arq = raiz / "painel.pkl"
    fontes = [AQUI / "painel.py", AQUI / "cisoes.json"]
    if arq.exists() and arq.stat().st_mtime > max(f.stat().st_mtime for f in fontes):
        return pickle.loads(arq.read_bytes())
    P = painel.monta(raiz)
    P["rf"] = painel.juros_diarios(raiz / "ff5.zip", P["dias"])
    arq.write_bytes(pickle.dumps(P))
    return P


def spy(raiz, dias):
    """Retorno total diário do SPY (fundo que segue o S&P 500), só como referência."""
    dv = {x["ex_dividend_date"]: x["cash_amount"] for x in json.loads((raiz / "dividends.json").read_text())
          if x["ticker"] == "SPY"}
    c = []
    for d in dias:
        z = np.load(raiz / "grouped" / f"{d}.npz")
        c.append(z["c"][z["t"] == "SPY"][0])
    c = np.array(c)
    return np.r_[0, (c[1:] + [dv.get(d, 0) for d in dias[1:]]) / c[:-1] - 1]


def roda(P, U, variantes, intercepto=False):
    R = P["R"] - P["rf"][:, None]                 # retorno em excesso à taxa livre de risco
    ok = U[P["mes_do_dia"]]
    Fz = m.fatores(R, ok, intercepto)
    E = m.residuos(R, Fz)
    W, n = m.pesos(R, Fz, E, variantes)
    return W, n, E


def ic_sharpe(x, n=2000, bloco=21, semente=1):
    """Intervalo de 95% do Sharpe por bootstrap em blocos de ~1 mês (reamostra o histórico)."""
    g = np.random.default_rng(semente)
    k = len(x) // bloco + 1
    ini = g.integers(0, len(x) - bloco, (n, k))
    am = x[(ini[:, :, None] + np.arange(bloco)).reshape(n, -1)[:, :len(x)]]
    return np.percentile(np.sqrt(252) * am.mean(1) / am.std(1), [2.5, 97.5])


def custos(W, Rp, ini, ks=(K0, 10), niveis=(0, 1, 2, 5)):
    """Retorno anual líquido conforme o custo por giro, em pontos-base (pb; 1 pb = 0,01%)."""
    out = {}
    for k in ks:
        r = m.resultado(W[f"K={k}"], Rp, ini)
        out[f"K={k}"] = {f"{c} pb": 252 * (r["bruto"] - c / 1e4 * r["giro"] - m.CUSTO_VENDIDO * r["vendido"]).mean() for c in niveis}
        out[f"K={k}"]["equilíbrio (pb)"] = 1e4 * (r["bruto"] - m.CUSTO_VENDIDO * r["vendido"]).mean() / r["giro"].mean()
    return pd.DataFrame(out).T


def grafico(D, T, arq):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.dates import DateFormatter, YearLocator
    from matplotlib.ticker import FuncFormatter

    AZUL, LARANJA, TINTA, TINTA2, GRADE = "#257de0", "#f47230", "#191919", "#666666", "#e4e4e4"
    plt.rcParams.update({"font.family": "DejaVu Sans", "font.size": 10, "text.color": TINTA,
                         "axes.edgecolor": GRADE, "xtick.color": TINTA2, "ytick.color": TINTA2})
    pct = FuncFormatter(lambda v, _: f"{v:+.0f}%".replace("+0%", "0%"))
    fig, (a, b) = plt.subplots(1, 2, figsize=(12, 5.4), gridspec_kw={"width_ratios": [1.3, 1]})
    fig.subplots_adjust(left=.06, right=.975, top=.665, bottom=.13, wspace=.48)
    for ax in (a, b):
        ax.grid(axis="y", color=GRADE, lw=1)
        ax.set_axisbelow(True)
        ax.spines[["top", "right", "left"]].set_visible(False)
        ax.tick_params(length=0)
        ax.yaxis.set_major_formatter(pct)

    for col, cor, nome in (("bruto", AZUL, "Antes dos custos"), ("liquido", LARANJA, "Depois dos custos")):
        y = 100 * ((1 + D[col]).cumprod() - 1)
        a.plot(D.index, y, color=cor, lw=2, solid_capstyle="round", solid_joinstyle="round")
        a.plot(D.index[-1], y.iloc[-1], "o", ms=8, color=cor, mec="white", mew=2, clip_on=False)
        a.annotate(f"{nome}\n{y.iloc[-1]:+.1f}%".replace(".", ","), (D.index[-1], y.iloc[-1]), xytext=(12, 0),
                   textcoords="offset points", ha="left", va="center", annotation_clip=False)
    a.axhline(0, color=TINTA2, lw=1)
    a.set_ylim(-45, 10)
    a.set_xlim(D.index[0], D.index[-1])
    a.xaxis.set_major_locator(YearLocator())
    a.xaxis.set_major_formatter(DateFormatter("jan/%Y"))
    a.set_title("Retorno acumulado, configuração principal (K = 5)", loc="left", fontsize=11, pad=30)

    x = np.arange(len(m.KS))
    g, l = (100 * T.loc[[f"K={k}" for k in m.KS], c].values for c in ("retorno_bruto", "retorno_liq"))
    b.vlines(x, l, g, color="#c9c9c9", lw=2, zorder=1)
    for y, cor, nome in ((g, AZUL, "Antes dos custos"), (l, LARANJA, "Depois dos custos")):
        b.plot(x, y, "o", ms=10, color=cor, mec="white", mew=2, label=nome)
    b.axhline(0, color=TINTA2, lw=1, zorder=0)
    b.set_xticks(x, m.KS)
    b.set_ylim(-15, 5)
    b.set_yticks([-15, -10, -5, 0, 5])
    b.set_xlim(-.4, len(x) - .6)
    b.set_xlabel("K = nº de fatores comuns removidos de cada ação", color=TINTA2)
    b.set_title("Retorno por ano, para cada K dos slides", loc="left", fontsize=11, pad=30)
    b.legend(loc="lower left", bbox_to_anchor=(-.04, .99), ncol=2, frameon=False, handletextpad=.2, columnspacing=1.2)

    fig.text(.06, .94, "A regra empata antes dos custos e perde cerca de 12% ao ano depois deles", fontsize=15, weight="bold")
    fig.text(.06, .865, f"Regra Ornstein-Uhlenbeck com limiar 1,25 (slides 11 e 52), ações dos EUA, {D.index[0]:%d/%m/%Y} a {D.index[-1]:%d/%m/%Y}.\n"
             "Custos do slide 25: 0,05% sobre tudo que é comprado ou vendido, mais 0,01% ao dia sobre a parte vendida a descoberto.",
             color=TINTA2, va="center", linespacing=1.5)
    fig.savefig(arq, dpi=170, facecolor="white")


def main():
    raiz = Path(sys.argv[1]) if len(sys.argv) > 1 else AQUI / "dados"
    SAIDA.mkdir(exist_ok=True)
    P = carrega(raiz)
    dias, rf = P["dias"], P["rf"]
    ini = 1 + m.JAN_CORR + m.L                    # 1º dia com 252 dias de correlação + 30 de resíduos
    U = painel.universo(P)
    Rp = P["Rpos"] - rf[:, None]
    print(f"período testado: {dias[ini]} a {dias[-1]}  ({len(dias) - ini} pregões)")

    grade = {f"K={k}": (k, C0, R20) for k in m.KS}
    grade |= {f"c={c} R2>{r}": (K0, c, r) for c in (1.0, 1.25, 1.5) for r in (0.0, .25, .5, .75)}
    W, n, _ = roda(P, U, grade)
    linhas = {}

    def anota(nome, w, R=Rp, atraso=0):
        r = m.resultado(w, R, ini, atraso)
        b, l = m.metricas(r["bruto"]), m.metricas(r["liquido"])
        linhas[nome] = dict(retorno_bruto=b["retorno"], vol=b["vol"], sharpe_bruto=b["sharpe"], t_bruto=b["t"],
                            retorno_liq=l["retorno"], sharpe_liq=l["sharpe"], t_liq=l["t"], queda_max_liq=l["queda_max"],
                            acum_liq=l["acum"], giro_dia=r["giro"].mean(), vendido=r["vendido"].mean())
        return r

    res = {k: anota(k, w) for k, w in W.items()}
    base = f"K={K0}"
    # execução mais realista: calcula o sinal no fechamento e só negocia na abertura / no fechamento seguinte
    res["abertura"] = anota("executa na abertura seguinte", W[base], P["Roo"] - rf[:, None])
    res["fechamento"] = anota("executa no fechamento seguinte", W[base], Rp, 1)
    W2, n2, _ = roda(P, painel.universo(P, top=550), {"v": (K0, C0, R20)})
    res["top550"] = anota("universo: 550 maiores", W2["v"])
    W3, _, _ = roda(P, U, {"v": (K0, C0, R20)}, intercepto=True)
    anota("betas com intercepto", W3["v"])

    T = pd.DataFrame(linhas).T
    T.to_csv(SAIDA / "tabela_completa.csv", float_format="%.5f", index_label="variante")
    pd.options.display.width = 220
    T["sharpe_slide19"] = [SLIDE[int(v[2:])][0] if v.startswith("K=") else np.nan for v in T.index]
    print(T.round(3).to_string())
    r = res[base]
    print("ações no universo (média):", round(U[P["mes_do_dia"][ini:]].sum(1).mean()),
          "| sinais por dia (média):", round(n[base][ini:].mean()))
    print("IC 95% do Sharpe: bruto", ic_sharpe(r["bruto"]).round(2), "líquido", ic_sharpe(r["liquido"]).round(2))
    s = spy(raiz, dias)[ini:]
    D = pd.DataFrame({"bruto": r["bruto"], "liquido": r["liquido"], "giro": r["giro"], "vendido": r["vendido"],
                      "liquida_exp": r["liquida_exp"], "spy": s, "rf": rf[ini:]}, index=pd.to_datetime(dias[ini:]))
    for k in m.KS:
        D[f"bruto_K{k}"] = res[f"K={k}"]["bruto"]
    D.drop(columns=["spy", "rf"]).to_csv(SAIDA / "retornos_diarios.csv", float_format="%.7f", index_label="dia")
    ano = D.groupby(D.index.year)
    print(pd.DataFrame({"bruto": ano.bruto.apply(lambda x: (1 + x).prod() - 1), "liquido": ano.liquido.apply(lambda x: (1 + x).prod() - 1),
                        "sharpe_bruto": ano.bruto.apply(lambda x: m.metricas(x.values)["sharpe"]),
                        "sharpe_liq": ano.liquido.apply(lambda x: m.metricas(x.values)["sharpe"]),
                        "spy": ano.spy.apply(lambda x: (1 + x).prod() - 1)}).round(3).to_string())
    print("correlação com o SPY:", round(np.corrcoef(r["bruto"], s)[0, 1], 3), "| SPY Sharpe:", round(m.metricas(s - rf[ini:])["sharpe"], 2))
    print("retorno líquido por ano conforme o custo por giro:")
    Q = custos(W, Rp, ini)
    Q.to_csv(SAIDA / "sensibilidade_custos.csv", float_format="%.5f", index_label="variante")
    print(Q.round(4).to_string())
    print("juros livres de risco no período (ao ano):", round(252 * rf[ini:].mean(), 4))
    grafico(D, T, SAIDA / "resultado.png")


if __name__ == "__main__":
    main()
