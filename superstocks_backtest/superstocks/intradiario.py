"""Compra no reclaim da VWAP ancorada, em barras de 2 minutos (opcional: `--vwap 2min`).

VWAP (Volume Weighted Average Price) é o preço médio ponderado pelo volume. Ancorada na abertura
do dia do gap, ela mostra quanto pagou, em média, quem comprou depois da notícia. Reclaim é a
retomada: o preço fecha uma barra abaixo da VWAP e, depois, volta a fechar acima.

O Yahoo só guarda 60 dias de barras de 2 minutos. Estas vêm da Massive (antiga Polygon.io), que
exige uma chave na variável de ambiente MASSIVE_API_KEY.
"""

from __future__ import annotations

import os
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from functools import partial
from pathlib import Path

import numpy as np
import pandas as pd
import requests
from requests.adapters import HTTPAdapter
from urllib3.util import Retry

from .config import Config
from .sinais import RECLAIM, Ativo, Entrada, Gatilho, setup_perdido, stop_inicial

URL = "https://api.massive.com"
COLUNAS = {"o": "abertura", "h": "maxima", "l": "minima", "c": "fechamento", "v": "volume"}


# ----------------------------------------------------------------------------- sinal
def buscar_reclaims(a: Ativo, g: Gatilho, barras: pd.DataFrame, cfg: Config) -> list[Entrada]:
    """Todas as compras possíveis na janela do gatilho, no máximo uma por pregão.

    O sinal nasce no fechamento de uma barra e a compra sai na abertura da barra seguinte.
    """
    entradas = []
    dias = {i: {c: dia[c].to_numpy() for c in dia} | {"hora": dia.index} for i, dia in barras.groupby("i")}
    topo = g.i_inicio + int(np.nanargmax(a.maxima[g.i_inicio : g.i + 1]))
    i_perda = None  # último pregão em que o preço fechou uma barra abaixo da VWAP, sem retomá-la
    if g.i in dias and dias[g.i]["fechamento"][-1] < dias[g.i]["vwap"][-1]:
        i_perda = g.i

    for i in range(g.i + 1, g.i_limite + 1):
        # O que se sabia no fechamento de ontem.
        if i - 1 > g.i:
            if setup_perdido(a, g, i - 1):
                break
            if a.maxima[i - 1] > a.maxima[topo]:
                topo = i - 1
        if i not in dias:
            continue

        d = dias[i]
        abaixo, acima = d["fechamento"] < d["vwap"], d["fechamento"] > d["vwap"]
        minima_ate = np.minimum.accumulate(d["minima"])  # mínima do dia até cada barra
        if cfg.stop_reclaim == "dia":
            stop = np.round(minima_ate - 0.01, 4)
        else:
            minima_pullback = np.fmin.reduce(a.minima[topo + 1 : i], initial=np.inf)
            stop = stop_inicial(np.minimum(minima_ate, minima_pullback), a.atr[i - 1], cfg)

        perdida = np.maximum.accumulate(abaixo) | (i_perda is not None)
        sinal = perdida & acima & (minima_ate >= g.minima_ep)
        # Se a barra seguinte já abre abaixo do stop, não há compra: espera o próximo sinal.
        compras = 1 + np.flatnonzero(sinal[:-1] & (d["abertura"][1:] > stop[:-1]))
        if len(compras):
            k = compras[0]
            i_toque = i if abaixo[:k].any() else i_perda
            resto_do_dia = d["maxima"][k:].max(), d["minima"][k:].min()
            entradas.append(
                Entrada(
                    a.ticker, g, RECLAIM, i_toque, i, d["abertura"][k], False, stop[k - 1],
                    hora=f"{d['hora'][k]:%H:%M}", resto_do_dia=resto_do_dia,
                )
            )  # fmt: skip
            i_perda, abaixo = None, abaixo[k:]
        if abaixo.any():
            i_perda = i
    return entradas


