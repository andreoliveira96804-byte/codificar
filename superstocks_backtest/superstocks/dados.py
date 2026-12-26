"""Dados: preços diários, composição histórica do S&P 500 e balanços trimestrais.

Tudo fica salvo em CSV na pasta de cache. Rodar de novo com o mesmo período usa exatamente
os mesmos números, mesmo que o Yahoo revise o histórico depois.
"""

from __future__ import annotations

import io
import logging
from collections import defaultdict
from pathlib import Path

import numpy as np
import pandas as pd
import requests
import yfinance as yf
from yfinance.exceptions import YFTickerMissingError

COLUNAS = ["Open", "High", "Low", "Close", "Adj Close", "Volume", "Dividends"]
URL_ATUAL = "https://en.wikipedia.org/wiki/List_of_S%26P_500_companies"
URL_MUDANCAS = "https://en.wikipedia.org/wiki/Historical_components_of_the_S%26P_500"

# Empresas que só trocaram de ticker: o Yahoo guarda o histórico no símbolo novo.
RENOMEADOS = {
    "ADS": "BFH", "ARNC": "HWM", "CDAY": "DAY", "DWDP": "DD", "FBHS": "FBIN",
    "GPS": "GAP", "HFC": "DINO", "SATS": "ECHO", "WLTW": "WTW",
}  # fmt: skip

# Trocas que a Wikipedia trata como mudança de nome, mas em que o ticker novo tem, no Yahoo, o
# passado de outra ação. SW era a Smurfit Kappa, irlandesa, até ela se fundir com a WestRock (WRK).
MUDANCAS_FALTANTES = pd.DataFrame([("2024-07-08", "SW", "WRK")], columns=["data", "entrou", "saiu"])

logging.getLogger("yfinance").setLevel(logging.CRITICAL)  # o resumo das falhas é nosso


# ----------------------------------------------------------------------------- preços
def baixar_precos(tickers: list[str], inicio: str, fim: str, cache: Path) -> dict[str, pd.DataFrame]:
    """Preços diários por ticker. Quem não tem dados no Yahoo fica fora do resultado.

    "Close" vem ajustado por desdobramentos, mas NÃO por dividendos: é o preço que aparece no
    gráfico do TradingView. Os dividendos vêm à parte e o simulador os credita no caixa.
    """
    pasta = cache / f"precos_{inicio}_{fim}"
    pasta.mkdir(parents=True, exist_ok=True)
    faltam = [t for t in tickers if not _arquivo(pasta, t).exists()]
    # O pregão de hoje fica de fora: a barra pode estar incompleta. (No yfinance, `end` não entra.)
    hoje = pd.Timestamp.now(tz="America/New_York").tz_localize(None).normalize()
    fim_exclusivo = str(min(pd.Timestamp(fim) + pd.Timedelta(days=1), hoje).date())

    for i in range(0, len(faltam), 100):
        lote = faltam[i : i + 100]
        print(f"  baixando precos {i + 1}-{i + len(lote)} de {len(faltam)}...", flush=True)
        bruto = yf.download(
            lote, start=inicio, end=fim_exclusivo, auto_adjust=False, actions=True,
            group_by="ticker", threads=8, progress=False,
        )  # fmt: skip
        for t in lote:
            tem_dados = t in bruto.columns.get_level_values(0) and bruto[t]["Close"].notna().any()
            _salvar_precos(bruto[t] if tem_dados else _baixar_um(t, inicio, fim_exclusivo), pasta, t)

    precos = {t: pd.read_csv(_arquivo(pasta, t), index_col=0, parse_dates=True) for t in tickers}
    return {t: df for t, df in precos.items() if len(df)}


def _arquivo(pasta: Path, ticker: str) -> Path:
    return pasta / f"{ticker}_diario.csv"


def _baixar_um(ticker: str, inicio: str, fim_exclusivo: str) -> pd.DataFrame:
    """Segunda tentativa, individual, para separar 'não existe no Yahoo' de falha temporária.

    Só o primeiro caso devolve tabela vazia (e entra no cache). Erro de rede ou limite de
    requisições interrompe o programa, para o universo não encolher em silêncio.
    """
    yf.config.debug.hide_exceptions = False
    try:
        df = yf.Ticker(ticker).history(start=inicio, end=fim_exclusivo, auto_adjust=False)
    except YFTickerMissingError:
        return pd.DataFrame(columns=COLUNAS)
    finally:
        yf.config.debug.hide_exceptions = True
    df.index = df.index.tz_localize(None).normalize()
    return df


def _salvar_precos(df: pd.DataFrame, pasta: Path, ticker: str) -> None:
    df = df.reindex(columns=COLUNAS).dropna(subset=["Open", "High", "Low", "Close"])
    # O Yahoo às vezes arredonda a máxima para baixo da abertura; a barra precisa ser coerente.
    df["High"] = df[["Open", "High", "Low", "Close"]].max(axis=1)
    df["Low"] = df[["Open", "High", "Low", "Close"]].min(axis=1)
    df["Dividends"] = df["Dividends"].fillna(0.0)
    df.index.name = "Date"
    df.round(5).to_csv(_arquivo(pasta, ticker))


