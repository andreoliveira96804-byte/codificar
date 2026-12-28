"""Séries de referência (RF, SPY, fatores), métricas e inferência."""
from __future__ import annotations

import io
import re

import numpy as np
import pandas as pd
import statsmodels.api as sm

from .caminhos import EXTERNOS

AF = 252


# ------------------------------------------------------------------ séries externas
def _csv_french(arq: str, digitos: int) -> pd.DataFrame:
    linhas = (EXTERNOS / arq).read_text(encoding="latin-1").splitlines()
    cab = next(i for i, l in enumerate(linhas) if l.startswith(",") and len(l) > 2)
    corpo = []
    for l in linhas[cab + 1:]:
        if not re.match(rf"^\s*\d{{{digitos}}}\s*,", l):
            break
        corpo.append(l)
    d = pd.read_csv(io.StringIO("\n".join([linhas[cab].replace(",", "data,", 1), *corpo])), dtype={"data": str})
    d.columns = [c.strip() for c in d.columns]
    return d


def serie_rf(datas: np.ndarray) -> tuple[np.ndarray, pd.DataFrame]:
    """RF por pregão (fração). Mensal de Kenneth French repartido; meses não publicados pelo T-bill de 4 semanas (FRED)."""
    from .calendario import pregoes_por_mes
    f = _csv_french("F-F_Research_Data_Factors.csv", 6).set_index("data").RF / 100
    tb = pd.read_csv(EXTERNOS / "DTB4WK.csv", na_values=".")
    tb.columns = ["data", "v"]
    tb = tb.dropna()
    n_mes = pregoes_por_mes()
    out, linhas = np.zeros(len(datas)), []
    mes = np.array([d[:7] for d in datas])
    for m in np.unique(mes):
        chave = m.replace("-", "")
        if chave in f.index:
            rm, fonte = float(f[chave]), "Kenneth French (mensal)"
        else:
            v = float(tb[tb.data < f"{m}-01"].v.iloc[-1])                    # desconto anual em %, conhecido antes do mês
            r28 = 1 / (1 - v / 100 * 28 / 360) - 1
            rm = (1 + r28) ** (pd.Period(m).days_in_month / 28) - 1
            fonte = "FRED DTB4WK (T-bill de 4 semanas)"
        out[mes == m] = (1 + rm) ** (1 / n_mes[m]) - 1
        linhas.append(dict(mes=m, rf_mensal=rm, pregoes=int(n_mes[m]), fonte=fonte))
    return out, pd.DataFrame(linhas)


def fatores(datas: np.ndarray) -> pd.DataFrame:
    """Mkt-RF, SMB, HML e Mom diários (fração), alinhados aos pregões; NaN depois do último dia publicado."""
    a = _csv_french("F-F_Research_Data_Factors_daily.csv", 8).set_index("data")[["Mkt-RF", "SMB", "HML"]]
    b = _csv_french("F-F_Momentum_Factor_daily.csv", 8).set_index("data")[["Mom"]]
    d = a.join(b).astype(float) / 100
    d.index = [f"{x[:4]}-{x[4:6]}-{x[6:]}" for x in d.index]
    return d.reindex(datas)


def vix(datas: np.ndarray) -> np.ndarray:
    v = pd.read_csv(EXTERNOS / "VIX_History.csv")
    v["data"] = pd.to_datetime(v.DATE, format="%m/%d/%Y").dt.strftime("%Y-%m-%d")
    return v.set_index("data").CLOSE.astype(float).reindex(datas).to_numpy()


# ------------------------------------------------------------------ referências
def retorno_spy(spy: pd.DataFrame) -> np.ndarray:
    """Retorno total diário do SPY (fechamento a fechamento, com provento na data ex)."""
    return ((spy.C + spy.D) / spy.C.shift() - 1).to_numpy()


def spy_comprado(spy: pd.DataFrame, ini: int, fim: int, custo: float) -> np.ndarray:
    """Compra na abertura de ini+1, vende no fechamento de fim. Retornos de ini+1..fim."""
    r = retorno_spy(spy)[ini + 1:fim + 1].copy()
    r[0] = spy.C[ini + 1] / (spy.O[ini + 1] * (1 + custo)) - 1
    r[-1] = (1 + r[-1]) * (1 - custo) - 1
    return r


