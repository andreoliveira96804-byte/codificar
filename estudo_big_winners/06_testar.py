"""Passo 6: os testes estatísticos.

Pergunta: crescimento de receita e de lucro (já publicados) ajudam a prever o retorno da ação
nos 12 meses seguintes e, em especial, quem vai pelo menos DOBRAR de preço?

As regras abaixo foram fixadas ANTES de olhar os resultados. Mudá-las até "dar certo" é
garimpo de dados (data snooping): acha-se padrão em ruído.
"""
from __future__ import annotations

import glob
import importlib
import json
import warnings
from concurrent.futures import ProcessPoolExecutor

import numpy as np
import pandas as pd
import statsmodels.api as sm
from scipy import stats
from sklearn.metrics import roc_auc_score

from comum import DADOS, RESULTADOS

fim_do_horizonte = importlib.import_module("05_montar_painel").fim_do_horizonte

# ------------------------------------------------------------------ regras fixadas a priori
RECEITA_MIN = 0.25       # crescimento do trimestre sobre um ano antes. Cortes do método CAN SLIM, de William O'Neil:
LUCRO_MIN = 0.25         # receita +25%; lucro de +18% a +25%, conforme a versão (com 20% o resultado é o mesmo)
GANHOU = 1.00            # big winner: retorno total >= +100% em 12 meses
PERDEU = -0.50           # big loser:  retorno total <= -50% em 12 meses
UNIVERSO = dict(preco=5.0, volume=1e6, receita=10e6, financeiros=False)
FAIXAS_RECEITA = [-np.inf, 0, 0.10, 0.25, 0.50, 1.00, np.inf]
NOMES_RECEITA = ["caiu", "0 a 10%", "10 a 25%", "25 a 50%", "50 a 100%", "mais de 100%"]
ORDEM_LUCRO = ["virou prejuízo", "prejuízo maior ou igual", "prejuízo menor", "virou lucro", "lucro caiu",
               "lucro subiu até 25%", "lucro subiu 25% a 100%", "lucro mais que dobrou"]
PREJUIZO = "no prejuízo"  # as três primeiras juntas
# Três réguas para a lista das que dobraram. O estudo usa a última: comprar, segurar 12 meses e ver quanto valia no fim.
# Nas outras, basta ter fechado algum pregão (dia de bolsa aberta) do prazo valendo o dobro. Colunas: a alta e a queda.
PRAZOS = {"60 pregões": ("pico_60p", "fundo_60p"), "90 pregões": ("pico_90p", "fundo_90p"), "12 meses": ("ret_12m", "ret_12m")}
GRUPOS = ["receita e lucro", "só receita", "só lucro", "nenhum dos dois"]
BLOCO = 12               # meses: janelas de 12 meses se sobrepõem, então sorteamos anos inteiros
N_BOOT = 2000
SEMENTE = 20261226


# ------------------------------------------------------------------ amostra
def filtrar(r: pd.DataFrame, preco, volume, receita, financeiros, valor_min=0.0, valor_max=np.inf) -> pd.DataFrame:
    m = (r["preco"] >= preco) & (r["volume_usd"] >= volume) & (r["receita_12m"] >= receita)
    m &= r["cresc_receita_q"].notna() & r["sim_lucro_q"].notna()
    if not financeiros:
        m &= r["setor"] != "banco/seguro/REIT/SPAC"
    if valor_min or np.isfinite(valor_max):
        m &= r["valor_mercado"].between(valor_min, valor_max)
    return r[m].copy()


def lucro_cresceu(x: pd.DataFrame, minimo=LUCRO_MIN, atual="lucro_q", antes="lucro_q_ant", aceita_virada=True) -> pd.Series:
    """Lucro positivo e pelo menos `minimo` acima de um ano antes, ou saiu de prejuízo para lucro."""
    a, p = x[atual], x[antes]
    ok = (a > 0) & (p > 0) & (a >= p * (1 + minimo))
    return ok | ((a > 0) & (p <= 0)) if aceita_virada else ok


def duplo(x: pd.DataFrame, receita=RECEITA_MIN, lucro=LUCRO_MIN, col="cresc_receita_q", **k) -> pd.Series:
    return (x[col] >= receita) & lucro_cresceu(x, lucro, **k)


def preparar(x: pd.DataFrame, ret="ret_12m") -> pd.DataFrame:
    x = x[x[ret].notna()].copy()
    x["ret"] = x[ret]
    x["ganhou"] = (x["ret"] >= GANHOU).astype(float)
    x["perdeu"] = (x["ret"] <= PERDEU).astype(float)
    g = x.groupby("data")
    x["excesso"] = x["ret"] - g["ret"].transform("mean")  # quanto rendeu acima da ação média do mesmo mês
    x["faixa_receita"] = pd.cut(x["cresc_receita_q"], FAIXAS_RECEITA, labels=NOMES_RECEITA, right=False)
    x["faixa_lucro"] = pd.Categorical(x["situacao_lucro_q"], ORDEM_LUCRO, ordered=True)
    rec, luc = x["cresc_receita_q"] >= RECEITA_MIN, lucro_cresceu(x)
    x["grupo"] = pd.Categorical(np.select([rec & luc, rec, luc], GRUPOS[:3], GRUPOS[3]), GRUPOS)
    for novo, col in (("pos_receita", "cresc_receita_q"), ("pos_lucro", "sim_lucro_q"), ("pos_tamanho", "valor_mercado"),
                      ("pos_vol", "vol_anual"), ("pos_mom", "mom_12_1"), ("pos_ps", "p_receita")):
        # posição relativa no mês, de 0 (menor) a 1 (maior); sem dado = meio da fila
        x[novo] = g[col].rank(pct=True).fillna(0.5)
    return x