def com_reclaims(ativos: dict[str, Ativo], cfg: Config, cache: Path) -> tuple[dict[str, Ativo], int]:
    """Ativos com as compras em 2 minutos calculadas, e quantos gatilhos não têm essas barras.

    Gatilho sem barras de 2 minutos sai do teste, para todas as entradas disputarem os mesmos sinais.
    """
    inicio = max(pd.Timestamp(cfg.inicio), pd.Timestamp(cfg.inicio_2min))
    tarefas = [(a, g) for a in ativos.values() for g in a.gatilhos if a.calendario[g.i_gap] >= inicio]
    faltam = sum(not _arquivo(cache, a, g).exists() for a, g in tarefas)
    if faltam:
        print(f"  baixando barras de 2 minutos de {faltam} gatilhos...", flush=True)

    def calcular(tarefa: tuple[Ativo, Gatilho], sessao: requests.Session) -> list[Entrada] | None:
        barras = barras_2min(*tarefa, cache, sessao)
        return None if barras is None else buscar_reclaims(*tarefa, barras, cfg)

    with _sessao() as sessao, ThreadPoolExecutor(4) as executor:
        resultados = list(executor.map(partial(calcular, sessao=sessao), tarefas))

    com_dados = {(a.ticker, g.i): r for (a, g), r in zip(tarefas, resultados) if r is not None}
    novos = {}
    for t, a in ativos.items():
        gatilhos = [g for g in a.gatilhos if (t, g.i) in com_dados]
        novos[t] = replace(a, gatilhos=gatilhos, reclaims={g.i: com_dados[t, g.i] for g in gatilhos})
    return novos, len(tarefas) - len(com_dados)


# ----------------------------------------------------------------------------- dados
def barras_2min(a: Ativo, g: Gatilho, cache: Path, sessao: requests.Session | None = None) -> pd.DataFrame | None:
    """Barras do pregão regular, do dia do gap ao fim da janela, com a VWAP acumulada desde a primeira.

    A coluna `i` é o pregão no calendário. None = a Massive não tem o papel nesse período.
    """
    arquivo = _arquivo(cache, a, g)
    if not arquivo.exists():
        sessao = sessao or _sessao()
        inicio, fim = (f"{a.calendario[i]:%Y-%m-%d}" for i in (g.i_gap, g.i_limite))
        # Depois de uma troca de ticker, o histórico pode ter ficado no símbolo antigo.
        for simbolo in _simbolos(sessao, a.ticker):
            bruto = _baixar(sessao, simbolo, inicio, fim)
            if _na_escala_do_diario(bruto, a, g) is not None:
                arquivo.parent.mkdir(parents=True, exist_ok=True)
                parcial = arquivo.with_suffix(".tmp")  # interromper o programa não deixa arquivo pela metade
                bruto.to_csv(parcial, compression="gzip")
                parcial.replace(arquivo)
                break
        else:
            return None
    barras = _na_escala_do_diario(pd.read_csv(arquivo, index_col=0, parse_dates=True), a, g)
    if barras is None:
        return None
    preco = (barras["maxima"] + barras["minima"] + barras["fechamento"]) / 3
    return barras.assign(vwap=(preco * barras["volume"]).cumsum() / barras["volume"].cumsum())


def _na_escala_do_diario(barras: pd.DataFrame, a: Ativo, g: Gatilho) -> pd.DataFrame | None:
    """Põe os preços na escala dos diários; None se faltam pregões ou se o papel é outro.

    As duas fontes ajustam cisões de um jeito diferente, mas a razão entre elas é constante. Se ela
    varia dentro da janela, o ticker pertencia a outra empresa.
    """
    dias = barras.index.normalize()
    if len(barras) == 0 or dias[0] != a.calendario[g.i_gap]:
        return None
    if dias.nunique() < 0.9 * (g.i_limite - g.i_gap + 1):
        return None
    i = a.calendario.get_indexer(dias)
    ultimo = np.flatnonzero(np.r_[i[1:] != i[:-1], True])  # última barra de cada pregão
    razao = a.fechamento[i[ultimo]] / barras["fechamento"].to_numpy()[ultimo]
    escala = np.nanmedian(razao)
    if not np.nanmax(np.abs(razao / escala - 1)) < 0.05:
        return None
    if abs(escala - 1) < 0.005:  # é só o leilão de fechamento, que as barras de 2 minutos não mostram
        escala = 1.0
    precos = ["abertura", "maxima", "minima", "fechamento"]
    return barras.assign(i=i, **{c: barras[c] * escala for c in precos})


