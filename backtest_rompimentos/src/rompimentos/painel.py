"""Monta o painel pregão × papel usado por sinais, eventos e carteiras."""
from __future__ import annotations

import re
import time
from dataclasses import dataclass, field

import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq

from . import ajustes, emissores, universo
from .caminhos import BRUTOS, PAINEL, RAIZ

BOLSAS = ("XNYS", "XNAS", "XASE")
PRIMEIRO_SINAL = 200                                            # índice do primeiro pregão com 200 pregões anteriores
NOME_NAO_ORDINARIA = re.compile(
    r"depositary (share|receipt)|american deposit|\bADRs?\b|\bADSs?\b(?!-)|\bpreferred (stock|share)|corporate units?|"
    r"equity units?|\bwarrants?\b|\brights\b|\bETF\b|\bETN\b|when[- ]issued|ex[- ]distribution|\bnotes? due\b", re.I)
QUANDO_EMITIDA = re.compile(r"^[A-Z.]+w$|^[A-Z]{4}V$")          # negociação "when-issued" (NYSE: sufixo w; Nasdaq: 5ª letra V)
CAMPOS = ("O", "H", "L", "C", "V", "Vext", "M")


@dataclass
class Painel:
    datas: np.ndarray            # (T,) texto AAAA-MM-DD
    ids: np.ndarray              # (N,) identificador permanente
    O: np.ndarray                # preços nominais da época, sessão regular
    H: np.ndarray
    L: np.ndarray
    C: np.ndarray
    V: np.ndarray                # volume regular nominal (ações)
    M: np.ndarray                # ações acumuladas por ação inicial (produto dos splits até t, sem olhar o futuro)
    listado: np.ndarray          # ação ordinária em NYSE/Nasdaq/NYSE American na data
    tk: np.ndarray               # código do ticker vigente (-1 = sem barra)
    tickers: np.ndarray
    emp: np.ndarray              # código da empresa (CIK) vigente
    empresas: np.ndarray
    nomes: np.ndarray            # (N,) último nome conhecido
    prov: pd.DataFrame           # j, d, d_pagto, valor (US$ por ação na véspera), tipo
    spy: pd.DataFrame            # O, C, D por pregão
    V_dia: np.ndarray | None = None
    eua: np.ndarray | None = None  # emissor doméstico dos EUA na data (relatórios 10-K/10-Q)
    extra: dict = field(default_factory=dict)

    @property
    def T(self) -> int:
        return len(self.datas)

    @property
    def N(self) -> int:
        return len(self.ids)

    def indice(self, data: str, lado: str = "left") -> int:
        return int(np.searchsorted(self.datas, data, side=lado))


def _limpar_referencia(ref: pd.DataFrame, di: dict[str, int], dia: pd.DataFrame, cor: dict) -> tuple[pd.DataFrame, list[dict]]:
    log = []
    nomes = ref.nome.cat.categories
    ruim = np.array([bool(NOME_NAO_ORDINARIA.search(n)) for n in nomes] + [False])
    qi = np.array([bool(QUANDO_EMITIDA.match(t)) for t in ref.ticker.cat.categories] + [False])
    tk_exc = np.array([t in cor["tickers_excluidos"] for t in ref.ticker.cat.categories] + [False])
    ck_exc = np.array([c in cor["classificacao_errada"] for c in ref.cik.cat.categories] + [False])
    m_nome, m_qi = ruim[ref.nome.cat.codes], qi[ref.ticker.cat.codes]
    m_man = tk_exc[ref.ticker.cat.codes] | ck_exc[ref.cik.cat.codes]
    for rot, m in (("nome_indica_outro_tipo", m_nome & ~m_qi & ~m_man), ("when_issued", m_qi), ("lista_manual", m_man)):
        g = ref[m].groupby("ticker", observed=True).agg(nome=("nome", "last"), d0=("d", "min"), d1=("d", "max"))
        log += [dict(evento=f"excluido_{rot}", ticker=t, d=int(r.d0), detalhe=f"{r.nome} (até índice {r.d1})") for t, r in g.iterrows()]
    out = ref[~(m_nome | m_qi | m_man)]
    novas = []
    for t, r in cor["tipo_ausente_tratado_como_ordinaria"].items():
        prim = int(out[out.ticker == t].d.min())
        ds = dia[(dia.ticker == t) & (dia.d < prim)].d.to_numpy()
        fig = out[out.ticker == t].figi.astype(object).iloc[0]
        novas.append(pd.DataFrame(dict(ticker=t, nome=out[out.ticker == t].nome.astype(object).iloc[0], bolsa=r["bolsa"],
                                       cik=r["cik"], figi=fig, d=ds)))
        log.append(dict(evento="tipo_ausente_tratado_como_ordinaria", ticker=t, d=int(ds.min()), detalhe=f"{len(ds)} pregões; {r['motivo']}"))
    out = pd.concat([out.astype({c: object for c in ("ticker", "nome", "bolsa", "cik", "figi")}), *novas], ignore_index=True)
    return out.astype({c: "category" for c in ("ticker", "nome", "bolsa", "cik", "figi")}), log