# ------------------------------------------------------------------ inferência
def ic95(serie) -> tuple[float, float]:
    """Intervalo de confiança de 95% da média, sorteando blocos de 12 meses seguidos (circular).
    Sortear anos inteiros preserva a sobreposição das janelas e evita falsa precisão."""
    y = np.asarray(serie, float)
    n = len(y)
    rng = np.random.default_rng(SEMENTE)
    ini = rng.integers(0, n, (N_BOOT, int(np.ceil(n / BLOCO))))
    idx = ((ini[:, :, None] + np.arange(BLOCO)) % n).reshape(N_BOOT, -1)[:, :n]
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)
        return tuple(float(v) for v in np.nanpercentile(np.nanmean(y[idx], axis=1), [2.5, 97.5]))


def newey_west(serie, defasagens=11) -> dict:
    """Média com estatística t e p-valor corrigidos para meses que se sobrepõem (Newey-West)."""
    y = pd.Series(serie).dropna().to_numpy(float)
    m = sm.OLS(y, np.ones(len(y))).fit(cov_type="HAC", cov_kwds={"maxlags": defasagens, "use_correction": True})
    return {"media": float(m.params[0]), "t": float(m.tvalues[0]), "p": float(m.pvalues[0])}


def medir(serie: pd.Series) -> dict:
    """Pacote padrão para uma série mensal: média, IC 95%, t, p e média por ano."""
    por_ano = serie.groupby(serie.index.year).mean()
    return {**newey_west(serie), "ic": ic95(serie), "meses_positivos": float((serie > 0).mean()),
            "por_ano": {int(a): float(v) for a, v in por_ano.items()}}


def por_mes(x: pd.DataFrame, m, col: str) -> pd.Series:
    return x.loc[m, col].groupby(x.loc[m, "data"]).mean()


# ------------------------------------------------------------------ testes
def tabela(x: pd.DataFrame, grupo: str) -> pd.DataFrame:
    """Resultado por faixa. Cada mês pesa igual, então 2021 (com muitas ações na faixa) não domina."""
    mes = x.groupby(["data", grupo], observed=False).agg(
        n=("ret", "size"), media=("ret", "mean"), mediana=("ret", "median"), ganhou=("ganhou", "mean"),
        perdeu=("perdeu", "mean"), excesso=("excesso", "mean")).reset_index()
    linhas = []
    for nome, d in mes.groupby(grupo, observed=False):
        d, y = d.sort_values("data"), x[x[grupo] == nome]
        li = {"faixa": nome, "empresa_mes": int(d["n"].sum()), "acoes_por_mes": d["n"].mean(),
              "empresas": y["empresa"].nunique(), "empresas_que_dobraram": y.loc[y["ganhou"] == 1, "empresa"].nunique()}
        for c in ("ganhou", "perdeu", "media", "mediana", "excesso"):
            li[c] = d[c].mean()
            li[c + "_min"], li[c + "_max"] = ic95(d[c])
        linhas.append(li)
    return pd.DataFrame(linhas)


def correlacao(x: pd.DataFrame, col: str) -> pd.Series:
    """IC (Information Coefficient): em cada mês, correlação de postos (Spearman) entre o sinal e o retorno.
    +1 = ordena perfeitamente; 0 = não ordena nada; em ações, 0,05 já é considerado bom."""
    y = x[[col, "ret", "data"]].dropna()
    return y.groupby("data")[[col, "ret"]].apply(lambda d: stats.spearmanr(d[col], d["ret"]).statistic)


def fama_macbeth(x: pd.DataFrame, alvo: str, cols: list[str]) -> dict:
    """Uma regressão por mês; depois a média dos coeficientes. As variáveis vão de 0 a 1 (posição na
    fila do mês), então o coeficiente é a diferença esperada entre a empresa do topo e a do fundo."""
    datas, coefs, r2 = [], [], []
    for d, g in x.groupby("data"):
        A = np.column_stack([np.ones(len(g))] + [g[c].to_numpy(float) for c in cols])
        y = g[alvo].to_numpy(float)
        b = np.linalg.lstsq(A, y, rcond=None)[0]
        datas.append(d); coefs.append(b[1:]); r2.append(1 - ((y - A @ b) ** 2).sum() / ((y - y.mean()) ** 2).sum())
    C = pd.DataFrame(coefs, index=pd.DatetimeIndex(datas), columns=cols)
    return {"coeficientes": {c: medir(C[c]) for c in cols}, "r2_medio": float(np.mean(r2))}


def pareado_por_volatilidade(x: pd.DataFrame, m: pd.Series, col: str) -> pd.Series:
    """Diferença contra ações da MESMA faixa de volatilidade (décimos) no mesmo mês."""
    decimo = np.ceil(x["pos_vol"] * 10)
    ref = x.groupby(["data", decimo])[col].transform("mean")
    return (x[col] - ref)[m].groupby(x["data"][m]).mean()


