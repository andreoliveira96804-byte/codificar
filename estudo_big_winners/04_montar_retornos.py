"""Passo 4: retorno total diário de cada ação, seguindo a empresa mesmo quando o ticker muda.

O que pode criar um "big winner" falso, e como este passo evita
---------------------------------------------------------------
* Troca de ticker (FB -> META): a ação ganha um número permanente (pid).
* Ticker reciclado (BBBY hoje é outra empresa): cadeias separadas.
* Grupamento (reverse split) não ajustado: um 1-por-20 pareceria alta de 1.900%.
  Só vale o evento que aparece TAMBÉM no preço bruto.
* Dividendo especial enorme: sem somá-lo, pareceria uma quebra.
* Falência ou compra: a série termina, mas a ação continua na amostra.
* Recuperação judicial que cancela as ações antigas: o ticker segue, mas com ações de
  outros donos. Sem separar as duas, a troca pareceria uma alta de até 4.000%.
* Cisão: quem tinha a ação recebeu também ações da empresa separada. Sem somá-las, o
  retorno sai menor do que foi. A tabela do provedor só ajusta parte dos casos; os
  outros estão em `eventos_conferidos.csv`.
"""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
import pandas as pd

from comum import DADOS

BOLSAS = ["XNYS", "XNAS", "XASE", "ARCX", "BATS", "IEXG"]
INICIO_MASSIVE = pd.Timestamp("2021-12-27")
CONFERIDOS = Path(__file__).with_name("eventos_conferidos.csv")


# ---------------------------------------------------------------- identificação das ações
def carregar_cadastro() -> pd.DataFrame:
    partes = []
    for f in sorted((DADOS / "cadastro").glob("*.parquet")):
        d = pd.read_parquet(f)
        provisorio = d["ticker"].str.contains(r"[a-z]") | d["name"].fillna("").str.contains(
            r"when[- ]issued|ex-distribution|to be renamed", case=False)
        d = d[(d["type"] == "CS") & d["primary_exchange"].isin(BOLSAS) & ~provisorio].copy()
        d["data"] = pd.Timestamp(f.stem)
        partes.append(d)
    c = pd.concat(partes, ignore_index=True)
    c["cik"] = pd.to_numeric(c["cik"], errors="coerce")
    return c.drop_duplicates(["data", "ticker"]).reset_index(drop=True)


def encadear(c: pd.DataFrame) -> pd.DataFrame:
    """Dá a cada ação um número permanente (pid) que sobrevive à troca de ticker."""
    pai = np.arange(len(c))

    def raiz(i):
        while pai[i] != i:
            pai[i] = pai[pai[i]]
            i = pai[i]
        return i

    def unir(a, b):
        for i, j in zip(a, b):
            ri, rj = raiz(i), raiz(j)
            if ri != rj:
                pai[max(ri, rj)] = min(ri, rj)

    datas = np.sort(c["data"].unique())
    c["foto"] = np.searchsorted(datas, c["data"].to_numpy())
    c["linha"] = np.arange(len(c))

    # 1) mesmo FIGI
    f = c[c["composite_figi"].notna()].sort_values(["composite_figi", "foto"])
    ant = f.groupby("composite_figi")["linha"].shift()
    unir(f["linha"][ant.notna()], ant[ant.notna()].astype(int))
    # 2) mesmo ticker e mesmo CIK em fotos seguidas
    f = c[c["cik"].notna()].sort_values(["ticker", "foto"])
    g = f.groupby("ticker")
    ok = (g["cik"].shift() == f["cik"]) & (f["foto"] - g["foto"].shift() <= 2)
    unir(f["linha"][ok], g["linha"].shift()[ok].astype(int))
    # 3) empresa com uma só ação que trocou de ticker de uma foto para a outra
    f = c[c["cik"].notna()].copy()
    f = f[~f.duplicated(["cik", "foto"], keep=False)].sort_values(["cik", "foto"])
    g = f.groupby("cik")
    ok = (f["foto"] - g["foto"].shift() == 1) & (g["ticker"].shift() != f["ticker"])
    unir(f["linha"][ok], g["linha"].shift()[ok].astype(int))

    raizes = np.array([raiz(i) for i in range(len(c))])
    c["pid"] = pd.factorize(raizes)[0]
    return c