def montar(verboso: bool = True) -> tuple[Painel, pd.DataFrame]:
    t0 = time.time()

    def diz(*a):
        if verboso:
            print(*a, f"[{time.time() - t0:.0f}s]", flush=True)

    ses = universo.sessoes()
    di = {s: k for k, s in enumerate(ses)}
    T = len(ses)
    cor = ajustes.correcoes()
    ref = universo.ler_referencia(ses)
    filhas = pd.read_csv(RAIZ / "config" / "cisoes.csv").filha.tolist()      # podem não ser ação ordinária (ex.: ADR)
    dia = universo.ler_diario(ses, pa.array(sorted({*ref.ticker.cat.categories, "SPY", *filhas}), pa.string()))
    diz("lidos", len(ref), len(dia))
    ref, log = _limpar_referencia(ref, di, dia, cor)
    sb = ajustes.splits_brutos(di)
    x, lid = universo.identidades(ref, dia, sb, dict(max_pregoes_sem_barra_na_troca=10, tolerancia_log_preco_na_troca=0.25),
                                  {(q["ticker"], di[q["data"]]) for q in cor["quebras_de_identidade"]},
                                  {(q["de"], q["para"]) for q in cor["sucessoras_confirmadas"]})
    log += lid.to_dict("records")
    diz("identidades", x.id.nunique())

    # Papéis com ao menos um dia potencialmente elegível (volume total é teto do volume regular)
    x = x.sort_values(["id", "d"], ignore_index=True)
    usd = (x.fechamento * x.volume).to_numpy()
    g = x.id.cat.codes.to_numpy()
    ini = np.flatnonzero(np.r_[True, g[1:] != g[:-1]])
    pos = np.arange(len(x)) - np.repeat(ini, np.diff(np.r_[ini, len(x)]))
    cs = np.r_[0.0, np.cumsum(usd)]
    k = np.arange(len(x))
    adv = np.where(pos >= 20, (cs[k] - cs[np.maximum(k - 20, 0)]) / 20, np.nan)
    # Sinais só existem a partir do índice 200 (200 barras anteriores exigidas)
    pot = (adv >= 9.9e6) & (np.r_[0.0, x.fechamento.to_numpy()[:-1]] >= 5) & (x.d.to_numpy() >= PRIMEIRO_SINAL)
    bons = np.unique(g[pot])
    x = x[np.isin(g, bons)].copy()
    ids = np.array(x.id.cat.categories[bons], dtype=object).astype(str)
    x["j"] = np.searchsorted(bons, x.id.cat.codes.to_numpy())
    diz("papéis potenciais", len(ids))

    # Barras do ticker dentro do período do papel (falha de cadastro) e cauda após sair do cadastro
    N = len(ids)
    tks = x.ticker.cat.categories
    dia = dia.assign(tk=pd.Categorical(dia.ticker.astype(object), categories=tks).codes).sort_values(["tk", "d"], ignore_index=True)
    lim = np.searchsorted(dia.tk.to_numpy(), np.arange(len(tks) + 1))
    dd = dia.d.to_numpy()
    num = dia[["abertura", "maxima", "minima", "fechamento", "volume"]].to_numpy(float)
    A = {c: np.full((T, N), np.nan) for c in ("O", "H", "L", "C", "V")}
    listado = np.zeros((T, N), bool)
    tk = np.full((T, N), -1, np.int32)
    empcat = x.cik.cat.categories
    emp = np.full((T, N), -1, np.int32)
    dono = {}
    seg = x.groupby(["tk", "j"]).d.agg(["min", "max"]).reset_index().sort_values(["tk", "min"])
    for r in seg.itertuples():
        dono.setdefault(r.tk, []).append((r.min, r.max, r.j))
    fim_id = x.groupby("j").d.max().to_numpy()
    preench = cauda = 0
    for t, lst in dono.items():
        a, b = lim[t], lim[t + 1]
        ds = dd[a:b]
        for q, (d0, d1, j) in enumerate(lst):
            m = np.flatnonzero((ds >= d0) & (ds <= d1)) + a
            if d1 == fim_id[j] and d1 < T - 1:                      # cauda: segue o mesmo ticker enquanto for contínuo
                prox = lst[q + 1][0] if q + 1 < len(lst) else T
                ult_d, ult_c = d1, num[m[-1], 3]
                extra = []
                for i in range(m[-1] + 1, b):
                    if dd[i] >= prox or dd[i] - ult_d > 5 or abs(np.log(num[i, 0] / ult_c)) > (0.25 if not extra else 9):
                        break
                    extra.append(i)
                    ult_d, ult_c = dd[i], num[i, 3]
                if extra:
                    cauda += 1
                    log.append(dict(evento="barras_apos_sair_do_cadastro", ticker=tks[t], d=int(d1 + 1),
                                    detalhe=f"{len(extra)} pregões; só para marcação e saída"))
                    m = np.r_[m, extra]
            for c, col in zip(("O", "H", "L", "C", "V"), range(5)):
                A[c][dd[m], j] = num[m, col]
            tk[dd[m], j] = t
    listado[x.d.to_numpy(), x.j.to_numpy()] = x.bolsa.isin(BOLSAS).to_numpy()
    emp[x.d.to_numpy(), x.j.to_numpy()] = x.cik.cat.codes.to_numpy()
    for j in range(N):                                              # falhas curtas do cadastro (≤ 60 pregões)
        k = np.flatnonzero(listado[:, j])
        if len(k) == 0:
            continue
        for a_, b_ in zip(k[:-1], k[1:]):
            if 1 < b_ - a_ <= 61:
                m = np.arange(a_ + 1, b_)
                m = m[(tk[m, j] >= 0) & (tk[m, j] == tk[a_, j])]
                if len(m):
                    listado[m, j] = True
                    preench += len(m)
        e = emp[:, j]                                               # empresa: último CIK conhecido
        v = np.flatnonzero(e >= 0)
        if len(v):
            emp[:, j] = e[v[np.clip(np.searchsorted(v, np.arange(T), side="right") - 1, 0, None)]]
    log.append(dict(evento="falhas_de_cadastro_preenchidas", ticker="", d=0, detalhe=f"{preench} dias-papel"))
    log.append(dict(evento="papeis_com_cauda", ticker="", d=0, detalhe=f"{cauda} papéis"))
    diz("barras posicionadas")

    # Validação básica das barras
    O, H, L, C, V = (A[c] for c in ("O", "H", "L", "C", "V"))
    ruim = ~((O > 0) & (H > 0) & (L > 0) & (C > 0) & (V > 0) & (H >= np.fmax(O, C) - 1e-9) & (L <= np.fmin(O, C) + 1e-9)) & ~np.isnan(C)
    log.append(dict(evento="barras_invalidas_descartadas", ticker="", d=0, detalhe=f"{int(ruim.sum())} dias-papel"))
    for c in A:
        A[c][ruim] = np.nan
    tk[ruim] = -1
    listado &= ~np.isnan(C)

    # Volume regular = volume diário − volume estendido (barras de 30 minutos)
    Vext = np.full((T, N), np.nan)
    usados = np.unique(tk[tk >= 0])
    falta = []
    col_j = [np.flatnonzero((tk == t).any(0)) for t in ()]
    onde = {}
    dk, jk = np.nonzero(tk >= 0)
    ordem = np.argsort(tk[dk, jk], kind="stable")
    dk, jk, tt = dk[ordem], jk[ordem], tk[dk, jk][ordem]
    cortes = np.searchsorted(tt, usados), np.searchsorted(tt, usados, side="right")
    for t, a, b in zip(usados, *cortes):
        arq = BRUTOS / "intradiario" / f"{tks[t]}.parquet"
        if not arq.exists():
            if dk[a:b].max() >= PRIMEIRO_SINAL - 20:                  # antes disso o volume regular não é usado
                falta.append(tks[t])
            continue
        q = pq.read_table(arq, columns=["data", "v_pre", "v_pos"]).to_pydict()
        v = np.full(T, np.nan)
        kk = [di[s] for s in q["data"] if s in di]
        v[kk] = np.array(q["v_pre"], float) + np.array(q["v_pos"], float)
        Vext[dk[a:b], jk[a:b]] = v[dk[a:b]]
    if falta:
        log.append(dict(evento="sem_arquivo_intradiario", ticker=",".join(falta), d=0, detalhe=f"{len(falta)} tickers"))
    PAINEL.mkdir(parents=True, exist_ok=True)
    pd.Series(falta, dtype=object).to_csv(PAINEL / "falta_intradiario.csv", index=False, header=False)
    Vreg = V - Vext
    diz("volume regular; tickers sem intradiário:", len(falta))

    # Eventos corporativos -> multiplicador de ações e proventos por papel
    dk, jk = np.nonzero(tk >= 0)
    o = np.lexsort((dk, jk))
    dk, jk = dk[o], jk[o]
    pr = pd.DataFrame(dict(j=jk, d=dk, tk=tk[dk, jk], abertura=O[dk, jk], fech=C[dk, jk]))
    mesmo = pr.j.eq(pr.j.shift())
    pr["fech_ant"] = pr.fech.shift().where(mesmo)
    pr["tk_ant"] = pr.tk.shift().where(mesmo).fillna(pr.tk).astype(int)
    troca = pr[pr.tk_ant != pr.tk].assign(tk=lambda z: z.tk_ant)
    mapa = pd.concat([pr, troca], ignore_index=True)
    mapa["ticker"] = np.array(tks, dtype=object)[mapa.tk]
    mapa = mapa.rename(columns={"j": "id"})[["id", "ticker", "d", "abertura", "fech_ant"]]
    ac, ls = ajustes.limpar_splits(sb, mapa, di)
    ac = ac.drop_duplicates(["id", "d"])
    R = np.ones((T, N))
    R[ac.d.to_numpy(), ac.id.to_numpy(int)] = ac.razao.to_numpy()
    M = np.cumprod(R, axis=0)
    for r in ls[ls.status != "aceito"].itertuples():
        log.append(dict(evento=f"split_{r.status}", ticker=r.ticker, d=int(r.d), detalhe=f"razão {r.razao:.4f}; véspera {r.fech_ant}; abertura {r.abertura}"))
    log.append(dict(evento="splits_aplicados", ticker="", d=0, detalhe=f"{len(ac)} eventos"))

    dv, ld = ajustes.dividendos(di, ses)
    log += [dict(evento=r.evento, ticker="", d=0, detalhe=str(r.qtd)) for r in ld.itertuples()]
    dv = dv.merge(mapa[["id", "ticker", "d"]], on=["ticker", "d"], how="inner").rename(columns={"id": "j"})
    dv["tipo"] = "dividendo"

    def abertura_em(tick: str, d: int) -> tuple[float, int]:
        t = tks.get_loc(tick)
        a, b = lim[t], lim[t + 1]
        i = a + np.searchsorted(dd[a:b], d)
        return float(num[i, 0]), int(dd[i])

    ci = ajustes.cisoes(di, abertura_em)
    m2 = mapa.rename(columns={"id": "j"})
    ci1 = ci.merge(m2, left_on=["ticker_antes", "d"], right_on=["ticker", "d"], how="left")
    ci2 = ci.merge(m2, left_on=["ticker_depois", "d"], right_on=["ticker", "d"], how="left")
    linhas = []
    for (_, a), (_, b) in zip(ci1.drop_duplicates(["ticker_antes", "filha", "d"]).iterrows(), ci2.drop_duplicates(["ticker_depois", "filha", "d"]).iterrows()):
        z = b if not np.isnan(b.j) and not np.isnan(b.fech_ant) else a
        if np.isnan(z.j) or np.isnan(z.fech_ant):
            log.append(dict(evento="cisao_sem_papel_no_painel", ticker=a.ticker_antes, d=int(a.d), detalhe=a.filha))
            continue
        rz = R[int(z.d), int(z.j)]
        par = (z.abertura * rz + z.valor) / z.fech_ant - 1
        linhas.append(dict(j=int(z.j), d=int(z.d), d_pagto=int(z.d_preco), valor=z.valor, tipo="cisao", ticker=a.ticker_antes))
        log.append(dict(evento="cisao_creditada", ticker=a.ticker_antes, d=int(z.d), detalhe=f"{a.filha} x {a.razao:.4f} = US$ {z.valor:.2f}; erro de paridade {par:+.3f}"))
    prov = pd.concat([dv[["j", "d", "d_pagto", "valor", "tipo", "ticker"]], pd.DataFrame(linhas)], ignore_index=True).sort_values(["d", "j"], ignore_index=True)

    t = tks.get_loc("SPY") if "SPY" in tks else None
    q = dia[dia.ticker == "SPY"].sort_values("d")
    dvs = pd.read_parquet(BRUTOS / "dividendos.parquet")
    dvs = dvs[(dvs.ticker == "SPY") & dvs.ex_dividend_date.isin(di)].drop_duplicates(["ex_dividend_date", "cash_amount"])
    spy = pd.DataFrame(dict(O=q.abertura.to_numpy(), H=q.maxima.to_numpy(), L=q.minima.to_numpy(), C=q.fechamento.to_numpy()))
    spy["D"] = 0.0
    for r in dvs.itertuples():
        spy.loc[di[r.ex_dividend_date], "D"] += r.cash_amount
    nomes = x.sort_values("d").groupby("j").nome.last().reindex(range(N)).astype(object).to_numpy().astype(str)
    p = Painel(np.array(ses), ids, O, H, L, C, Vreg, M, listado, tk, np.array(tks, dtype=object).astype(str), emp,
               np.array(empcat, dtype=object).astype(str), nomes, prov, spy, V_dia=V)
    p.eua, _ = emissores.matriz(p.datas, p.emp, p.empresas)
    est = listado & ~p.eua
    log.append(dict(evento="emissores_estrangeiros_fora_do_universo", ticker="", d=0,
                    detalhe=f"{int(est.any(0).sum())} papéis; {est[PRIMEIRO_SINAL:].sum() / listado[PRIMEIRO_SINAL:].sum():.1%} dos dias-papel do painel"))
    lg = pd.DataFrame(log)
    lg["data"] = [ses[int(k)] if k == k else "" for k in lg.d]
    diz("pronto")
    return p, lg