def placebo(x: pd.DataFrame, n=2000) -> dict:
    """Entrega a cada empresa o histórico de crescimento de OUTRA empresa sorteada, n vezes.
    Se o resultado real fosse sorte, ele cairia no meio dos resultados embaralhados."""
    datas, emp = np.sort(x["data"].unique()), np.sort(x["cik"].unique())
    i, j = np.searchsorted(datas, x["data"].to_numpy()), np.searchsorted(emp, x["cik"].to_numpy())

    def mat(v):
        m = np.zeros((len(datas), len(emp)))
        m[i, j] = np.asarray(v, float)
        return m

    tem, S = mat(np.ones(len(x))), mat(x["grupo"] == GRUPOS[0])
    alvos = {c: mat(x[c] - x.groupby("data")[c].transform("mean")) for c in ("excesso", "ganhou", "perdeu")}

    def estat(s):
        ok = s * tem
        return [float(((ok * a).sum(1) / ok.sum(1)).mean()) for a in alvos.values()]

    rng = np.random.default_rng(SEMENTE)
    real, falso = estat(S), np.array([estat(S[:, rng.permutation(len(emp))]) for _ in range(n)])
    return {c: {"real": real[k], "faixa_95_do_acaso": [float(v) for v in np.percentile(falso[:, k], [2.5, 97.5])],
                "maior_do_acaso": float(np.abs(falso[:, k]).max()),
                "p": float((np.abs(falso[:, k]) >= abs(real[k])).mean()), "sorteios": n} for k, c in enumerate(alvos)}


def fora_da_amostra(x: pd.DataFrame) -> dict:
    """Ajusta um modelo logístico no passado e mede no futuro, com 12 meses de intervalo entre os dois
    para que nenhum desfecho do treino encoste no teste.
    AUC (Area Under the Curve): chance de o modelo dar nota maior a quem dobrou do que a quem não dobrou.
    0,50 = cara ou coroa; 1,00 = perfeito."""
    x = x.assign(curva_receita=(x["pos_receita"] - 0.5) ** 2, criterio=(x["grupo"] == GRUPOS[0]).astype(float))
    cresc, risco = ["pos_receita", "curva_receita", "pos_lucro", "criterio"], ["pos_vol", "pos_tamanho", "pos_mom", "pos_ps"]
    treino, teste = x[x["data"] <= "2022-11-30"], x[x["data"] >= "2023-12-01"]
    saida = {"treino": f"{treino.data.min():%Y-%m} a {treino.data.max():%Y-%m}",
             "teste": f"{teste.data.min():%Y-%m} a {teste.data.max():%Y-%m}"}
    for alvo in ("ganhou", "perdeu"):
        for nome, cols in (("só crescimento", cresc), ("só risco", risco), ("crescimento + risco", cresc + risco)):
            m = sm.Logit(treino[alvo], sm.add_constant(treino[cols].astype(float))).fit(disp=0)
            q = teste.assign(nota=m.predict(sm.add_constant(teste[cols].astype(float))))
            auc = q.groupby("data")[[alvo, "nota"]].apply(
                lambda d: roc_auc_score(d[alvo], d["nota"]) if 0 < d[alvo].sum() < len(d) else np.nan)
            topo = q[q.groupby("data")["nota"].rank(pct=True) > 0.9]
            saida[f"{alvo} | {nome}"] = {"auc": float(auc.mean()), "taxa_nos_10%_de_maior_nota": float(por_mes(topo, topo.index, alvo).mean()),
                                        "taxa_base": float(por_mes(q, q.index, alvo).mean())}
    return saida


def indice_sp500() -> pd.Series:
    """Retorno total do SPY, o fundo que replica o S&P 500 (as 500 maiores empresas dos EUA)."""
    partes = []
    arq = DADOS / "dolthub" / "ohlcv.parquet"
    if arq.exists():
        o = pd.read_parquet(arq, columns=["data", "ticker", "fechamento"], filters=[("ticker", "==", "SPY")])
        partes.append(o[o["data"] < "2021-12-27"].set_index("data")["fechamento"])
    linhas = {}
    for f in sorted((DADOS / "precos" / "bruto").glob("*.parquet")):
        b = pd.read_parquet(f, columns=["ticker", "fechamento"], filters=[("ticker", "==", "SPY")])
        if len(b):
            linhas[pd.Timestamp(f.stem)] = b["fechamento"].iloc[0]
    s = pd.concat(partes + [pd.Series(linhas)]).sort_index()
    s = s[~s.index.duplicated()]
    fs = sorted(glob.glob(str(DADOS / "eventos" / "dividendos_*.parquet")))
    d = pd.concat([pd.read_parquet(f, columns=["ticker", "ex_dividend_date", "cash_amount"], filters=[("ticker", "==", "SPY")])
                   for f in fs]).drop_duplicates()
    div = pd.Series(d["cash_amount"].to_numpy(), index=pd.to_datetime(d["ex_dividend_date"])).groupby(level=0).sum()
    return ((s + div.reindex(s.index).fillna(0)) / s.shift()).fillna(1).cumprod()


