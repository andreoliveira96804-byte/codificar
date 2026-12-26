"""Sinais: gatilho semanal (watchlist) e entrada no pullback diário."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from .config import Config
from .indicadores import atr, barras_semanais, fim_das_semanas, media_movel

MEDIAS_ENTRADA = (9, 21)
VWAP = "VWAP"  # pullback até a VWAP ancorada no dia do gap, com barras diárias
RECLAIM = "VWAP 2min"  # perda e retomada da VWAP em barras de 2 minutos (ver intradiario.py)


@dataclass(frozen=True)
class Gatilho:
    """Semana T que colocou o ativo na watchlist. Os índices são posições no calendário."""

    data: pd.Timestamp  # último pregão da semana T
    i: int
    i_inicio: int  # primeiro pregão da semana T
    i_limite: int  # último pregão em que a entrada ainda vale
    i_gap: int  # pregão da semana T com o maior gap de abertura; é a âncora da VWAP
    minima_ep: float
    forca: float  # alta na semana T; define a prioridade quando o caixa não dá para todos


@dataclass(frozen=True)
class Entrada:
    ticker: str
    gatilho: Gatilho
    media: int | str  # 9, 21, VWAP ou RECLAIM
    i_toque: int
    i: int  # pregão da compra
    preco: float  # antes do slippage
    na_abertura: bool
    stop: float
    distancia: float = 0.0  # distância entre a mínima do candle de toque e a média
    # Só nas compras em barras de 2 minutos, que mostram o que a barra diária esconde:
    hora: str = ""
    resto_do_dia: tuple[float, float] | None = None  # máxima e mínima do pregão DEPOIS da compra


@dataclass(frozen=True)
class Ativo:
    """Séries de um papel alinhadas ao calendário (NaN nos dias sem negócio)."""

    ticker: str
    calendario: pd.DatetimeIndex
    semanal: pd.DataFrame
    gatilhos: list[Gatilho]
    abertura: np.ndarray
    maxima: np.ndarray
    minima: np.ndarray
    fechamento: np.ndarray
    volume: np.ndarray
    volume_medio: np.ndarray
    dividendo: np.ndarray
    atr: np.ndarray
    medias: dict[int, np.ndarray]
    tendencia: np.ndarray  # SMA 30 da última semana já encerrada em cada dia
    perdeu_magic: np.ndarray  # True no dia em que a semana fechou abaixo da SMA 10
    perdeu_tendencia: np.ndarray  # idem, SMA 30
    i_ultimo: int  # último pregão com preço
    reclaims: dict[int, list[Entrada]] = field(default_factory=dict)  # por `i` do gatilho


# ----------------------------------------------------------------------------- setup semanal
def setup_semanal(
    diario: pd.DataFrame,
    calendario: pd.DatetimeIndex,
    cfg: Config,
    obter_balancos: Callable[[], pd.DataFrame] | None = None,
) -> pd.DataFrame:
    """Avalia as quatro condições da semana T, uma coluna `ok_` para cada."""
    fechamento, volume = diario["Close"], diario["Volume"]
    diario = diario.assign(
        salto_dia=fechamento / fechamento.shift(1) - 1,
        gap=diario["Open"] / fechamento.shift(1) - 1,
        volume_rel_dia=volume / volume.rolling(cfg.volume_janela).mean(),
    )
    s = barras_semanais(diario, calendario)
    s["tendencia"] = s["Close"].rolling(cfg.sma_tendencia).mean()
    s["magic"] = s["Close"].rolling(cfg.sma_magic_line).mean()

    # 1. Base prévia. O shift(1) garante que só entram semanas ANTERIORES a T. Vale a melhor
    #    janela entre 8 e 20 semanas.
    na_base = (s["Close"] <= s["tendencia"] * (1 + cfg.base_margem)).astype(float).shift(1)
    janelas = range(cfg.base_semanas_min, cfg.base_semanas_max + 1)
    s["base"] = pd.concat([na_base.rolling(n).mean() for n in janelas], axis=1).max(axis=1)
    s["ok_base"] = s["base"] > cfg.base_fracao_min

    # 2. Rompimento da SMA 30, com ela achatada ou subindo.
    s["inclinacao"] = s["tendencia"] / s["tendencia"].shift(cfg.inclinacao_semanas) - 1
    s["ok_rompimento"] = (s["Close"] > s["tendencia"]) & (s["inclinacao"] >= cfg.inclinacao_min)

    # 3. Expansão de volume, na semana ou em pelo menos um dia dela.
    s["volume_rel"] = s["Volume"] / s["Volume"].rolling(cfg.volume_janela).mean()
    s["ok_volume"] = (s["volume_rel"] >= cfg.volume_semanal_mult) | (s["volume_rel_dia"] >= cfg.volume_diario_mult)

    # 4. Balanço transformador (Episodic Pivot).
    s["alta"] = s["Close"] / s["Close"].shift(1) - 1
    s["posicao_fechamento"] = (s["Close"] - s["Low"]) / (s["High"] - s["Low"])
    candidatas = s["ok_base"] & s["ok_rompimento"] & s["ok_volume"]
    if cfg.modo_ep == "A":
        saltou = (s["alta"] >= cfg.ep_alta_semanal) | (s["salto_dia"] >= cfg.ep_salto_diario)
        s["ok_ep"] = saltou & (s["posicao_fechamento"] >= cfg.ep_fechamento_min)
    elif candidatas.any():  # só busca balanços de quem passou nas outras três condições
        s["ok_ep"] = s.index.isin(semanas_de_balanco_forte(obter_balancos(), calendario, cfg))
    else:
        s["ok_ep"] = False
    if cfg.ep_gap_min > 0:
        s["ok_ep"] &= s["gap"] >= cfg.ep_gap_min

    s["gatilho"] = candidatas & s["ok_ep"]
    return s


def semanas_de_balanco_forte(balancos: pd.DataFrame, calendario: pd.DatetimeIndex, cfg: Config) -> list[pd.Timestamp]:
    """Semanas (pelo último pregão) em que saiu um balanço transformador. Usado no modo B."""
    fim_semana = fim_das_semanas(calendario)
    semanas = []
    for divulgacao, eps, surpresa in balancos[["eps", "surpresa"]].itertuples():
        # Lucro por ação (EPS) do mesmo trimestre do ano anterior: divulgação ~365 dias antes.
        distancia = abs(balancos.index - (divulgacao - pd.Timedelta(days=365)))
        base = balancos["eps"].iloc[distancia.argmin()] if distancia.min().days <= 45 else np.nan
        cresceu = eps > 0 and base != 0 and (eps - base) / abs(base) >= cfg.eps_crescimento_min
        if not (cresceu or surpresa >= cfg.surpresa_min):
            continue
        # Só o que sai antes do meio-dia é tratado como conhecido no próprio pregão. Na dúvida
        # sobre o horário, a informação vale a partir do pregão seguinte.
        lado = "left" if divulgacao.hour < 12 else "right"
        i = calendario.searchsorted(divulgacao.normalize(), side=lado)
        if i < len(calendario):
            semanas.append(fim_semana.get(calendario[i].to_period("W-FRI")))
    return [s for s in semanas if s is not None]


def preparar_ativo(
    ticker: str,
    diario: pd.DataFrame,
    calendario: pd.DatetimeIndex,
    cfg: Config,
    elegivel: Callable[[pd.Timestamp], bool] = lambda data: True,
    obter_balancos: Callable[[], pd.DataFrame] | None = None,
) -> Ativo:
    """Calcula indicadores e gatilhos. `elegivel(data)` diz se o papel estava no universo."""
    diario = diario[diario.index.isin(calendario)]
    semanal = setup_semanal(diario, calendario, cfg, obter_balancos)

    def alinhar(serie: pd.Series) -> np.ndarray:
        return serie.reindex(calendario).to_numpy(float)

    def no_fim_da_semana(condicao: pd.Series) -> np.ndarray:
        return condicao.reindex(calendario, fill_value=False).to_numpy(bool)

    fechamento, volume = diario["Close"], diario["Volume"]
    minima = alinhar(diario["Low"])
    salto = alinhar(fechamento / fechamento.shift(1) - 1)
    gap = alinhar(diario["Open"] / fechamento.shift(1) - 1)

    datas = [d for d in semanal.index[semanal["gatilho"]] if elegivel(d)]
    posicoes = [calendario.get_loc(d) for d in datas]
    gatilhos = []
    for data, i, proximo in zip(datas, posicoes, posicoes[1:] + [len(calendario) - 1]):
        i_inicio = calendario.searchsorted(data - pd.Timedelta(days=data.weekday()))
        i_gap = i_inicio + int(np.nanargmax(gap[i_inicio : i + 1]))
        if cfg.minima_ep == "semanal":
            minima_ep = semanal.at[data, "Low"]
        else:
            minima_ep = minima[i_inicio + np.nanargmax(salto[i_inicio : i + 1])]
        # Um gatilho novo substitui o anterior, por isso a janela também termina nele.
        limite = min(i + cfg.janela_pregoes, proximo)
        forca = semanal.at[data, "alta"]
        gatilhos.append(Gatilho(data, i, i_inicio, limite, i_gap, minima_ep, forca))

    return Ativo(
        ticker=ticker,
        calendario=calendario,
        semanal=semanal,
        gatilhos=gatilhos,
        abertura=alinhar(diario["Open"]),
        maxima=alinhar(diario["High"]),
        minima=minima,
        fechamento=alinhar(fechamento),
        volume=alinhar(volume),
        volume_medio=alinhar(volume.rolling(cfg.volume_janela).mean()),
        dividendo=np.nan_to_num(alinhar(diario["Dividends"])),
        atr=alinhar(atr(diario, cfg.atr_periodo)),
        medias={n: alinhar(media_movel(fechamento, n, cfg.tipo_media)) for n in {*MEDIAS_ENTRADA, cfg.saida_a_media}},
        tendencia=semanal["tendencia"].reindex(calendario, method="ffill").to_numpy(float),
        perdeu_magic=no_fim_da_semana(semanal["Close"] < semanal["magic"]),
        perdeu_tendencia=no_fim_da_semana(semanal["Close"] < semanal["tendencia"]),
        i_ultimo=calendario.searchsorted(diario.index[-1]),
    )


# ----------------------------------------------------------------------------- entrada diária
def vwap_ancorada(a: Ativo, i: int) -> np.ndarray:
    """VWAP acumulada desde o pregão `i`, com barras diárias (NaN antes dele)."""
    vwap = np.full(len(a.fechamento), np.nan)
    preco = (a.maxima[i:] + a.minima[i:] + a.fechamento[i:]) / 3
    vwap[i:] = np.nancumsum(preco * a.volume[i:]) / np.nancumsum(a.volume[i:])
    return vwap


def setup_perdido(a: Ativo, g: Gatilho, t: int) -> bool:
    """No fechamento de t: o papel perdeu a mínima do EP ou fechou abaixo da SMA 30 semanal?"""
    return bool(a.minima[t] < g.minima_ep or a.fechamento[t] <= a.tendencia[t])


def stop_inicial(minima_pullback: float, atr_do_dia: float, cfg: Config) -> float:
    if cfg.stop_tipo == "percentual":
        return minima_pullback * (1 - cfg.stop_margem)
    return minima_pullback - cfg.stop_atr_mult * atr_do_dia


def buscar_entrada(a: Ativo, g: Gatilho, n_media: int | str, cfg: Config, desde: int = 0) -> Entrada | None:
    """Primeiro pullback válido até a média (9, 21 ou VWAP) dentro da janela do gatilho.

    O recuo é contado a partir do topo mais recente desde a semana do EP. Cada máxima nova
    recomeça a contagem. Entradas antes do pregão `desde` são ignoradas (usado na reentrada).
    """
    media = vwap_ancorada(a, g.i_gap) if n_media == VWAP else a.medias[n_media]
    topo = g.i_inicio + int(np.nanargmax(a.maxima[g.i_inicio : g.i + 1]))
    toque: int | None = None  # candle mais recente do recuo que encostou na média
    secou = False  # algum dia do recuo teve volume abaixo da média de 20 dias?

    def montar(i: int, preco: float, na_abertura: bool, i_sinal: int) -> Entrada | None:
        stop = stop_inicial(np.nanmin(a.minima[topo + 1 : i_sinal + 1]), a.atr[i_sinal], cfg)
        if not preco > stop:  # abriu abaixo do stop, ou sem negócio no dia: não há compra
            return None
        distancia = abs(a.minima[toque] / media[toque] - 1)
        return Entrada(a.ticker, g, n_media, toque, i, preco, na_abertura, stop, distancia)

    for t in range(g.i + 1, g.i_limite + 1):
        # Durante o pregão t: vale a ordem deixada com o que se sabia no fechamento de t-1.
        if cfg.gatilho == "rompimento" and toque is not None:
            gatilho_compra = a.maxima[toque]
            if a.maxima[t] > gatilho_compra:
                if secou and t >= desde:
                    abriu_acima = a.abertura[t] > gatilho_compra
                    preco = a.abertura[t] if abriu_acima else gatilho_compra
                    return montar(t, preco, bool(abriu_acima), t - 1)
                toque = None  # rompeu sem o volume ter secado: espera outro toque

        if setup_perdido(a, g, t):
            return None
        nova_maxima = a.maxima[t] > a.maxima[topo]
        if not nova_maxima:
            secou = secou or bool(a.volume[t] < a.volume_medio[t])
            if a.minima[t] <= media[t] * (1 + cfg.margem_toque):
                toque = t

        if cfg.gatilho == "fechamento" and toque is not None and secou:
            em_alta = a.fechamento[t] > a.fechamento[t - 1]
            if em_alta and a.fechamento[t] > media[t]:
                if desde <= t + 1 <= g.i_limite:
                    entrada = montar(t + 1, a.abertura[t + 1], True, t)
                    if entrada:
                        return entrada
                toque = None

        if nova_maxima:
            topo, toque, secou = t, None, False
    return None


def primeira_entrada(a: Ativo, g: Gatilho, medias: tuple, cfg: Config, desde: int = 0) -> Entrada | None:
    """Variante combinada: fica com o pullback que aciona a compra primeiro.

    No mesmo pregão vence o preço mais baixo (é atingido antes). Persistindo o empate, vale a
    média que ficou mais perto da mínima do candle de toque.
    """
    candidatas = [
        next((e for e in a.reclaims.get(g.i, []) if e.i >= desde), None)
        if n == RECLAIM
        else buscar_entrada(a, g, n, cfg, desde)
        for n in medias
    ]
    return min(
        (e for e in candidatas if e),
        key=lambda e: (e.i, e.preco, e.distancia),
        default=None,
    )