# ---------------------------------------------------------------- preços diários
class Mapa:
    """Tabela (foto do cadastro x ticker) -> pid. Números no lugar de textos deixam tudo rápido."""

    def __init__(self, c: pd.DataFrame):
        self.tickers = pd.Index(np.sort(c["ticker"].unique()))
        self.datas = np.sort(c["data"].unique()).astype("datetime64[D]")
        self.tab = np.full((len(self.datas), len(self.tickers)), -1, dtype=np.int64)
        self.tab[c["foto"].to_numpy(), self.tickers.get_indexer(c["ticker"])] = c["pid"].to_numpy()

    def rotular(self, t: pd.DataFrame) -> pd.DataFrame:
        """Acrescenta o pid olhando a foto do cadastro imediatamente antes e a imediatamente depois."""
        d = t["data"].to_numpy().astype("datetime64[D]")
        depois = np.clip(np.searchsorted(self.datas, d, side="left"), 0, len(self.datas) - 1)
        antes = np.where(self.datas[depois] == d, depois, np.maximum(depois - 1, 0))
        tk = t["tk"].to_numpy()
        p0, p1 = self.tab[antes, tk], self.tab[depois, tk]
        t = t.assign(pid=np.where(p0 < 0, p1, p0), conflito=(p0 >= 0) & (p1 >= 0) & (p0 != p1), pid_depois=p1)
        return t[t["pid"] >= 0]


def codificar(t: pd.DataFrame, m: Mapa) -> pd.DataFrame:
    tk = m.tickers.get_indexer(t["ticker"])
    return t.assign(tk=tk)[tk >= 0].drop(columns="ticker")


def _ler_dia(f, m: Mapa) -> pd.DataFrame | None:
    b = pd.read_parquet(f, columns=["ticker", "fechamento", "volume"])
    if b.empty:
        return None
    a = pd.read_parquet(DADOS / "precos" / "ajustado" / f.name, columns=["ticker", "fechamento"])
    b, a = codificar(b, m), codificar(a, m).drop_duplicates("tk")
    aj = np.full(len(m.tickers), np.nan)
    aj[a["tk"].to_numpy()] = a["fechamento"].to_numpy()
    b = b.rename(columns={"fechamento": "bruto"})
    b["ajustado"] = aj[b["tk"].to_numpy()]
    b["data"] = np.datetime64(f.stem, "s")
    return b


def carregar_precos(m: Mapa) -> pd.DataFrame:
    """Preço bruto (e ajustado, na fase Massive) por ação e dia."""
    partes = []
    arq = DADOS / "dolthub" / "ohlcv.parquet"
    if arq.exists():  # 2018 a dez/2021
        t = pd.read_parquet(arq, columns=["data", "ticker", "fechamento", "volume"], filters=[("data", "<", INICIO_MASSIVE)])
        t = codificar(t.rename(columns={"fechamento": "bruto"}), m)
        n = t.groupby("data").size()
        # dias com menos de 80% das ações são falhas de coleta (ou feriado): descarta o dia
        bons = n[n >= 0.8 * n.rolling(21, center=True, min_periods=5).median()].index
        t = t[t["data"].isin(bons)].assign(ajustado=np.nan)
        partes.append(t)
    fs = [f for f in sorted((DADOS / "precos" / "bruto").glob("*.parquet")) if pd.Timestamp(f.stem) >= INICIO_MASSIVE]
    with ThreadPoolExecutor(4) as ex:
        partes += [x for x in ex.map(lambda f: _ler_dia(f, m), fs) if x is not None]
    p = pd.concat(partes, ignore_index=True)
    return p[p["bruto"] > 0].reset_index(drop=True)