def carteiras_mes_a_mes(x: pd.DataFrame, spy: pd.Series) -> pd.DataFrame:
    """Simula: todo fim de mês compra as ações do grupo em partes iguais e segura 12 meses.
    A carteira do mês é a média das 12 compras ativas. Cada mês entra uma vez só: é o teste mais duro."""
    p = pd.read_parquet(DADOS / "diario.parquet", columns=["data", "pid", "idx_total"])
    p = p[p["data"] >= pd.Timestamp("2019-05-01")]
    meses = importlib.import_module("05_montar_painel").fins_de_mes(np.sort(p["data"].unique()))
    meses = meses[meses >= pd.Timestamp("2019-06-01")]
    W = p.pivot(index="data", columns="pid", values="idx_total").ffill().reindex(meses)
    col, M = {c: k for k, c in enumerate(W.columns)}, W.to_numpy()

    def segurar(m):
        ret: dict = {}
        for d, h in x[m].groupby("data"):
            k0, c = meses.get_loc(d), [col[a] for a in h["pid"]]
            v = (M[k0:k0 + 13, c] / M[k0, c]).mean(1)
            for j in range(1, len(v)):
                ret.setdefault(meses[k0 + j], []).append(v[j] / v[j - 1] - 1)
        return pd.Series({k: np.mean(v) for k, v in ret.items()}).sort_index()

    s = spy.reindex(meses)
    r = {g: segurar(x["grupo"] == g) for g in GRUPOS}
    r["ação média"] = segurar(pd.Series(True, index=x.index))
    r["S&P 500"] = (s / s.shift() - 1).iloc[1:]
    return pd.DataFrame(r).dropna()


def resumo_carteiras(S: pd.DataFrame) -> dict:
    out = {}
    for c in S:
        q = np.r_[1, (1 + S[c]).cumprod()]
        out[c] = {"retorno_anual": q[-1] ** (12 / len(S)) - 1, "volatilidade_anual": S[c].std() * 12 ** 0.5,
                  "pior_queda": (q / np.maximum.accumulate(q) - 1).min(), "um_dolar_virou": q[-1]}
    for a, b in ((GRUPOS[0], "ação média"), (GRUPOS[0], "S&P 500"), ("ação média", "S&P 500"), (GRUPOS[1], "ação média")):
        t = newey_west(S[a] - S[b], 3)
        out[f"{a} menos {b}"] = {"diferenca_anual": t["media"] * 12, "t": t["t"], "p": t["p"]}
    return out


def sorteio_de_carteiras(x: pd.DataFrame, k=1000) -> list[dict]:
    """Quem compra poucas ações do grupo bate a média? Sorteia carteiras de vários tamanhos."""
    rng, saida = np.random.default_rng(SEMENTE), []
    for n in (5, 10, 20, 30, 50):
        a, b = [], []
        for _, h in x.groupby("data"):
            r1, r0 = h.loc[h["grupo"] == GRUPOS[0], "ret"].to_numpy(), h["ret"].to_numpy()
            for alvo, r in ((a, r1), (b, r0)):
                pos = rng.random((k, len(r))).argpartition(min(n, len(r) - 1), axis=1)[:, :n]
                alvo.append((r[pos].mean(1) > r0.mean()).mean())
        saida.append({"acoes_na_carteira": n, "criterio_bate_a_media": float(np.mean(a)), "sorteio_geral_bate_a_media": float(np.mean(b))})
    return saida


# ------------------------------------------------------------------ robustez: tentativas de derrubar o resultado
_R: pd.DataFrame | None = None


def _com_excesso(y: pd.DataFrame, chaves=("data",)) -> pd.DataFrame:
    return y.assign(excesso=y["ret"] - y.groupby(list(chaves))["ret"].transform("mean"))


def cenarios() -> dict:
    """nome -> função que devolve (amostra, máscara do critério)."""
    def base(**k):
        ret = k.pop("ret", "ret_12m")
        return preparar(filtrar(_R[_R[ret].notna()], **{**UNIVERSO, **k}), ret)

    def var(**k):
        x = base()
        return x, duplo(x, **k)

    def uni(**k):
        x = base(**k)
        return x, duplo(x)

    def corte(f):
        x = _com_excesso(base().pipe(f))
        return x, duplo(x)

    def contra(*chaves):
        x = base()
        x = _com_excesso(x.assign(decimo_vol=np.ceil(x["pos_vol"] * 10), quinto_tam=np.ceil(x["pos_tamanho"] * 5),
                                  quinto_mom=np.ceil(x["pos_mom"] * 5)), ("data", *chaves))
        return x, duplo(x)

    def aparado():
        x = base()
        x["ret"] = np.minimum(x["ret"], x.groupby("data")["ret"].transform(lambda s: s.quantile(0.99)))
        x = _com_excesso(x)
        return x, duplo(x)

    def pior_caso():
        x = base()
        x.loc[x["saiu_da_bolsa"].astype(bool) & ((x["ret"] <= -0.8) | (x["preco_saida"] < 1)), "ret"] = -1.0
        x = _com_excesso(x)
        return x, duplo(x)

    ttm = dict(col="cresc_receita_12m", atual="lucro_12m", antes="lucro_12m_ant")
    return {
        "Resultado principal": var,
        "Medida|Sem contar quem só virou lucro": lambda: var(aceita_virada=False),
        "Medida|Lucro operacional": lambda: var(atual="operacional_q", antes="operacional_q_ant"),
        "Medida|Lucro por ação (LPA)": lambda: var(atual="lpa_q", antes="lpa_q_ant"),
        "Medida|Crescimento em 12 meses, não no trimestre": lambda: var(**ttm),
        "Comparação|Contra ações do mesmo setor": lambda: contra("setor"),
        "Comparação|Contra ações de mesma volatilidade": lambda: contra("decimo_vol"),
        "Comparação|Contra mesmo tamanho e tendência": lambda: contra("quinto_tam", "quinto_mom"),
        "Comparação|Cortando o 1% de altas mais extremas": aparado,
        "Comparação|Expulsas da bolsa valendo zero": pior_caso,
        "Comparação|Cada balanço conta uma única vez": lambda: corte(lambda x: x.sort_values("data").drop_duplicates("adsh")),
        "Universo|Empresas acima de US$ 2 bi": lambda: uni(valor_min=2e9),
        "Universo|Empresas abaixo de US$ 2 bi": lambda: uni(valor_min=1.0, valor_max=2e9),
        "Universo|Giro acima de US$ 10 mi por dia": lambda: uni(volume=10e6),
        "Universo|Preço a partir de US$ 1": lambda: uni(preco=1.0),
        "Universo|Incluindo bancos e REITs": lambda: uni(financeiros=True),
        "Universo|Sem o setor de tecnologia": lambda: corte(lambda x: x[x["setor"] != "tecnologia"]),
        "Período|Sem 2020 (pandemia)": lambda: corte(lambda x: x[x["data"].dt.year != 2020]),
        "Período|Sem 2024 e 2025 (boom de IA)": lambda: corte(lambda x: x[x["data"].dt.year < 2024]),
        "Período|1ª metade (jun/2019 a ago/2022)": lambda: corte(lambda x: x[x["data"] < "2022-09-01"]),
        "Período|2ª metade (set/2022 a nov/2025)": lambda: corte(lambda x: x[x["data"] >= "2022-09-01"]),
        "Horizonte|3 meses": lambda: uni(ret="ret_3m"),
        "Horizonte|6 meses": lambda: uni(ret="ret_6m"),
    }