def referencia_exposicao(w: np.ndarray, r_spy: np.ndarray, rf: np.ndarray, custo: float) -> np.ndarray:
    """w[k-1] em SPY e o resto em caixa; rebalanceia a cada fechamento, pagando custo sobre |Δw|.

    ``w`` tem um elemento a mais que os retornos: w[0] é o peso no fechamento inicial.
    """
    out = np.zeros(len(r_spy))
    for i in range(len(r_spy)):
        bruto = w[i] * r_spy[i] + (1 - w[i]) * rf[i]
        antes = w[i] * (1 + r_spy[i]) / (1 + bruto)
        out[i] = (1 + bruto) * (1 - custo * abs(w[i + 1] - antes)) - 1
    return out


# ------------------------------------------------------------------ métricas
def sharpe(ex: np.ndarray) -> float:
    s = np.std(ex, ddof=1)
    return float(np.sqrt(AF) * ex.mean() / s) if s > 1e-12 else np.nan


def queda(ret: np.ndarray) -> tuple[float, int, int]:
    """Drawdown máximo, maior número de pregões abaixo do pico e posição do fundo."""
    v = np.r_[1.0, np.cumprod(1 + ret)]
    pico = np.maximum.accumulate(v)
    dd = v / pico - 1
    fora = maior = 0
    for x in dd < -1e-12:
        fora = fora + 1 if x else 0
        maior = max(maior, fora)
    return float(dd.min()), maior, int(dd.argmin())


def metricas_serie(ret: np.ndarray, rf: np.ndarray) -> dict:
    ex = ret - rf
    n = len(ret)
    total = float(np.prod(1 + ret) - 1)
    cagr = (1 + total) ** (AF / n) - 1
    dd, dur, _ = queda(ret)
    baixo = np.sqrt(np.mean(np.minimum(ex, 0) ** 2))
    return dict(pregoes=n, retorno_total=total, cagr=cagr, vol_anual=float(np.std(ret, ddof=1) * np.sqrt(AF)), sharpe=sharpe(ex),
                sortino=float(np.sqrt(AF) * ex.mean() / baixo) if baixo > 1e-12 else np.nan, drawdown_max=dd, duracao_drawdown=dur,
                calmar=cagr / abs(dd) if dd < 0 else np.nan)


def metricas_operacoes(o: pd.DataFrame) -> dict:
    if len(o) == 0:
        return dict(trades=0)
    r, v = o.ret_liquido.to_numpy(), o.resultado.to_numpy()
    g, q = r[r > 0], r[r <= 0]
    seq = maior = 0
    for x in o.sort_values(["k_saida", "j"]).resultado:
        seq = seq + 1 if x <= 0 else 0
        maior = max(maior, seq)
    top = np.sort(v)[::-1][:10]
    lucro = v.sum()
    ganhos = v[v > 0].sum()
    return dict(trades=len(o), taxa_acerto=float((r > 0).mean()), ganho_medio=float(g.mean()) if len(g) else np.nan,
                perda_media=float(q.mean()) if len(q) else np.nan, razao_ganho_perda=float(g.mean() / abs(q.mean())) if len(g) and len(q) else np.nan,
                expectativa=float(r.mean()), mediana=float(np.median(r)), expectativa_usd=float(v.mean()),
                fator_lucro=float(ganhos / -v[v <= 0].sum()) if (v <= 0).any() and v[v <= 0].sum() < 0 else np.nan, pior_sequencia=int(maior),
                lucro_liquido=float(lucro), dez_maiores=float(top.sum()), dez_maiores_sobre_ganhos=float(top.sum() / ganhos) if ganhos > 0 else np.nan,
                lucro_sem_dez_maiores=float(lucro - top.sum()), administrativas=int((o.motivo == "saida_administrativa_fronteira").sum()),
                terminais=int((o.motivo == "evento_terminal").sum()))