# ----------------------------------------------------------------------------- S&P 500
def membros_sp500(cache: Path) -> dict[str, list[tuple[pd.Timestamp, pd.Timestamp]]]:
    """Períodos [entrada, saída) de cada ação no índice, reconstruídos de trás para frente.

    Usar a lista de hoje no passado seria trapaça: ela só contém quem sobreviveu e quem subiu
    o bastante para entrar no índice. Aqui cada ação só é elegível enquanto era de fato membro.
    """
    atual = _tabela_wikipedia(URL_ATUAL, cache / "sp500_atual.csv")
    mudancas = pd.concat([_tabela_wikipedia(URL_MUDANCAS, cache / "sp500_mudancas.csv"), MUDANCAS_FALTANTES])
    mudancas["data"] = pd.to_datetime(mudancas["data"])

    saida = {_ticker_yahoo(t): pd.Timestamp.max for t in atual["ticker"]}  # quem está dentro agora
    periodos = defaultdict(list)
    for data, grupo in mudancas.sort_values("data", ascending=False).groupby("data", sort=False):
        entrou = {_ticker_yahoo(t) for t in grupo["entrou"].dropna()}
        saiu = {_ticker_yahoo(t) for t in grupo["saiu"].dropna()}
        for t in entrou - saiu:
            if t in saida:
                periodos[t].append((data, saida.pop(t)))
        for t in saiu - entrou:
            saida.setdefault(t, data)
    for t, fim in saida.items():
        periodos[t].append((pd.Timestamp.min, fim))
    return dict(periodos)


def cobertura_sp500(
    membros: dict[str, list[tuple[pd.Timestamp, pd.Timestamp]]], precos: dict[str, pd.DataFrame], dias: pd.DatetimeIndex
) -> tuple[float, list[str]]:
    """Quanto do índice tem preço no Yahoo, e quais ações ficaram de fora na prática.

    O Yahoo apaga o histórico de empresas compradas: às vezes sobra uma barra solta, às vezes o
    ticker passa a ser de outra empresa. Por isso conta os dias em que a ação era membro E tinha
    preço. O que falta aqui é o viés de sobrevivência que resta no teste.
    """
    dias_membro = dias_com_preco = 0
    sem_dados = []
    for ticker, periodos in membros.items():
        era_membro = np.any([(dias >= entrou) & (dias < saiu) for entrou, saiu in periodos], axis=0)
        tinha_preco = era_membro & (dias.isin(precos[ticker].index) if ticker in precos else False)
        dias_membro += era_membro.sum()
        dias_com_preco += tinha_preco.sum()
        if 2 * tinha_preco.sum() < era_membro.sum():
            sem_dados.append(ticker)
    return dias_com_preco / dias_membro, sorted(sem_dados)


def _ticker_yahoo(ticker: str) -> str:
    return RENOMEADOS.get(ticker, ticker).replace(".", "-")


def _tabela_wikipedia(url: str, arquivo: Path) -> pd.DataFrame:
    if not arquivo.exists():
        resposta = requests.get(url, headers={"User-Agent": "Mozilla/5.0 (backtest)"}, timeout=60)
        resposta.raise_for_status()
        for tabela in pd.read_html(io.StringIO(resposta.text)):
            colunas = tabela.columns
            if "Symbol" in colunas:
                tabela = pd.DataFrame({"ticker": tabela["Symbol"]})
                break
            if colunas.nlevels == 2 and {"Added", "Removed"} <= set(colunas.get_level_values(0)):
                tabela = pd.DataFrame(
                    {
                        "data": pd.to_datetime(tabela.iloc[:, 0]),
                        "entrou": tabela[("Added", "Ticker")],
                        "saiu": tabela[("Removed", "Ticker")],
                    }
                )
                break
        else:
            raise RuntimeError(f"A Wikipedia mudou o formato da tabela em {url}")
        arquivo.parent.mkdir(parents=True, exist_ok=True)
        tabela.to_csv(arquivo, index=False)
    return pd.read_csv(arquivo, keep_default_na=False, na_values=[""])


# ----------------------------------------------------------------------------- balanços (modo B)
def baixar_balancos(ticker: str, cache: Path) -> pd.DataFrame:
    """Balanços com data e hora reais de divulgação (horário de Nova York).

    Colunas: eps (lucro por ação) e surpresa (0,10 = veio 10% acima da estimativa).
    O Yahoo não informa surpresa de receita. Se você tiver outra base, substitua o CSV do
    ticker em cache/balancos e use em `surpresa` a maior entre a de lucro e a de receita.
    """
    arquivo = cache / "balancos" / f"{ticker}_balancos.csv"
    if not arquivo.exists():
        bruto = yf.Ticker(ticker).get_earnings_dates(limit=100)
        if bruto is None:  # pode ser falha temporária: não vai para o cache, a próxima execução tenta de novo
            print(f"  {ticker}: sem balancos no Yahoo, nao gera gatilho no modo B", flush=True)
            return pd.DataFrame({"eps": [], "surpresa": []}, index=pd.DatetimeIndex([]))
        df = pd.DataFrame({"eps": bruto["Reported EPS"], "surpresa": bruto["Surprise(%)"] / 100})
        df.index = df.index.tz_convert("America/New_York").tz_localize(None)
        df.index.name = "divulgacao"
        arquivo.parent.mkdir(parents=True, exist_ok=True)
        df.dropna(subset=["eps"]).sort_index().to_csv(arquivo)
    return pd.read_csv(arquivo, index_col=0, parse_dates=True)