def rodar_cenario(nome: str) -> dict:
    x, m = cenarios()[nome]()
    m = m.reindex(x.index).fillna(False).astype(bool)
    e = medir(por_mes(x, m, "excesso"))
    tipo, _, rotulo = nome.rpartition("|")
    return {"tipo": tipo or "Principal", "cenario": rotulo, "empresa_mes": int(m.sum()), "excesso": e["media"],
            "min": e["ic"][0], "max": e["ic"][1], "t": e["t"], "p": e["p"],
            "anos_positivos": sum(v > 0 for v in e["por_ano"].values()), "anos": len(e["por_ano"]),
            "dobrou": por_mes(x, m, "ganhou").mean(), "dobrou_todas": por_mes(x, x.index, "ganhou").mean(),
            "perdeu": por_mes(x, m, "perdeu").mean(), "perdeu_todas": por_mes(x, x.index, "perdeu").mean()}


def sensibilidade(x: pd.DataFrame) -> pd.DataFrame:
    """Muda os dois limites. Um platô indica efeito real; um pico isolado indicaria sorte."""
    lim = [0, 0.10, 0.20, 0.25, 0.30, 0.40, 0.50, 0.75, 1.0]
    return pd.DataFrame([{"receita_min": a, "lucro_min": b, "excesso": por_mes(x, duplo(x, a, b), "excesso").mean(),
                          "dobrou": por_mes(x, duplo(x, a, b), "ganhou").mean(), "perdeu": por_mes(x, duplo(x, a, b), "perdeu").mean()}
                         for a in lim for b in lim])


# ------------------------------------------------------------------ material para o relatório
LIMITES = [None, 0, 0.05, 0.10, 0.15, 0.20, 0.25, 0.30, 0.40, 0.50, 0.75, 1.0]  # None = qualquer
TAMANHOS = {"todas": (0.0, np.inf), "até US$ 2 bi": (1.0, 2e9), "acima de US$ 2 bi": (2e9, np.inf)}
DESFECHOS = [("caiu_50", -np.inf, -0.5), ("caiu", -0.5, 0.0), ("subiu", 0.0, 0.5), ("subiu_50", 0.5, 1.0), ("dobrou", 1.0, np.inf)]


def grade_do_testador(x: pd.DataFrame, tamanho: str) -> list[dict]:
    """Todas as combinações que a página interativa permite, já com a estatística pronta.
    A comparação é sempre com a ação média do mesmo tamanho no mesmo mês."""
    if tamanho != "todas":
        x = _com_excesso(x[x["valor_mercado"].between(*TAMANHOS[tamanho], inclusive="left")])
    x = x.sort_values("data")
    datas, mes = np.unique(x["data"].to_numpy(), return_inverse=True)
    anos, n_mes = pd.DatetimeIndex(datas).year, len(datas)
    ret, exc, empresa = x["ret"].to_numpy(), x["excesso"].to_numpy(), x["empresa"].to_numpy()
    # intervalos fechados nas pontas que importam: perdeu = <= -50%; dobrou = >= +100%
    faixa = np.select([ret <= PERDEU, ret < 0, ret < 0.5, ret < GANHOU], [0, 1, 2, 3], 4)
    linhas = []
    for r in LIMITES:
        m_r = np.ones(len(x), bool) if r is None else (x["cresc_receita_q"] >= r).to_numpy()
        for lu in LIMITES:
            for virada in (True, False):
                m = m_r if lu is None else m_r & lucro_cresceu(x, lu, aceita_virada=virada).to_numpy()
                n = np.bincount(mes[m], minlength=n_mes)
                com = n > 0
                media = lambda v: np.bincount(mes[m], v[m], n_mes)[com] / n[com]  # noqa: B023, E731
                e = pd.Series(media(exc), index=pd.DatetimeIndex(datas[com]))
                cortes = np.cumsum(n)[:-1]
                # a linha "qualquer x qualquer" é a própria média: excesso zero por definição, sem teste
                nw, ic = ({"media": 0.0, "p": None}, (0.0, 0.0)) if m.all() else (newey_west(e), ic95(e))
                linhas.append({
                    "tamanho": tamanho, "receita_min": "qualquer" if r is None else f"{r:.0%}", "lucro_min": "qualquer" if lu is None else f"{lu:.0%}",
                    "virada": "sim" if virada else "não", "observacoes": int(m.sum()), "empresas": len(np.unique(empresa[m])),
                    "acoes_por_mes": float(n.mean()), "meses": int(com.sum()),
                    **{nome: float(media((faixa == k).astype(float)).mean()) for k, (nome, _, _) in enumerate(DESFECHOS)},
                    "retorno_medio": float(media(ret).mean()),
                    "retorno_mediano": float(np.mean([np.median(g) for g in np.split(ret[m], cortes) if len(g)])),
                    "excesso": nw["media"], "excesso_min": ic[0], "excesso_max": ic[1], "p": nw["p"],
                    **{f"ano_{a}": float(e[anos[com] == a].mean()) if (anos[com] == a).any() else None for a in sorted(set(anos))}})
    return linhas


