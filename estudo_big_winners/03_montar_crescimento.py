"""Passo 3: crescimento de receita e de lucro, balanço por balanço.

Medidas criadas para cada balanço publicado
-------------------------------------------
YoY  Year over Year: trimestre atual contra o MESMO trimestre do ano anterior
     (evita confundir crescimento com sazonalidade, como o Natal no varejo).
TTM  Trailing Twelve Months: soma dos últimos 12 meses contra os 12 meses anteriores.

Regras contra erros comuns
--------------------------
1. Atual e ano anterior saem do MESMO documento sempre que possível, com o MESMO rótulo contábil.
2. O 10-K (balanço anual) não mostra o 4º trimestre. Ele é calculado: ano - 9 meses, usando o
   10-Q (balanço trimestral) já publicado do 3º trimestre.
3. Nenhum número vem de documento entregue depois da data do balanço em questão.
"""
from __future__ import annotations

import importlib

import numpy as np
import pandas as pd

from comum import DADOS

_b = importlib.import_module("02_baixar_balancos")
CONCEITOS = {
    "receita": _b.TAGS_RECEITA,
    "lucro": _b.TAGS_LUCRO,
    "operacional": _b.TAGS_OPERACIONAL,
    "lpa": _b.TAGS_LPA,  # LPA = lucro por ação (em inglês EPS, Earnings Per Share)
}


