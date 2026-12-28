"""Universo ponto a ponto no tempo e identidade permanente dos papéis.

Problemas tratados:
* ticker que muda (FB -> META): a série continua sob o mesmo identificador;
* ticker reutilizado (BBBY antiga x nova): vira outro identificador;
* FIGI ou CIK que o fornecedor troca sozinho: basta um dos dois permanecer;
* falhas de poucos dias no cadastro: preenchidas quando a identidade é igual nos dois lados;
* tipo errado no cadastro: corrigido por regra de nome e por lista explícita na configuração.
"""
from __future__ import annotations

import re
from concurrent.futures import ThreadPoolExecutor

import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.parquet as pq

from .caminhos import BRUTOS

COLS_REF = ["ticker", "name", "primary_exchange", "cik", "composite_figi"]


def sessoes() -> list[str]:
    return sorted(p.stem for p in (BRUTOS / "diario").glob("*.parquet"))


def ler_referencia(ses: list[str]) -> pd.DataFrame:
    def um(k: int) -> pa.Table:
        t = pq.read_table(BRUTOS / "referencia" / f"{ses[k]}.parquet", columns=COLS_REF)
        t = pa.table({c: t[c].cast(pa.string()) for c in COLS_REF})
        return t.append_column("d", pa.array(np.full(t.num_rows, k, "int32")))

    with ThreadPoolExecutor(4) as ex:
        t = pa.concat_tables(ex.map(um, range(len(ses))))
    df = t.to_pandas(strings_to_categorical=True)
    return df.rename(columns={"name": "nome", "primary_exchange": "bolsa", "composite_figi": "figi"})


def ler_diario(ses: list[str], tickers: pa.Array) -> pd.DataFrame:
    num = ["abertura", "maxima", "minima", "fechamento", "volume"]

    def um(k: int) -> pa.Table:
        t = pq.read_table(BRUTOS / "diario" / f"{ses[k]}.parquet", columns=["ticker"] + num)
        tk = t["ticker"].cast(pa.string())
        t = pa.table({"ticker": tk, **{c: t[c].cast(pa.float64()) for c in num}}).filter(pc.is_in(tk, value_set=tickers))
        return t.append_column("d", pa.array(np.full(t.num_rows, k, "int32")))

    with ThreadPoolExecutor(4) as ex:
        t = pa.concat_tables(ex.map(um, range(len(ses))))
    return t.to_pandas(strings_to_categorical=True)


def _norm(nome) -> str:
    s = re.sub(r"[^A-Z0-9 ]", " ", str(nome).upper())
    return " ".join(s.split()[:2])


def _foi_e_voltou(tk, d, figi, cik, gap, candidatos, gap_max) -> np.ndarray:
    """Marca o retorno de um ticker quando, na ausência dele, o mesmo papel negociou com outro (FISV -> FI -> FISV)."""
    out = np.zeros(len(tk), bool)
    for cod in (figi, cik):
        o = np.lexsort((d, cod))
        co, do_, to = cod[o], d[o], tk[o]
        for i in np.flatnonzero(candidatos & (gap > gap_max) & (cod >= 0) & ~out):
            a, b = np.searchsorted(co, cod[i]), np.searchsorted(co, cod[i], side="right")
            m = (do_[a:b] > d[i - 1]) & (do_[a:b] < d[i]) & (to[a:b] != tk[i])
            u = np.unique(to[a:b][m])
            out[i] = len(u) == 1 and m.sum() >= 0.8 * (gap[i] - 1)
    return out