def resolver_conflitos(p: pd.DataFrame) -> pd.DataFrame:
    """Ticker que mudou de dono no meio do mês: a troca é o dia do maior salto de preço,
    contando também o salto entre o último pregão do mês anterior e o primeiro do mês.
    Ex.: em 02/03/2020 "IR" deixou de ser a Ingersoll-Rand antiga (US$ 129) e passou à nova (US$ 33)."""
    p = p.sort_values(["tk", "data"]).reset_index(drop=True)
    pid, tk, conf = p["pid"].to_numpy().copy(), p["tk"].to_numpy(), p["conflito"].to_numpy()
    lr = np.r_[np.nan, np.diff(np.log(p["bruto"].to_numpy()))]
    lr[np.r_[True, tk[1:] != tk[:-1]]] = np.nan
    alvo = p.loc[conf, ["tk", "pid", "pid_depois"]].assign(pos=np.flatnonzero(conf))
    for (_, _, novo_pid), g in alvo.groupby(["tk", "pid", "pid_depois"]):
        pos = g["pos"].to_numpy()
        salto = np.abs(np.nan_to_num(lr[pos]))
        pid[pos[int(np.argmax(salto)):]] = novo_pid
    return p.assign(pid=pid)


def carregar_eventos(nome: str, data: str, m: Mapa) -> pd.DataFrame:
    fs = sorted((DADOS / "eventos").glob(f"{nome}_*.parquet"))
    e = pd.concat([d for d in (pd.read_parquet(f) for f in fs) if len(d)], ignore_index=True)
    e["data"] = pd.to_datetime(e[data])
    return codificar(e, m)


def _nome_simples(nome: pd.Series) -> pd.Series:
    n = nome.fillna("").str.lower().str.replace(r"[^a-z0-9 ]", " ", regex=True)
    lixo = (r"\b(class [a-z]|common|ordinary|shares?|stock|inc|corp|corporation|company|co|ltd|limited|plc|lp|l p|"
            r"the|incorporated|new|de|nv|sa)\b")
    return n.str.replace(lixo, " ", regex=True).str.split().str.join(" ")


def emendar(c: pd.DataFrame, precos: pd.DataFrame, splits: pd.DataFrame, m: Mapa) -> tuple[pd.DataFrame, dict]:
    """Conserta cadeias quebradas por falha de cadastro, sem juntar empresas diferentes.

    Mesmo ticker em fotos seguidas, mas com identificação diferente. É a mesma ação se:
      a) o preço seguiu contínuo (sem salto > ~40% já descontando desdobramento) e sem buraco no pregão; ou
      b) o nome é igual e o CIK faltava num dos lados.
    Senão são empresas diferentes que usaram o mesmo ticker (ex.: a Biohaven antiga e a nova, em 2022).
    """
    c = c.sort_values(["ticker", "foto"]).reset_index(drop=True)
    g = c.groupby("ticker")
    ant = pd.DataFrame({k: g[k].shift() for k in ("pid", "foto", "cik", "name")})
    q = c[(c["foto"] - ant["foto"] == 1) & (c["pid"] != ant["pid"])]
    a = ant.loc[q.index]
    nome_igual = (_nome_simples(q["name"]) == _nome_simples(a["name"])).to_numpy()
    falta_id = (q["cik"].isna() | a["cik"].isna()).to_numpy()

    pr = precos.sort_values(["tk", "data"])
    dia = pr["data"].to_numpy().astype("datetime64[D]").astype(np.int64)
    chave = pr["tk"].to_numpy() * 100_000 + dia
    bruto = pr["bruto"].to_numpy()
    sp = {}
    for tk, d, f in zip(splits["tk"], splits["data"].to_numpy().astype("datetime64[D]").astype(np.int64), splits["fator"]):
        sp.setdefault(tk, []).append((d, f))
    datas = m.datas.astype(np.int64)
    continuo = np.zeros(len(q), bool)
    for n, (tk, foto) in enumerate(zip(m.tickers.get_indexer(q["ticker"]), q["foto"])):
        i, j = np.searchsorted(chave, [tk * 100_000 + datas[foto - 1], tk * 100_000 + datas[foto] + 1])
        if j - i < 2:
            continue
        r, d = np.diff(np.log(bruto[i:j])), dia[i:j]
        for ds, f in sp.get(tk, []):
            k = np.searchsorted(d, ds)
            if 0 < k < len(d):
                r[k - 1] += np.log(f)
        continuo[n] = np.abs(r).max() <= 0.35 and np.diff(d).max() <= 6
    junta = continuo | (nome_igual & falta_id)

    pai = np.arange(c["pid"].max() + 1)

    def raiz(i):
        while pai[i] != i:
            pai[i] = pai[pai[i]]
            i = pai[i]
        return i

    for x, y in zip(q["pid"].to_numpy()[junta], a["pid"].to_numpy()[junta].astype(int)):
        rx, ry = raiz(x), raiz(y)
        pai[max(rx, ry)] = min(rx, ry)
    c["pid"] = np.array([raiz(i) for i in range(len(pai))])[c["pid"].to_numpy()]
    return c, {"cadeias_quebradas": len(q), "emendadas": int(junta.sum()), "mantidas_separadas": int((~junta).sum())}