def pregao_regular(barras: pd.DataFrame) -> pd.DataFrame:
    """Das 9:30 às 16:00 de Nova York, ou até as 13:00 nas vésperas de feriado."""
    minuto = barras.index.hour * 60 + barras.index.minute
    mes, dia = barras.index.month, barras.index.day
    depois_do_thanksgiving = (mes == 11) & (barras.index.day_of_week == 4) & (dia >= 23) & (dia <= 29)
    fecha_cedo = depois_do_thanksgiving | ((mes == 7) & (dia == 3)) | ((mes == 12) & (dia == 24))
    return barras[(minuto >= 9 * 60 + 30) & (minuto < np.where(fecha_cedo, 13 * 60, 16 * 60))]


def _arquivo(cache: Path, a: Ativo, g: Gatilho) -> Path:
    return cache / "2min" / f"{a.ticker}_{a.calendario[g.i_gap]:%Y%m%d}_{a.calendario[g.i_limite]:%Y%m%d}.csv.gz"


def _sessao() -> requests.Session:
    sessao = requests.Session()
    falhas = Retry(total=6, backoff_factor=2, status_forcelist=(500, 502, 503, 504), respect_retry_after_header=False)
    sessao.mount("https://", HTTPAdapter(max_retries=falhas))
    if chave := os.environ.get("MASSIVE_API_KEY"):
        sessao.headers["Authorization"] = f"Bearer {chave}"
    return sessao


def _consultar(sessao: requests.Session, url: str, **parametros) -> dict:
    for _ in range(40):
        resposta = sessao.get(url, params=parametros, timeout=60)
        if resposta.status_code != 429:
            break
        time.sleep(60)  # passou do limite de consultas por minuto (5, no plano gratuito)
    if resposta.status_code == 401:
        raise SystemExit("A Massive recusou a chave. Defina a variavel de ambiente MASSIVE_API_KEY.")
    if resposta.status_code in (403, 404):  # fora do plano contratado, ou ticker inexistente
        return {}
    resposta.raise_for_status()
    return resposta.json()


def _simbolos(sessao: requests.Session, ticker: str):
    """O ticker e, só se ele não servir, os que a empresa usou antes."""
    ticker = ticker.replace("-", ".")
    yield ticker
    trocas = _consultar(sessao, f"{URL}/vX/reference/tickers/{ticker}/events", types="ticker_change")
    for evento in trocas.get("results", {}).get("events", []):
        if evento["ticker_change"]["ticker"] != ticker:
            yield evento["ticker_change"]["ticker"]


def _baixar(sessao: requests.Session, simbolo: str, inicio: str, fim: str) -> pd.DataFrame:
    url = f"{URL}/v2/aggs/ticker/{simbolo}/range/2/minute/{inicio}/{fim}"
    parametros = {"adjusted": "true", "sort": "asc", "limit": 50_000}
    linhas = []
    while url:
        pagina = _consultar(sessao, url, **parametros)
        linhas += pagina.get("results", [])
        url, parametros = pagina.get("next_url"), {}
    df = pd.DataFrame(linhas, columns=["t", *COLUNAS]).rename(columns=COLUNAS)
    df.index = pd.to_datetime(df.pop("t"), unit="ms", utc=True).dt.tz_convert("America/New_York").dt.tz_localize(None)
    return pregao_regular(df.rename_axis("horario"))