def identidades(ref: pd.DataFrame, dia: pd.DataFrame, splits: pd.DataFrame, cfg: dict,
                quebras: set[tuple[str, int]] = frozenset(),
                sucessoras: set[tuple[str, str]] = frozenset()) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Atribui ``id`` permanente a cada (ticker, pregão) com barra.

    Devolve (linhas com barra e identidade, registro de trocas/ligações para o log de qualidade).
    """
    gap_max, tol = cfg["max_pregoes_sem_barra_na_troca"], cfg["tolerancia_log_preco_na_troca"]
    cat = dia.ticker.cat.categories
    base = ref.copy()
    base["tk"] = pd.Categorical(base.ticker.astype(str), categories=cat).codes
    dia = dia.assign(tk=dia.ticker.cat.codes)
    x = dia.merge(base.drop(columns="ticker"), on=["tk", "d"], how="inner").sort_values(["tk", "d"], ignore_index=True)
    figi, cik = x.figi.cat.codes.to_numpy(), x.cik.cat.codes.to_numpy()
    nomes = np.array([_norm(n) for n in x.nome.cat.categories] + [""], dtype=object)
    nome = nomes[x.nome.cat.codes.to_numpy()]
    tk, d = x.tk.to_numpy(), x.d.to_numpy()
    mesmo_tk = np.r_[False, tk[1:] == tk[:-1]]
    f_ig = np.r_[False, (figi[1:] == figi[:-1]) & (figi[1:] >= 0)]
    c_ig = np.r_[False, (cik[1:] == cik[:-1]) & (cik[1:] >= 0)]
    n_ig = np.r_[False, nome[1:] == nome[:-1]]
    gap = np.r_[0, d[1:] - d[:-1]]
    cont = np.r_[False, np.abs(np.log(x.abertura.to_numpy()[1:] / x.fechamento.to_numpy()[:-1])) < tol]
    igual = f_ig | c_ig | (n_ig & (gap <= 250)) | (cont & (gap <= gap_max))
    forcada = np.zeros(len(x), bool)
    for t_q, d_q in quebras:
        forcada |= (tk == cat.get_loc(t_q)) & (d == d_q)
    igual &= ~forcada
    igual &= ~_foi_e_voltou(tk, d, figi, cik, gap, mesmo_tk & igual, gap_max)
    novo = ~(mesmo_tk & igual)
    x["trecho"] = np.cumsum(novo) - 1
    log = []
    troc = np.flatnonzero(mesmo_tk & ~igual)
    for i in troc:
        log.append(dict(evento="ticker_reutilizado", ticker=cat[tk[i]], d=int(d[i]), detalhe=f"{x.nome.iloc[i-1]} -> {x.nome.iloc[i]}"))
    fraco = np.flatnonzero(mesmo_tk & ~(f_ig | c_ig) & igual)
    for i in fraco:
        log.append(dict(evento="mesma_serie_por_nome_ou_preco", ticker=cat[tk[i]], d=int(d[i]), detalhe=f"{x.nome.iloc[i-1]} -> {x.nome.iloc[i]}"))

    # Liga trechos de tickers diferentes (mudança de ticker)
    g = x.groupby("trecho")
    t = pd.DataFrame({"tk": g.tk.first(), "ini": g.d.first(), "fim": g.d.last(), "figi_i": g.figi.first().cat.codes,
                      "figi_f": g.figi.last().cat.codes, "cik_i": g.cik.first().cat.codes, "cik_f": g.cik.last().cat.codes,
                      "o_i": g.abertura.first(), "c_f": g.fechamento.last(), "usd_f": (x.fechamento * x.volume).groupby(x.trecho).last()})
    fator = {}
    for r in splits.itertuples():
        fator.setdefault((r.ticker, r.d), r.split_from / r.split_to)
    ult = int(d.max())
    bloq = {t.index[k] for k in np.flatnonzero([(cat[a], b) in quebras for a, b in zip(t.tk, t.ini)])}
    fins = t[t.fim < ult]
    pares = []
    for chave_i, chave_f, peso in (("figi_i", "figi_f", 0), ("cik_i", "cik_f", 1)):
        a = fins[fins[chave_f] >= 0].reset_index()[["trecho", chave_f, "fim", "c_f", "tk", "usd_f"]]
        b = t[(t.ini > 0) & (t[chave_i] >= 0)].reset_index()[["trecho", chave_i, "ini", "o_i", "tk"]]
        m = a.merge(b, left_on=chave_f, right_on=chave_i, suffixes=("_a", "_b"))
        m = m[(m.ini > m.fim) & (m.ini - m.fim <= gap_max) & (m.tk_a != m.tk_b)]
        for r in m.itertuples():
            fat = fator.get((cat[r.tk_b], r.ini), fator.get((cat[r.tk_a], r.ini), 1.0))
            dif = abs(np.log(r.o_i / (r.c_f * fat)))
            dif0 = abs(np.log(r.o_i / r.c_f))
            pares.append((peso, min(dif, dif0), -r.usd_f, r.trecho_a, r.trecho_b, r.fim, r.ini))
    prox, ant = {}, {}
    for peso, dif, _, a, b, fim, ini in sorted(pares):
        if a in prox or b in ant or b in bloq:
            continue
        if peso == 1 and dif > tol and (cat[t.tk[a]], cat[t.tk[b]]) not in sucessoras:
            log.append(dict(evento="possivel_sucessora_nao_ligada", ticker=cat[t.tk[a]], d=int(ini),
                            detalhe=f"{cat[t.tk[a]]} -> {cat[t.tk[b]]}; |log preco|={dif:.3f}; {t.c_f[a]} -> {t.o_i[b]}"))
            continue
        prox[a], ant[b] = b, a
        log.append(dict(evento="mudanca_de_ticker", ticker=cat[t.tk[b]], d=int(ini),
                        detalhe=f"{cat[t.tk[a]]} -> {cat[t.tk[b]]} por {'FIGI' if peso == 0 else 'CIK'}; |log preco|={dif:.3f}"))
    raiz = {}
    for k in t.index:
        r = k
        while r in ant:
            r = ant[r]
        raiz[k] = r
    figis, ciks = x.figi.cat.categories, x.cik.cat.categories
    nome_id, usados = {}, {}
    for r in sorted(set(raiz.values())):
        fi, ci = t.figi_i[r], t.cik_i[r]
        s = figis[fi] if fi >= 0 else f"CIK{ciks[ci]}-{cat[t.tk[r]]}" if ci >= 0 else f"TK-{cat[t.tk[r]]}-{t.ini[r]}"
        usados[s] = usados.get(s, 0) + 1
        nome_id[r] = s if usados[s] == 1 else f"{s}#{usados[s]}"
    x["id"] = pd.Categorical(x.trecho.map({k: nome_id[v] for k, v in raiz.items()}))
    x["ticker"] = pd.Categorical.from_codes(x.tk, cat)
    return x.drop(columns=["trecho"]), pd.DataFrame(log)