def separar_sobrepostos(c: pd.DataFrame) -> tuple[pd.DataFrame, int]:
    """Se o cadastro deu o mesmo código a duas ações negociadas ao mesmo tempo (ex.: Crane e
    Crane NXT após a cisão), separa. Só emenda ticker A -> B quando B começa onde A termina."""
    c = c.sort_values(["pid", "ticker", "foto"]).reset_index(drop=True)
    alvos = c.loc[c.duplicated(["pid", "foto"], keep=False), "pid"].unique()
    prox, novos = c["pid"].max() + 1, 0
    for pid in alvos:
        g = c[c["pid"] == pid]
        faixa = g.groupby("ticker")["foto"].agg(["min", "max"]).sort_values(["min", "max"])
        grupo: dict[str, int] = {}
        for tk, (ini, fim) in faixa.iterrows():
            pais = [t for t in grupo if -2 <= ini - faixa.loc[t, "max"] <= 1 and faixa.loc[t, "min"] < ini]
            if pais:
                grupo[tk] = grupo[pais[-1]]
            elif not grupo:
                grupo[tk] = pid
            else:
                grupo[tk], prox, novos = prox, prox + 1, novos + 1
        c.loc[g.index, "pid"] = g["ticker"].map(grupo)
    return c, novos


# ---------------------------------------------------------------- eventos conferidos um a um
def carregar_conferidos() -> pd.DataFrame:
    """Eventos que as tabelas do provedor não trazem (ou trazem sem ajuste). Três tipos:

    encerrada  a ação antiga acabou nesta data e o ticker seguiu com outra ação
    continua   a ação antiga continua no ticker `destino`, porque a empresa virou outra companhia
               ou porque o ticker antigo ficou com a parte separada
    entrega    para cada ação, o dono recebeu `quantidade` ações de `destino` (ou dólares, se USD)
               `preco`: só quando a ação entregue está fora da base
               `grupamento`: ações depois / ações antes, quando o número de ações mudou junto; 1 anula um
               desdobramento que a base registrou por engano
    """
    return pd.read_csv(CONFERIDOS, parse_dates=["data"])


def corrigir_identidade(c: pd.DataFrame, ev: pd.DataFrame) -> tuple[pd.DataFrame, list[tuple]]:
    """Refaz o número permanente das ações `encerrada` e `continua`.
    Devolve também (ticker, data, pid até a véspera, pid desde a data), para valer no dia exato."""
    c, cortes, livre = c.copy(), [], c["pid"].max() + 1
    for e in ev[ev["tipo"].isin(["encerrada", "continua"])].itertuples():
        depois = c["data"] >= e.data
        velha = c.loc[(c["ticker"] == e.ticker) & ~depois].sort_values("data")["pid"]
        if velha.empty:
            continue
        velha, segue = velha.iloc[-1], np.zeros(len(c), bool)
        if e.tipo == "continua":
            alvo = c.loc[(c["ticker"] == e.destino) & depois].sort_values("data")["pid"]
            if alvo.empty:
                continue
            segue = ((c["pid"] == alvo.iloc[0]) & depois).to_numpy()
        outra = ((c["pid"] == velha) & depois).to_numpy() & ~segue
        herdeira = c.loc[(c["ticker"] == e.ticker) & depois].sort_values("data")["pid"]
        ja_separada = not outra.any() and len(herdeira) > 0  # o cadastro já trazia as duas ações com números diferentes
        c.loc[outra, "pid"] = livre
        c.loc[segue, "pid"] = velha
        cortes.append((e.ticker, e.data, velha, velha if e.destino == e.ticker else herdeira.iloc[0] if ja_separada else livre))
        if e.tipo == "continua" and e.destino != e.ticker:
            usava = c.loc[(c["ticker"] == e.destino) & ~depois].sort_values("data")["pid"]  # outra empresa pode ter usado o ticker antes
            cortes.append((e.destino, e.data, usava.iloc[-1] if len(usava) else None, velha))
        livre += 1
    return c, cortes