def exemplos(x: pd.DataFrame, n=8, valor_min=2e9) -> pd.DataFrame:
    """Os extremos, por regra e não por escolha: uma linha por empresa, no mês de melhor (ou pior) resultado,
    só entre as que já valiam mais de US$ 2 bilhões na data do sinal."""
    x = x[x["valor_mercado"] >= valor_min]
    dentro = x["grupo"] == GRUPOS[0]
    listas = {"acerto": (dentro, False), "erro": (dentro, True), "ficou de fora": (~dentro, False)}
    partes = []
    for tipo, (m, crescente) in listas.items():
        d = x[m].sort_values("ret", ascending=crescente).drop_duplicates("empresa")
        if tipo == "ficou de fora":
            d = d[~d["empresa"].isin(partes[0]["empresa"])]
        partes.append(d.head(n).assign(tipo=tipo))
    c = ["tipo", "ticker", "name", "data", "filed", "cresc_receita_q", "situacao_lucro_q", "cresc_lucro_q", "ret"]
    return pd.concat(partes)[c]


def dobraram(x: pd.DataFrame, ultimo_ticker: pd.Series) -> pd.DataFrame:
    """Todas as empresas que dobraram em cada prazo: uma linha por empresa, no mês de compra que mais rendeu.

    É um olhar para trás: na época ninguém sabia qual seria o melhor mês. Por isso a contagem por faixa
    não mede chance. Quem mede é `cruzar_faixas`, que olha todas as compras, inclusive as que deram errado."""
    partes = []
    for prazo, (alta, _) in PRAZOS.items():
        w = x[x[alta] >= GANHOU]
        d = w.sort_values([alta, "data"], ascending=[False, True]).drop_duplicates("empresa")
        ultimo = d["pid"].map(ultimo_ticker)
        partes.append(d.assign(prazo=prazo, alta=d[alta], meses_que_dobrou=d["empresa"].map(w["empresa"].value_counts()),
                               passou_no_criterio=np.where(d["grupo"] == GRUPOS[0], "sim", "não"), ticker_depois=ultimo.where(ultimo != d["ticker"])))
    return pd.concat(partes)[["prazo", "ticker", "ticker_depois", "name", "data", "filed", "preco", "valor_mercado", "cresc_receita_q", "faixa_receita",
                              "situacao_lucro_q", "cresc_lucro_q", "passou_no_criterio", "alta", "pregoes_ate_dobrar", "ret_12m", "meses_que_dobrou"]]


def cruzar_faixas(x: pd.DataFrame, lista: pd.DataFrame) -> pd.DataFrame:
    """Prazo x receita x lucro. Em cada combinação: quantas empresas da lista das que dobraram e, entre TODAS as
    compras, a fração que dobrou e a que caiu mais da metade (cada mês pesa igual, como no resto do estudo).

    As três situações de prejuízo viram uma: sobre prejuízo não se calcula crescimento."""
    junta = dict.fromkeys(ORDEM_LUCRO[:3], PREJUIZO)
    lucro_x, linhas = x["situacao_lucro_q"].astype(object).replace(junta), []
    for prazo, (alta, queda) in PRAZOS.items():
        y, d = x.assign(ganhou=(x[alta] >= GANHOU).astype(float), perdeu=(x[queda] <= PERDEU).astype(float)), lista[lista["prazo"] == prazo]
        lucro_d = d["situacao_lucro_q"].astype(object).replace(junta)
        for r in ["todas", *NOMES_RECEITA]:
            for lucro in ["todas", PREJUIZO, *ORDEM_LUCRO[3:]]:
                m, n = (((t["faixa_receita"] == r) | (r == "todas")) & ((s == lucro) | (lucro == "todas")) for t, s in ((y, lucro_x), (d, lucro_d)))
                linhas.append({"prazo": prazo, "faixa_receita": r, "faixa_lucro": lucro, "empresas_que_dobraram": int(n.sum()), "compras": int(m.sum()),
                               "ganhou": por_mes(y, m, "ganhou").mean(), "perdeu": por_mes(y, m, "perdeu").mean()})
    return pd.DataFrame(linhas)