def metricas_carteira(d: pd.DataFrame, o: pd.DataFrame, rf: np.ndarray) -> dict:
    """``d``: diário do simulador (primeira linha = fechamento inicial, em caixa)."""
    ret = d.ret.to_numpy()[1:]
    m = metricas_serie(ret, rf[d.k.to_numpy()[1:]])
    pm = d.patrimonio.to_numpy()[1:].mean()
    anos = len(ret) / AF
    m.update(exposicao_media=float(d.peso_acoes.to_numpy()[1:].mean()), posicoes_media=float(d.n_posicoes.to_numpy()[1:].mean()),
             giro_anual=float((d.compras.sum() + d.vendas.sum()) / 2 / pm / anos), custos_usd=float(d.custos.sum()), juros_usd=float(d.juros.sum()),
             proventos_usd=float(d.proventos.sum()), patrimonio_final=float(d.patrimonio.iloc[-1]), **metricas_operacoes(o))
    return m


# ------------------------------------------------------------------ inferência
def indices_blocos(n: int, bloco: int, reps: int, semente: int) -> np.ndarray:
    """Blocos móveis: posições sorteadas (reps × n), as mesmas para todas as séries."""
    g = np.random.default_rng(semente)
    nb = int(np.ceil(n / bloco))
    ini = g.integers(0, n - bloco + 1, size=(reps, nb))
    return (ini[:, :, None] + np.arange(bloco)).reshape(reps, -1)[:, :n]


def bootstrap_sharpe(ex: np.ndarray, idx: np.ndarray) -> np.ndarray:
    """``ex``: T × S retornos em excesso. Devolve reps × S Sharpes anualizados."""
    out = np.empty((len(idx), ex.shape[1]))
    for a in range(0, len(idx), 1000):
        x = ex[idx[a:a + 1000]]
        out[a:a + 1000] = np.sqrt(AF) * x.mean(1) / x.std(1, ddof=1)
    return out


def holm(p: np.ndarray) -> np.ndarray:
    o = np.argsort(p)
    m = len(p)
    aj = np.maximum.accumulate((m - np.arange(m)) * p[o])
    out = np.empty(m)
    out[o] = np.minimum(aj, 1)
    return out


def inferencia_sharpe(ex: pd.DataFrame, cfg: dict) -> tuple[pd.DataFrame, pd.DataFrame]:
    """IC de cada Sharpe e, contra a primeira coluna (A), diferença, IC percentil, p-valor bilateral centrado e Holm."""
    b = cfg["avaliacao"]["bootstrap"]
    idx = indices_blocos(len(ex), b["bloco"], b["reamostragens"], b["semente"])
    boot = bootstrap_sharpe(ex.to_numpy(), idx)
    q = [(1 - b["ic"]) / 2, 1 - (1 - b["ic"]) / 2]
    hat = np.array([sharpe(ex[c].to_numpy()) for c in ex])
    ics = pd.DataFrame(dict(regra=list(ex), sharpe=hat, ic_inf=np.quantile(boot, q[0], axis=0), ic_sup=np.quantile(boot, q[1], axis=0),
                            erro_padrao=boot.std(0, ddof=1)))
    linhas = []
    base = ex.columns[0]
    for i, c in enumerate(ex.columns[1:], 1):
        d, dh = boot[:, i] - boot[:, 0], hat[i] - hat[0]
        linhas.append(dict(contraste=f"{c}-{base}", dif=dh, ic_inf=np.quantile(d, q[0]), ic_sup=np.quantile(d, q[1]), erro_padrao=d.std(ddof=1),
                           p=(1 + np.sum(np.abs(d - dh) >= abs(dh))) / (len(d) + 1)))
    c = pd.DataFrame(linhas)
    c["p_holm"] = holm(c.p.to_numpy())
    return ics, c


def alfa(ex: np.ndarray, f: pd.DataFrame, lags: int) -> dict:
    """Alfa contra mercado, tamanho, valor e momentum com erros-padrão HAC (Newey–West)."""
    ok = f.notna().all(axis=1).to_numpy()
    r = sm.OLS(ex[ok], sm.add_constant(f[ok].to_numpy())).fit(cov_type="HAC", cov_kwds={"maxlags": lags})
    ic = r.conf_int()[0] * AF
    return dict(alfa_anual=float(r.params[0] * AF), t=float(r.tvalues[0]), p=float(r.pvalues[0]), ic_inf=float(ic[0]), ic_sup=float(ic[1]),
                **{f"beta_{c}": float(b) for c, b in zip(f.columns, r.params[1:])}, r2=float(r.rsquared), pregoes=int(ok.sum()))