def salvar(p: Painel) -> None:
    PAINEL.mkdir(parents=True, exist_ok=True)
    np.savez(PAINEL / "painel.npz", datas=p.datas, ids=p.ids, O=p.O, H=p.H, L=p.L, C=p.C, V=p.V, V_dia=p.V_dia, M=p.M,
             listado=p.listado, eua=p.eua, tk=p.tk, tickers=p.tickers, emp=p.emp, empresas=p.empresas, nomes=p.nomes)
    p.prov.to_parquet(PAINEL / "proventos.parquet", index=False)
    p.spy.to_parquet(PAINEL / "spy.parquet", index=False)


def carregar() -> Painel:
    z = np.load(PAINEL / "painel.npz", allow_pickle=False)
    return Painel(**{k: z[k] for k in ("datas", "ids", "O", "H", "L", "C", "V", "M", "listado", "eua", "tk", "tickers", "emp", "empresas", "nomes")},
                  prov=pd.read_parquet(PAINEL / "proventos.parquet"), spy=pd.read_parquet(PAINEL / "spy.parquet"), V_dia=z["V_dia"])


if __name__ == "__main__":
    pn, lg = montar()
    salvar(pn)
    lg.to_csv(PAINEL / "log_painel.csv", index=False)
    print("painel", pn.T, "x", pn.N)