def resumo_dos_prazos(x: pd.DataFrame, lista: pd.DataFrame, cruz: pd.DataFrame) -> dict:
    """Para cada prazo: quantas empresas, de que ano eram as compras e o que sobrou da alta no fim dos 12 meses."""
    out = {}
    for prazo, d in lista.groupby("prazo", sort=False):
        w = x[x[PRAZOS[prazo][0]] >= GANHOU]
        c = cruz[(cruz["prazo"] == prazo) & (cruz["faixa_receita"] == "todas") & (cruz["faixa_lucro"] == "todas")].iloc[0]
        out[prazo] = {"empresas": len(d), "compras_que_dobraram": len(w), "ganhou": float(c["ganhou"]), "perdeu": float(c["perdeu"]),
                      "no_criterio": int((d["passou_no_criterio"] == "sim").sum()), "por_ano": {str(k): int(v) for k, v in d["data"].dt.year.value_counts().sort_index().items()},
                      "ainda_o_dobro_em_12m": float((w["ret_12m"] >= GANHOU).mean()), "ret_12m_mediano": float(w["ret_12m"].median())}
    tocou = x.assign(ganhou=(x["pico_12m"] >= GANHOU).astype(float))
    out["em algum momento dos 12 meses"] = {"empresas": int(tocou.loc[tocou["ganhou"] == 1, "empresa"].nunique()), "ganhou": float(por_mes(tocou, x.index, "ganhou").mean())}
    return out


def funil(r: pd.DataFrame) -> list[dict]:
    r = r[r["ret_12m"].notna()]
    etapas, m = [("Ação ordinária em bolsa americana, com 12 meses completos à frente", len(r))], pd.Series(True, index=r.index)
    for nome, regra in (
            ("Balanço entregue à SEC há no máximo 190 dias", r["adsh"].notna()),
            ("Preço de pelo menos US$ 5", r["preco"] >= UNIVERSO["preco"]),
            ("Negocia pelo menos US$ 1 milhão por dia", r["volume_usd"] >= UNIVERSO["volume"]),
            ("Receita de pelo menos US$ 10 milhões em 12 meses", r["receita_12m"] >= UNIVERSO["receita"]),
            ("Fora bancos, seguradoras, REITs e SPACs", r["setor"] != "banco/seguro/REIT/SPAC"),
            ("Crescimento de receita e lucro calculável", r["cresc_receita_q"].notna() & r["sim_lucro_q"].notna())):
        m &= regra
        etapas.append((nome, int(m.sum())))
    return [{"etapa": a, "empresa_mes": b} for a, b in etapas]