def aplicar_cortes(p: pd.DataFrame, cortes: list[tuple], m: Mapa) -> pd.DataFrame:
    """O cadastro é mensal; aqui a troca de identidade passa a valer no dia certo."""
    pid, tk, data = p["pid"].to_numpy().copy(), p["tk"].to_numpy(), p["data"].to_numpy()
    for ticker, dia, antes, desde in cortes:
        perto = (tk == m.tickers.get_loc(ticker)) & (np.abs(data - np.datetime64(dia)) <= np.timedelta64(45, "D"))
        if antes is not None:
            pid[perto & (data < np.datetime64(dia))] = antes
        pid[perto & (data >= np.datetime64(dia))] = desde
    return p.assign(pid=pid)


def montar_diario(c: pd.DataFrame) -> tuple[pd.DataFrame, dict]:
    m = Mapa(c)
    precos = carregar_precos(m)
    s = carregar_eventos("desdobramentos", "execution_date", m)
    s["fator"] = s["split_to"].astype(float) / s["split_from"].astype(float)
    s = s[(s["fator"] > 0) & (s["fator"] != 1) & (s["data"] <= precos["data"].max())]
    c, diag = emendar(c, precos, s, m)
    c, diag["codigos_sobrepostos_separados"] = separar_sobrepostos(c)
    ev = carregar_conferidos()
    c, cortes = corrigir_identidade(c, ev)
    diag["identidades_corrigidas"] = int(ev["tipo"].isin(["encerrada", "continua"]).sum())
    c.to_parquet(DADOS / "cadastro_encadeado.parquet", index=False)
    m = Mapa(c)
    p = resolver_conflitos(m.rotular(precos)).drop(columns=["conflito", "pid_depois"])
    p = aplicar_cortes(p, cortes, m)
    p = p.sort_values(["pid", "data", "volume"]).drop_duplicates(["pid", "data"], keep="last").reset_index(drop=True)
    calendario = np.sort(p["data"].unique()).astype("datetime64[D]")
    p["dia"] = np.searchsorted(calendario, p["data"].to_numpy().astype("datetime64[D]"))
    pid, tk, dia = p["pid"].to_numpy(), p["tk"].to_numpy(), p["dia"].to_numpy()
    bruto, aj = p["bruto"].to_numpy(), p["ajustado"].to_numpy()
    chave = pid * 100_000 + dia
    mesmo = np.r_[False, pid[1:] == pid[:-1]]
    ant = lambda x: np.r_[np.nan, x[:-1]]  # noqa: E731
    with np.errstate(divide="ignore", invalid="ignore"):
        lr = np.where(mesmo, np.log(bruto / ant(bruto)), np.nan)  # log-variação do preço bruto

    # Quem tinha o ticker na data do evento e quem passou a tê-lo depois: as tabelas às vezes
    # registram o evento antigo sob o ticker novo (ex.: o dividendo da NortonLifeLock sob "GEN").
    seguinte = np.full_like(m.tab, -1)
    prox = np.full(m.tab.shape[1], -1)
    for f in range(m.tab.shape[0] - 1, -1, -1):
        seguinte[f] = prox
        prox = np.where(m.tab[f] >= 0, m.tab[f], prox)

    def candidatos(ev: pd.DataFrame) -> tuple[np.ndarray, np.ndarray]:
        d = ev["data"].to_numpy().astype("datetime64[D]")
        dep = np.clip(np.searchsorted(m.datas, d, side="left"), 0, len(m.datas) - 1)
        antes = np.where(m.datas[dep] == d, dep, np.maximum(dep - 1, 0))
        t = ev["tk"].to_numpy()
        atual = np.where(m.tab[antes, t] >= 0, m.tab[antes, t], m.tab[dep, t])
        depois = np.where(m.tab[dep, t] >= 0, m.tab[dep, t], seguinte[dep, t])
        return np.stack([atual, np.where(depois != atual, depois, seguinte[dep, t])]), np.searchsorted(calendario, d)

    def linha(pids: np.ndarray, dias: np.ndarray) -> np.ndarray:
        """Primeira negociação da ação no dia do evento ou até 5 pregões depois (-1 se não houver)."""
        alvo = pids * 100_000 + dias
        i = np.clip(np.searchsorted(chave, alvo), 0, len(chave) - 1)
        return np.where((pids >= 0) & (chave[i] - alvo >= 0) & (chave[i] - alvo <= 5), i, -1)

    d = carregar_eventos("dividendos", "ex_dividend_date", m)
    d = d[(d["currency"] == "USD") & (d["cash_amount"] > 0) & (d["data"] <= calendario[-1])]
    d = d[["tk", "data", "cash_amount"]].drop_duplicates()
    cand_d, dias_d = candidatos(d)
    # dividendos por linha, para reconhecer grupamento + dividendo especial no mesmo dia
    div_dia: dict[int, float] = {}
    for c_ in (0, 1):
        for i, v in zip(linha(cand_d[c_], dias_d), d["cash_amount"].to_numpy()):
            if i > 0 and v > 0.10 * bruto[i - 1]:
                div_dia[i] = max(v, div_dia.get(i, 0.0))

    # ---- desdobramentos: aceita se o preço bruto reagiu; procura de 3 pregões antes a 5 depois
    fator = np.ones(len(p))
    cand, dias = candidatos(s)
    linhas = [linha(cand[0], dias), linha(cand[1], dias)]
    usados, diag["splits_aceitos"], diag["splits_sem_reacao_no_preco_ignorados"] = set(), 0, 0
    for n, f in enumerate(s["fator"].to_numpy()):
        lf, melhor = np.log(f), (np.inf, -1)
        for i in (linhas[0][n], linhas[1][n]):
            if i < 0:
                continue
            if abs(lf) <= 0.25:  # bonificação pequena ou cisão: não dá para conferir pelo preço
                melhor = (0.0, i)
                break
            for k in range(max(i - 3, 0), min(i + 6, len(lr))):
                if pid[k] == pid[i] and np.isfinite(lr[k]):
                    esperado = lf
                    if 0 < div_dia.get(k, 0.0) < 0.98 * bruto[k - 1]:
                        esperado = lf - np.log(1 - div_dia[k] / bruto[k - 1])  # preço cai pelo dividendo
                    resid = abs(lr[k] + esperado)
                    if resid < abs(lr[k]) and resid < max(0.35, 0.4 * abs(lf)) and resid < melhor[0]:
                        melhor = (resid, k)
        k = melhor[1]
        if k >= 0 and k not in usados:
            fator[k] *= f
            usados.add(k)
            diag["splits_aceitos"] += 1
        elif k < 0 and max(linhas[0][n], linhas[1][n]) >= 0:
            diag["splits_sem_reacao_no_preco_ignorados"] += 1
    p["split"] = fator

    # ---- dividendos em dólar: acima de 10% do preço, só com reação compatível
    cand, dias = cand_d, dias_d
    val = d["cash_amount"].to_numpy()
    div = np.zeros(len(p))
    aceito_por = np.full(len(d), -1)
    diag["dividendos_grandes_sem_reacao_ignorados"] = 0
    grandes = np.zeros(len(d), bool)
    for c_ in (0, 1):
        i = linha(cand[c_], dias)
        ok = (i >= 0) & mesmo[i]
        base = np.where(ok, bruto[i - 1], np.nan)  # preço do pregão anterior
        with np.errstate(divide="ignore", invalid="ignore"):
            peso = val * fator[i] / base
            com, sem = np.abs(np.log(np.exp(lr[i]) * fator[i] + peso)), np.abs(np.log(np.exp(lr[i]) * fator[i]))
        serve = ok & np.where(peso <= 0.10, True, (com < sem) & (com < 0.5))
        grandes |= ok & (peso > 0.10)
        aceito_por = np.where((aceito_por < 0) & serve, i, aceito_por)
    diag["dividendos_grandes_sem_reacao_ignorados"] = int((grandes & (aceito_por < 0)).sum())
    unico = pd.DataFrame({"i": aceito_por, "v": val}).query("i >= 0").drop_duplicates()
    np.add.at(div, unico["i"].to_numpy(), unico["v"].to_numpy())
    p["dividendo"] = div

    # ---- ações ou dinheiro entregues ao dono em cisões e fusões (valor por ação que ele tinha)
    entrega, conferida, sem_preco = np.zeros(len(p)), np.zeros(len(p), bool), []
    dia_ev = p["data"].to_numpy().astype("datetime64[D]")
    por_tk = pd.Series(np.arange(len(p))).groupby(tk).indices

    def primeira(ticker: str, desde: pd.Timestamp) -> int:
        """Linha do primeiro pregão do ticker a partir da data (até 12 dias corridos), ou -1."""
        if ticker not in m.tickers:
            return -1
        i = por_tk.get(m.tickers.get_loc(ticker), np.array([], int))
        ini = desde.to_datetime64().astype("datetime64[D]")
        i = i[(dia_ev[i] >= ini) & (dia_ev[i] <= ini + np.timedelta64(12, "D"))]
        return int(i[np.argmin(dia_ev[i])]) if len(i) else -1

    for e in ev[ev["tipo"] == "entrega"].itertuples():
        i = primeira(e.ticker, e.data)
        if i < 0 or not mesmo[i]:
            continue
        conferida[i] = True
        if e.grupamento > 0:
            fator[i] = e.grupamento
        if e.destino == "USD":
            valor = e.quantidade
        else:
            j = primeira(e.destino, e.data)
            preco = e.preco if e.preco > 0 else bruto[j] if j >= 0 else np.nan
            valor = e.quantidade * preco
        if not np.isfinite(valor):  # sem preço da ação entregue: supõe que o dia ficou no zero a zero
            valor = max(bruto[i - 1] - (bruto[i] + div[i]) * fator[i], 0.0)
            sem_preco.append(e.ticker)
        entrega[i] += valor
    p["split"] = fator
    diag["entregas_de_acoes_ou_dinheiro_somadas"] = f"{int(conferida.sum())} dias; dia neutro por falta de preço: {', '.join(sem_preco) or 'nenhum'}"

    # ---- retorno diário: preço ajustado oficial quando o ticker é o mesmo; senão, bruto x split
    with np.errstate(divide="ignore", invalid="ignore"):
        manual = np.exp(lr) * fator
        oficial = aj / ant(aj)
        usa_oficial = mesmo & np.isfinite(oficial) & np.r_[False, tk[1:] == tk[:-1]] & ~conferida
        # Os dois discordam quando um deles leva em conta um desdobramento que não houve, ou perde um que houve:
        # a M-tron entregou bônus de subscrição e a base registrou "2 por 1". O engano cria um salto; fica o menor.
        usa_oficial &= ~((np.abs(np.log(manual / oficial)) > 0.05) & (np.abs(np.log(manual)) < np.abs(np.log(oficial))))
        ratio = np.where(usa_oficial, oficial, manual)
        rend = np.where(mesmo, (div * fator + entrega) / ant(bruto), 0.0)
        diverge = usa_oficial & (np.abs(np.log(manual / oficial)) > 0.05)
    diag["dias_em_que_calculo_proprio_diverge_do_ajustado_oficial"] = f"{int(diverge.sum())} de {int(usa_oficial.sum()):,}"
    p["ret_preco"] = np.where(mesmo, ratio, 1.0)
    p["ret_total"] = np.where(mesmo, ratio + rend, 1.0)
    p["manual"] = mesmo & ~usa_oficial
    p["trocou_ticker"] = mesmo & np.r_[False, tk[1:] != tk[:-1]]
    for novo_nome, col in (("idx_total", "ret_total"), ("idx_preco", "ret_preco"), ("split_acum", "split")):
        p[novo_nome] = np.exp(pd.Series(np.log(p[col].to_numpy())).groupby(pid).cumsum().to_numpy())
    p["ticker"] = pd.Categorical.from_codes(tk, m.tickers)
    diag["acoes_diferentes"] = int(p["pid"].nunique())
    return p.drop(columns="tk"), diag


if __name__ == "__main__":
    c = encadear(carregar_cadastro())
    print(f"{c.pid.nunique():,} cadeias iniciais em {c.data.nunique()} fotos do cadastro", flush=True)
    p, diag = montar_diario(c)
    p.to_parquet(DADOS / "diario.parquet", index=False)
    print(f"{len(p):,} linhas diárias, {p.data.min():%Y-%m-%d} a {p.data.max():%Y-%m-%d}")
    for k, v in diag.items():
        print(f"  {k}: {v}")
