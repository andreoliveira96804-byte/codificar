"""Simulador de carteira, um pregão de cada vez.

Ordem dos eventos no dia (cada passo só usa o que já se sabia naquele momento):
  1. Abertura: credita dividendos e executa as saídas decididas no fechamento anterior.
  2. Entradas: primeiro as que executam na abertura, depois os rompimentos durante o pregão.
  3. Durante o pregão: stop inicial e, se ligada, a parcial em +3R.
  4. Fechamento: avalia as regras de saída (executadas amanhã) e marca a carteira a mercado.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass

import numpy as np
import pandas as pd

from .config import Config
from .sinais import Ativo, Entrada, primeira_entrada

SAIDAS = ("A", "B", "C")
PREGOES_SEM_PRECO = 5  # sem cotação por mais tempo que isto até o fim: saiu da bolsa


@dataclass
class Posicao:
    ativo: Ativo
    entrada: Entrada
    tentativa: int  # 1 = primeira entrada do gatilho; 2 = reentrada
    qtd: int
    preco: float  # com slippage
    custo: float  # desembolso total, com corretagem
    risco: float  # quanto se perde, em dinheiro, se o stop for atingido (1R)
    ultimo_preco: float
    qtd_inicial: int = 0
    recebido: float = 0.0  # vendas líquidas + dividendos
    preco_parcial: float = np.nan
    fechamentos_abaixo: int = 0
    motivo_saida: str = ""  # preenchido no fechamento; a venda sai na abertura seguinte


@dataclass(frozen=True)
class Resultado:
    capital: pd.Series  # patrimônio no fechamento de cada pregão
    exposicao: pd.Series  # fração do patrimônio investida
    trades: pd.DataFrame


class Carteira:
    """Caixa, posições abertas e histórico de trades. Sem alavancagem: o caixa nunca fica negativo."""

    def __init__(self, cfg: Config):
        self.cfg = cfg
        self.caixa = cfg.capital
        self.abertas: dict[str, Posicao] = {}
        self.trades: list[dict] = []

    def comprar(self, ativo: Ativo, entrada: Entrada, tentativa: int, patrimonio: float) -> None:
        """Tamanho = o menor entre o risco de 1,5% e o teto de 20% do patrimônio.

        Se faltar caixa, a posição encolhe até o que couber. Abaixo de `caixa_minimo` do tamanho
        calculado o sinal é ignorado, para não encher a estatística de posições irrelevantes.
        """
        cfg = self.cfg
        preco = entrada.preco * (1 + cfg.slippage)
        risco_por_acao = preco - entrada.stop
        alvo = min(
            cfg.risco_por_trade * patrimonio / risco_por_acao,
            cfg.alocacao_max * patrimonio / preco,
        )
        cabe = self.caixa / (preco * (1 + cfg.corretagem))
        qtd = int(min(alvo, cabe))
        if qtd < 1 or cabe < cfg.caixa_minimo * alvo:
            return
        custo = qtd * preco * (1 + cfg.corretagem)
        self.caixa -= custo
        self.abertas[ativo.ticker] = Posicao(
            ativo, entrada, tentativa, qtd, preco, custo, qtd * risco_por_acao, preco, qtd
        )

    def creditar(self, pos: Posicao, valor: float) -> None:
        self.caixa += valor
        pos.recebido += valor

    def vender(self, pos: Posicao, qtd: int, preco: float) -> None:
        self.creditar(pos, qtd * preco * (1 - self.cfg.corretagem))
        pos.qtd -= qtd

    def encerrar(self, pos: Posicao, i: int, preco: float, motivo: str) -> None:
        """Vende tudo a mercado (com slippage) e registra o trade."""
        preco *= 1 - self.cfg.slippage
        self.vender(pos, pos.qtd, preco)
        del self.abertas[pos.ativo.ticker]
        self.registrar(pos, i, preco, motivo, pos.recebido - pos.custo)

    def registrar(self, pos: Posicao, i: int, preco: float, motivo: str, lucro: float) -> None:
        datas, e = pos.ativo.calendario, pos.entrada
        self.trades.append(
            {
                "ticker": e.ticker,
                "gatilho": e.gatilho.data,
                "toque": datas[e.i_toque],
                "media": e.media,
                "entrada": datas[e.i],
                "hora": e.hora,
                "preco_entrada": pos.preco,
                "stop": e.stop,
                "qtd": pos.qtd_inicial,
                "preco_parcial": pos.preco_parcial,
                "saida": datas[i],
                "preco_saida": preco,
                "motivo": motivo,
                "lucro": lucro,
                "retorno": lucro / pos.custo,
                "r": lucro / pos.risco,
                "aberta": motivo == "em aberto",
            }
        )


def minima_antes_da_compra(pos: Posicao, i: int) -> bool:
    """No dia de uma compra por rompimento, a mínima do pregão veio antes dela?

    A barra diária não informa a ordem. Usamos a mesma hipótese do TradingView: o preço visita
    primeiro o extremo mais próximo da abertura. E, se fechou abaixo do stop, foi estopado com
    certeza. Conferido com barras de 1 minuto em 30 casos reais (2022-2026): acertou 29.
    """
    a, e = pos.ativo, pos.entrada
    if e.na_abertura or e.resto_do_dia or a.fechamento[i] <= e.stop:
        return False
    return a.maxima[i] - a.abertura[i] >= a.abertura[i] - a.minima[i]


def simular(ativos: dict[str, Ativo], medias: tuple, saida: str, cfg: Config) -> Resultado:
    """Roda uma combinação de variante de entrada (`medias`) e regra de saída ("A", "B" ou "C")."""
    calendario = next(iter(ativos.values())).calendario
    n = len(calendario)
    inicio = max(calendario.searchsorted(pd.Timestamp(cfg.inicio)), 1)

    agenda: dict[int, list[tuple[Ativo, Entrada, int]]] = defaultdict(list)

    def agendar(ativo: Ativo, gatilho, desde: int, tentativa: int) -> None:
        if tentativa <= cfg.max_entradas:
            entrada = primeira_entrada(ativo, gatilho, medias, cfg, desde)
            if entrada:
                agenda[entrada.i].append((ativo, entrada, tentativa))

    for ativo in ativos.values():
        for gatilho in ativo.gatilhos:
            agendar(ativo, gatilho, gatilho.i + 1, 1)

    carteira = Carteira(cfg)

    def encerrar(pos: Posicao, i: int, preco: float, motivo: str) -> None:
        carteira.encerrar(pos, i, preco, motivo)
        agendar(pos.ativo, pos.entrada.gatilho, i + 1, pos.tentativa + 1)

    patrimonio = cfg.capital
    capital, exposicao = [patrimonio], [0.0]

    for i in range(inicio, n):
        # 1. Abertura
        for pos in list(carteira.abertas.values()):
            abertura = pos.ativo.abertura[i]
            if np.isnan(abertura):
                continue
            carteira.creditar(pos, pos.qtd * pos.ativo.dividendo[i])
            if pos.motivo_saida:
                encerrar(pos, i, abertura, pos.motivo_saida)

        # 2. Entradas. Se faltar caixa, a prioridade é de quem teve o EP mais forte. Quando o
        #    horário da compra é conhecido, vale antes a ordem de chegada.
        ordens = agenda.pop(i, [])
        ordens.sort(key=lambda o: (not o[1].na_abertura, o[1].hora, -o[1].gatilho.forca, o[1].ticker))
        for ativo, entrada, tentativa in ordens:
            if ativo.ticker not in carteira.abertas:
                carteira.comprar(ativo, entrada, tentativa, patrimonio)

        # 3. Durante o pregão. Se stop e alvo da parcial caem no mesmo dia, vale o pior: o stop.
        for pos in list(carteira.abertas.values()):
            a, stop = pos.ativo, pos.entrada.stop
            comprada_hoje = pos.entrada.i == i
            maxima, minima = a.maxima[i], a.minima[i]
            if comprada_hoje and pos.entrada.resto_do_dia:
                maxima, minima = pos.entrada.resto_do_dia
            if minima <= stop and not (comprada_hoje and minima_antes_da_compra(pos, i)):
                abriu_abaixo = not comprada_hoje and a.abertura[i] < stop
                encerrar(pos, i, a.abertura[i] if abriu_abaixo else stop, "stop inicial")
            elif cfg.parcial and saida == "A" and np.isnan(pos.preco_parcial):
                alvo = pos.preco + cfg.parcial_r * (pos.preco - stop)
                qtd = int(pos.qtd * cfg.parcial_fracao)
                if qtd and maxima >= alvo:  # ordem limitada: sem slippage
                    pos.preco_parcial = alvo if comprada_hoje else max(alvo, a.abertura[i])
                    carteira.vender(pos, qtd, pos.preco_parcial)

        # 4. Fechamento
        investido = 0.0
        for pos in list(carteira.abertas.values()):
            a, fechamento = pos.ativo, pos.ativo.fechamento[i]
            if not np.isnan(fechamento):
                pos.ultimo_preco = fechamento
                abaixo = fechamento < a.medias[cfg.saida_a_media][i]
                pos.fechamentos_abaixo = pos.fechamentos_abaixo + 1 if abaixo else 0
            if saida == "A" and pos.fechamentos_abaixo >= cfg.saida_a_fechamentos:
                pos.motivo_saida = f"{cfg.saida_a_fechamentos} fech. abaixo da {cfg.tipo_media} {cfg.saida_a_media}"
            elif saida == "B" and a.perdeu_magic[i]:
                pos.motivo_saida = f"semana abaixo da SMA {cfg.sma_magic_line}"
            elif a.perdeu_tendencia[i]:  # teto de proteção de todas as saídas; é a própria Saída C
                pos.motivo_saida = f"semana abaixo da SMA {cfg.sma_tendencia}"
            if i == a.i_ultimo and i < n - PREGOES_SEM_PRECO:
                encerrar(pos, i, pos.ultimo_preco, "saiu da bolsa")
            else:
                investido += pos.qtd * pos.ultimo_preco
        patrimonio = carteira.caixa + investido
        capital.append(patrimonio)
        exposicao.append(investido / patrimonio)

    # O que sobrou aberto entra na estatística pelo último preço, marcado como "em aberto".
    for pos in carteira.abertas.values():
        lucro = pos.recebido + pos.qtd * pos.ultimo_preco - pos.custo
        carteira.registrar(pos, n - 1, pos.ultimo_preco, "em aberto", lucro)

    datas = calendario[inicio - 1 :]
    return Resultado(
        capital=pd.Series(capital, index=datas),
        exposicao=pd.Series(exposicao, index=datas),
        trades=pd.DataFrame(carteira.trades),
    )