# ------------------------------------------------------------------ execução
def executar() -> dict:
    global _R
    RESULTADOS.mkdir(parents=True, exist_ok=True)
    _R = pd.read_parquet(DADOS / "painel.parquet")
    x = preparar(filtrar(_R[_R["ret_12m"].notna()], **UNIVERSO))
    x.to_parquet(DADOS / "amostra.parquet", index=False)
    crit, so_rec = x["grupo"] == GRUPOS[0], x["grupo"] == GRUPOS[1]
    todos = x.index
    out: dict = {"amostra": {
        "empresa_mes": len(x), "empresas": int(x["empresa"].nunique()), "balancos": int(x["adsh"].nunique()),
        "meses": int(x["data"].nunique()), "inicio": f"{x.data.min():%Y-%m-%d}", "fim": f"{x.data.max():%Y-%m-%d}",
        "ultimo_desfecho": f"{fim_do_horizonte(x.data.max(), 12):%Y-%m-%d}", "acoes_por_mes": len(x) / x["data"].nunique(),
        "saiu_da_bolsa": float(x["saiu_da_bolsa"].astype(float).mean()),
        **{f"base_{c}": float(por_mes(x, todos, c).mean()) for c in ("ganhou", "perdeu", "ret")},
        "empresas_que_dobraram": int(x.loc[x["ganhou"] == 1, "empresa"].nunique())}}

    for col in ("grupo", "faixa_receita", "faixa_lucro"):
        t = tabela(x, col)
        t.to_csv(RESULTADOS / f"tabela_{col}.csv", index=False, float_format="%.5f")
        out[col] = json.loads(t.to_json(orient="records", force_ascii=False))
    out["correlacao"] = {c: medir(correlacao(x, c)) for c in ("cresc_receita_q", "sim_lucro_q", "cresc_receita_12m", "sim_lucro_12m")}
    P, C = ["pos_receita", "pos_lucro"], ["pos_tamanho", "pos_vol", "pos_mom", "pos_ps"]
    out["regressao"] = {f"{a} | {n}": fama_macbeth(x, a, c) for a in ("ret", "ganhou", "perdeu")
                        for n, c in (("só crescimento", P), ("com controles", P + C))}
    out["pareado_por_volatilidade"] = {f"{g} | {c}": medir(pareado_por_volatilidade(x, m, c))
                                       for g, m in ((GRUPOS[0], crit), (GRUPOS[1], so_rec)) for c in ("excesso", "ganhou", "perdeu")}
    out["criterio_menos_so_receita"] = {c: medir(por_mes(x, crit, c) - por_mes(x, so_rec, c)) for c in ("ganhou", "perdeu", "ret")}
    out["excesso_por_ano"] = {g: medir(por_mes(x, x["grupo"] == g, "excesso"))["por_ano"] for g in GRUPOS}
    spy = indice_sp500()
    spy12 = pd.Series({d: spy[spy.index <= fim_do_horizonte(d, 12)].iloc[-1] / spy[spy.index <= d].iloc[-1] - 1 for d in sorted(x["data"].unique())})
    out["criterio_menos_sp500"] = {**medir(por_mes(x, crit, "ret") - spy12), "media_sp500": float(spy12.mean()), "media_criterio": float(por_mes(x, crit, "ret").mean())}
    # qual x quando: sem separar por mês, cada sinal pesa igual e 2021 domina
    n = x[crit].groupby("data").size()
    out["sinais_por_mes"] = {f"{d:%Y-%m}": {"n": int(v), "fatia": float(v / (x["data"] == d).sum()), "ret_medio_todas": float(x.loc[x["data"] == d, "ret"].mean())} for d, v in n.items()}
    out["sem_separar_por_mes"] = {"criterio": x.loc[crit, ["ganhou", "perdeu", "ret"]].mean().to_dict(), "todas": x[["ganhou", "perdeu", "ret"]].mean().to_dict()}
    w = x[x["ganhou"] == 1]
    s20 = x["data"].dt.year != 2020
    prej = lambda d: float((d["lucro_q"] <= 0).mean())  # noqa: E731
    out["visao_inversa"] = {
        "vencedoras_no_criterio": float((w["grupo"] == GRUPOS[0]).mean()), "todas_no_criterio": float(crit.mean()),
        "vencedoras_com_prejuizo": prej(w), "todas_com_prejuizo": prej(x), "vencedoras_receita_caindo": float((w["cresc_receita_q"] < 0).mean()),
        "todas_receita_caindo": float((x["cresc_receita_q"] < 0).mean()), "sem_2020_vencedoras_no_criterio": float((x[s20 & (x["ganhou"] == 1)]["grupo"] == GRUPOS[0]).mean()),
        "sem_2020_todas_no_criterio": float(crit[s20].mean()), "sem_2020_vencedoras_com_prejuizo": prej(x[s20 & (x["ganhou"] == 1)]), "sem_2020_todas_com_prejuizo": prej(x[s20])}
    out["volatilidade_tercos"] = json.loads(tabela(x.assign(terco=np.ceil(x["pos_vol"] * 3).astype(int)), "terco").to_json(orient="records"))
    S = carteiras_mes_a_mes(x, spy)
    S.to_csv(RESULTADOS / "carteiras_mensais.csv", float_format="%.6f", index_label="mes")
    out["carteiras"] = resumo_carteiras(S)
    out["funil"] = funil(_R)
    exemplos(x).to_csv(RESULTADOS / "exemplos.csv", index=False, float_format="%.4f")
    cad = pd.read_parquet(DADOS / "cadastro_encadeado.parquet", columns=["data", "pid", "ticker"])
    lista = dobraram(x, cad.sort_values("data").groupby("pid")["ticker"].last())
    lista.to_csv(RESULTADOS / "dobraram.csv", index=False, float_format="%.4f")
    cruz = cruzar_faixas(x, lista)
    cruz.to_csv(RESULTADOS / "dobraram_por_faixa.csv", index=False, float_format="%.5f")
    out["dobraram"] = resumo_dos_prazos(x, lista, cruz)
    with ProcessPoolExecutor(4) as ex:
        grades = [ex.submit(grade_do_testador, x, t) for t in TAMANHOS]
        f1, f2, f3 = ex.submit(placebo, x), ex.submit(fora_da_amostra, x), ex.submit(sorteio_de_carteiras, x)
        rob = pd.DataFrame(ex.map(rodar_cenario, list(cenarios())))
        sens = ex.submit(sensibilidade, x).result()
        out["placebo"], out["fora_da_amostra"], out["sorteio_de_carteiras"] = f1.result(), f2.result(), f3.result()
        grade = pd.DataFrame([li for g in grades for li in g.result()])
    grade.to_csv(RESULTADOS / "testador.csv", index=False, float_format="%.5f")
    rob.to_csv(RESULTADOS / "robustez.csv", index=False, float_format="%.5f")
    sens.to_csv(RESULTADOS / "sensibilidade.csv", index=False, float_format="%.5f")
    out["robustez"], out["sensibilidade"] = json.loads(rob.to_json(orient="records", force_ascii=False)), json.loads(sens.to_json(orient="records"))
    (RESULTADOS / "resumo.json").write_text(json.dumps(out, ensure_ascii=False, indent=1, default=float))
    return out


if __name__ == "__main__":
    o = executar()
    a = o["amostra"]
    print(f"Amostra: {a['empresa_mes']:,} empresa-mês, {a['empresas']:,} empresas, {a['balancos']:,} balanços, {a['meses']} meses ({a['inicio']} a {a['fim']})")
    print(f"Taxa-base em 12 meses: dobraram {a['base_ganhou']:.1%}; perderam mais da metade {a['base_perdeu']:.1%}; retorno médio {a['base_ret']:.1%}\n")
    print(f"{'grupo':18s} {'dobrou':>8s} {'caiu>50%':>9s} {'excesso':>9s}   IC 95%")
    for g in o["grupo"]:
        print(f"{g['faixa']:18s} {g['ganhou']:8.1%} {g['perdeu']:9.1%} {g['excesso']:+9.1%}   [{g['excesso_min']:+.1%}, {g['excesso_max']:+.1%}]")
    print("\nQuantas dobraram: " + "; ".join(f"{k}, {v['empresas']:,} empresas ({v['ganhou']:.1%} das compras)" for k, v in o["dobraram"].items()))
    c = o["carteiras"]
    print(f"\nCarteira do critério: {c['receita e lucro']['retorno_anual']:.1%}/ano | ação média {c['ação média']['retorno_anual']:.1%} | S&P 500 {c['S&P 500']['retorno_anual']:.1%}")
    for k in ("receita e lucro menos ação média", "receita e lucro menos S&P 500"):
        print(f"  {k}: {c[k]['diferenca_anual']:+.1%}/ano, p = {c[k]['p']:.3f}")