def meses(serie: pd.Series) -> pd.Series:
    """AAAAMMDD -> número corrido de meses, para calcular distância entre períodos."""
    return (serie // 10000) * 12 + (serie // 100) % 100


def tabela_valores(df: pd.DataFrame) -> pd.DataFrame:
    """Uma linha por (documento, tag) com valores atuais (a_) e do ano anterior (p_), por nº de trimestres."""
    d = df[df["qtrs"].between(1, 4)].copy()
    d["dist"] = meses(d["period"]) - meses(d["ddate"])
    d = d[(d["dist"] == 0) | d["dist"].between(11, 13)]
    d["quando"] = np.where(d["dist"] == 0, "a", "p")
    d["desvio"] = (d["dist"] - np.where(d["quando"] == "a", 0, 12)).abs()
    d = d.sort_values("desvio").drop_duplicates(["adsh", "tag", "quando", "qtrs"])
    d["col"] = d["quando"] + d["qtrs"].astype(str)
    t = d.pivot(index=["adsh", "tag"], columns="col", values="value")
    for c in [f"{q}{n}" for q in "ap" for n in range(1, 5)]:
        if c not in t:
            t[c] = np.nan
    na_dre = d.groupby(["adsh", "tag"])["na_dre"].max()
    return t.join(na_dre).reset_index()


def escolher_tag(val: pd.DataFrame, docs: pd.DataFrame, conceito: str) -> pd.DataFrame:
    """Escolhe, por documento, a linha que representa o total do conceito."""
    v = val[val["tag"].isin(CONCEITOS[conceito])].merge(docs[["adsh", "anual"]], on="adsh")
    v["atual"] = np.where(v["anual"], v["a4"], v["a1"])
    v["passado"] = np.where(v["anual"], v["p4"], v["p1"])
    v = v[v["atual"].notna()].copy()
    v["completo"] = v["passado"].notna()
    if conceito == "receita":
        # receita total é a maior linha de receita da DRE (as demais são pedaços dela)
        v = v.sort_values(["completo", "na_dre", "atual"], ascending=False)
    else:
        v["ordem"] = v["tag"].map({t: i for i, t in enumerate(CONCEITOS[conceito])})
        v = v.sort_values(["completo", "ordem"], ascending=[False, True])
    return v.drop_duplicates("adsh")


def ligar(docs_a: pd.DataFrame, docs_b: pd.DataFrame, dist: pd.Series | int, sufixo: str) -> pd.DataFrame:
    """Para cada documento A, acha o documento B da mesma empresa `dist` meses antes (±1),
    exigindo que B tenha sido entregue antes ou no mesmo dia de A."""
    a = docs_a[["adsh", "cik", "mes", "filed"]].copy()
    a["dist"] = dist
    m = a.merge(docs_b[["adsh", "cik", "mes", "filed"]], on="cik", suffixes=("", "_b"))
    m["erro"] = (m["mes"] - m["mes_b"] - m["dist"]).abs()
    m = m[(m["erro"] <= 1) & (m["filed_b"] <= m["filed"]) & (m["adsh"] != m["adsh_b"])]
    m = m.sort_values(["erro", "filed_b"], ascending=[True, False]).drop_duplicates("adsh")
    return m[["adsh", "adsh_b"]].rename(columns={"adsh_b": sufixo})


def montar_conceito(val: pd.DataFrame, docs: pd.DataFrame, elos: pd.DataFrame, conceito: str) -> pd.DataFrame:
    sel = escolher_tag(val, docs, conceito)
    base = docs[["adsh", "anual", "k"]].merge(
        sel[["adsh", "tag", "na_dre"] + [f"{q}{n}" for q in "ap" for n in range(1, 5)]], on="adsh"
    ).merge(elos, on="adsh", how="left")
    todos = val.set_index(["adsh", "tag"])
    escolhidos = sel.set_index("adsh")

    def buscar(elo: str, col: str) -> np.ndarray:
        """Valor `col` no documento ligado, com a mesma tag; se não houver, a tag escolhida lá."""
        chave = pd.MultiIndex.from_arrays([base[elo], base["tag"]])
        mesmo = todos[col].reindex(chave).to_numpy()
        outro = escolhidos[col].reindex(base[elo]).to_numpy()
        return np.where(np.isnan(mesmo), outro, mesmo)

    anual = base["anual"].to_numpy()
    k = base["k"].to_numpy()

    # ---- trimestre isolado
    q_a = np.where(anual, base["a4"] - buscar("doc_3t", "a3"), base["a1"])
    q_p = np.where(anual, base["p4"] - buscar("doc_3t", "p3"), base["p1"])

    # ---- 12 meses (TTM)
    def acumulado(prefixo: str, origem=None) -> np.ndarray:
        fora = np.full(len(base), np.nan)
        for n in (1, 2, 3):
            v = base[f"{prefixo}{n}"].to_numpy() if origem is None else buscar(origem, f"{prefixo}{n}")
            fora = np.where(k == n, v, fora)
        return fora

    ytd_a, ytd_p, ytd_pp = acumulado("a"), acumulado("p"), acumulado("p", "doc_ano_antes")
    ttm_a = np.where(anual, base["a4"], buscar("doc_ultimo_10k", "a4") + ytd_a - ytd_p)
    ttm_p = np.where(anual, base["p4"], buscar("doc_ultimo_10k", "p4") + ytd_p - ytd_pp)

    r = pd.DataFrame({
        "adsh": base["adsh"], f"{conceito}_tag": base["tag"],
        f"{conceito}_q": q_a, f"{conceito}_q_ant": q_p,
        f"{conceito}_12m": ttm_a, f"{conceito}_12m_ant": ttm_p,
    })
    if conceito == "receita":
        # O 4º tri calculado fica sem sentido quando a empresa reclassificou o ano
        # (ex.: vendeu uma divisão). Descartamos se ele pesar um absurdo no ano.
        with np.errstate(divide="ignore", invalid="ignore"):
            pa, pp = q_a / base["a4"].to_numpy(), q_p / base["p4"].to_numpy()
        ruim = anual & ~(((pa > 0.05) & (pa < 0.75) & (pp > 0.05) & (pp < 0.75) & (np.abs(pa - pp) < 0.25)))
        r.loc[ruim, ["receita_q", "receita_q_ant"]] = np.nan
    return r


def acoes_em_circulacao(df: pd.DataFrame, docs: pd.DataFrame) -> pd.DataFrame:
    """Nº de ações para calcular o valor de mercado (média diluída; se faltar, as alternativas)."""
    d = df[df["tag"].isin(_b.TAGS_ACOES)].copy()
    d = d[(meses(d["period"]) - meses(d["ddate"])).between(-4, 0)]
    d["ordem"] = d["tag"].map({t: i for i, t in enumerate(_b.TAGS_ACOES)}) + d["qtrs"] / 10
    d = d[d["value"] > 0].sort_values("ordem").drop_duplicates("adsh")
    capa = df[(df["tag"] == "EntityCommonStockSharesOutstanding") & (df["value"] > 0)]
    capa = capa.sort_values("ddate").drop_duplicates("adsh", keep="last").set_index("adsh")["value"]
    r = d[["adsh", "value"]].rename(columns={"value": "acoes"})
    r["acoes_capa"] = r["adsh"].map(capa)
    return r


def crescimento(atual, anterior):
    """% de crescimento. Só existe quando a base é positiva."""
    a, p = np.asarray(atual, float), np.asarray(anterior, float)
    with np.errstate(divide="ignore", invalid="ignore"):
        return np.where(p > 0, a / p - 1, np.nan)


def crescimento_simetrico(atual, anterior):
    """Variação dividida pela média dos módulos: vai de -2 a +2 e funciona com prejuízo.

    +2 = saiu de prejuízo para lucro; -2 = de lucro para prejuízo;
    +0,67 = dobrou o lucro (ou cortou o prejuízo pela metade).
    """
    a, p = np.asarray(atual, float), np.asarray(anterior, float)
    den = (np.abs(a) + np.abs(p)) / 2
    with np.errstate(divide="ignore", invalid="ignore"):
        return np.where(den > 0, (a - p) / den, np.nan)


def situacao_lucro(atual, anterior):
    a, p = np.asarray(atual, float), np.asarray(anterior, float)
    ok = ~(np.isnan(a) | np.isnan(p))
    g = crescimento(a, p)
    return np.select(
        [~ok, (p <= 0) & (a > 0), (p > 0) & (a <= 0), (p <= 0) & (a > p), (p <= 0),
         g < 0, g < 0.25, g < 1.0],
        ["", "virou lucro", "virou prejuízo", "prejuízo menor", "prejuízo maior ou igual",
         "lucro caiu", "lucro subiu até 25%", "lucro subiu 25% a 100%"],
        default="lucro mais que dobrou",
    )


def montar(df: pd.DataFrame) -> pd.DataFrame:
    docs = df[["adsh", "cik", "name", "sic", "form", "period", "fp", "filed", "accepted"]].drop_duplicates("adsh")
    docs = docs.sort_values(["filed", "accepted"]).drop_duplicates(["cik", "period", "form"]).copy()
    docs["mes"] = meses(docs["period"])
    docs["anual"] = docs["form"].isin(["10-K", "10-KT"])
    val = tabela_valores(df[df["adsh"].isin(docs["adsh"])])

    # k = quantos trimestres o acumulado do 10-Q cobre (1, 2 ou 3)
    luc = escolher_tag(val, docs, "lucro").set_index("adsh")
    k = np.select([luc["a3"].notna(), luc["a2"].notna()], [3, 2], default=1)
    docs["k"] = docs["adsh"].map(pd.Series(k, index=luc.index))
    docs["k"] = docs["k"].fillna(docs["fp"].map({"Q1": 1, "Q2": 2, "Q3": 3}))
    # confere com o período declarado: se só há o trimestre isolado num 2º/3º tri, não dá para acumular
    decl = docs["fp"].map({"Q1": 1, "Q2": 2, "Q3": 3})
    docs.loc[(docs["k"] == 1) & decl.isin([2, 3]), "k"] = np.nan

    tri, ano = docs[~docs["anual"]], docs[docs["anual"]]
    elos = docs[["adsh"]]
    elos = elos.merge(ligar(ano, tri, 3, "doc_3t"), on="adsh", how="left")
    t_k = tri[tri["k"].notna()]
    elos = elos.merge(ligar(t_k, ano, (t_k["k"] * 3).astype(int), "doc_ultimo_10k"), on="adsh", how="left")
    elos = elos.merge(ligar(tri, tri, 12, "doc_ano_antes"), on="adsh", how="left")

    r = docs.drop(columns=["mes", "k"])
    for c in CONCEITOS:
        r = r.merge(montar_conceito(val, docs, elos, c), on="adsh", how="left")
    r = r.merge(acoes_em_circulacao(df, docs), on="adsh", how="left")

    r["cresc_receita_q"] = crescimento(r["receita_q"], r["receita_q_ant"])
    r["cresc_receita_12m"] = crescimento(r["receita_12m"], r["receita_12m_ant"])
    for c in ("lucro", "operacional", "lpa"):
        for j in ("q", "12m"):
            if c == "lpa" and j == "12m":
                continue
            r[f"cresc_{c}_{j}"] = crescimento(r[f"{c}_{j}"], r[f"{c}_{j}_ant"])
            r[f"sim_{c}_{j}"] = crescimento_simetrico(r[f"{c}_{j}"], r[f"{c}_{j}_ant"])
    r["situacao_lucro_q"] = situacao_lucro(r["lucro_q"], r["lucro_q_ant"])
    r["situacao_lucro_12m"] = situacao_lucro(r["lucro_12m"], r["lucro_12m_ant"])

    for c in ("period", "filed"):
        r[c] = pd.to_datetime(r[c].astype(str), format="%Y%m%d")
    return r.sort_values(["cik", "filed", "period"]).reset_index(drop=True)


if __name__ == "__main__":
    arqs = sorted((DADOS / "balancos").glob("*.parquet"))
    df = pd.concat([pd.read_parquet(a) for a in arqs], ignore_index=True)
    r = montar(df)
    r.to_parquet(DADOS / "crescimento.parquet", index=False)
    print(f"{len(r):,} balanços de {r.cik.nunique():,} empresas, {r.filed.min():%Y-%m-%d} a {r.filed.max():%Y-%m-%d}")
    cob = r[r.filed >= "2019-01-01"]
    for c in ("cresc_receita_q", "cresc_receita_12m", "sim_lucro_q", "sim_lucro_12m", "acoes"):
        print(f"  {c:20s} disponível em {cob[c].notna().mean():.0%} dos balanços desde 2019")
