"""Relatório em texto: tabela comparativa e teste de sanidade de um papel (DELL)."""

from __future__ import annotations

import pandas as pd

from .config import Config
from .sinais import Ativo


# ----------------------------------------------------------------------------- formatação pt-BR
def num(x: float, casas: int = 2) -> str:
    if pd.isna(x):
        return "-"
    return f"{x:,.{casas}f}".translate(str.maketrans(",.", ".,"))


def pct(x: float, casas: int = 1) -> str:
    return "-" if pd.isna(x) else num(100 * x, casas) + "%"


def dia(d: pd.Timestamp) -> str:
    return f"{d:%d/%m/%Y}"


def nome_da_media(media: int | str, cfg: Config) -> str:
    return media if isinstance(media, str) else f"{cfg.tipo_media} {media}"


# ----------------------------------------------------------------------------- comparativo
def texto_comparativo(tabela: pd.DataFrame) -> str:
    formatos = {
        "Retorno": ("retorno_total", pct),
        "CAGR": ("cagr", pct),
        "Max DD": ("max_drawdown", pct),
        "Win rate": ("win_rate", pct),
        "Payoff": ("payoff", num),
        "Profit factor": ("profit_factor", num),
        "Sharpe": ("sharpe", num),
        "R medio": ("r_medio", num),
        "Trades": ("trades", lambda x: num(x, 0)),
        "Exposicao": ("exposicao", lambda x: pct(x, 0)),
    }
    colunas = {titulo: tabela[c].map(f) for titulo, (c, f) in formatos.items()}
    return pd.DataFrame({"Entrada": tabela["entrada"], "Saida": tabela["saida"], **colunas}).to_string(index=False)


def legenda_saidas(cfg: Config) -> str:
    parcial = f", com 1/3 realizado em +{num(cfg.parcial_r, 0)}R" if cfg.parcial else ""
    return (
        f"Saidas: A = {cfg.saida_a_fechamentos} fechamentos diarios seguidos abaixo da "
        f"{cfg.tipo_media} {cfg.saida_a_media}{parcial}\n"
        f'        B = fechamento semanal abaixo da SMA {cfg.sma_magic_line} ("Magic Line")\n'
        f"        C = fechamento semanal abaixo da SMA {cfg.sma_tendencia}\n"
        "R = resultado dividido pelo risco inicial da operacao (perder 1R = perder o que o stop previa)"
    )


# ----------------------------------------------------------------------------- teste de sanidade
def texto_sanidade(ativo: Ativo, trades: pd.DataFrame, cfg: Config, inicio: str, fim: str) -> str:
    """Conferência dos gatilhos e log de trades do papel simulado sozinho."""
    s = ativo.semanal.loc[inicio:fim]
    linhas = []
    for g in ativo.gatilhos:
        if g.data in s.index:
            semana, dia_do_gap = s.loc[g.data], dia(ativo.calendario[g.i_gap])
            gap = f"  Dia do gap      {dia_do_gap}, com gap de abertura de {pct(semana['gap'])}"
            linhas += [f"Gatilho semanal em {dia(g.data)}", *_conferir(semana, cfg), gap, ""]
    if not linhas:
        linhas += ["Nenhum gatilho semanal no periodo.", ""]

    rejeitadas = s[s["ok_ep"] & ~s["gatilho"]]
    if len(rejeitadas):
        motivos = {
            "ok_base": "sem base previa",
            "ok_rompimento": "SMA 30 perdida ou caindo",
            "ok_volume": "volume fraco",
        }
        linhas.append("Semanas com Episodic Pivot que NAO viraram gatilho:")
        for data, semana in rejeitadas.iterrows():
            faltou = ", ".join(texto for coluna, texto in motivos.items() if not semana[coluna])
            linhas.append(f"  {dia(data)}: alta de {pct(semana['alta'])}, rejeitada por: {faltou}")
        linhas.append("")

    if trades.empty:
        return "\n".join([*linhas, "Nenhum trade no periodo."])
    log = pd.DataFrame(
        {
            "Entrada": trades["variante"],
            "Saida": trades["regra"],
            "Gatilho": trades["gatilho"].map(dia),
            "Pullback": trades["toque"].map(dia),
            "Media": trades["media"].map(lambda n: nome_da_media(n, cfg)),
            "Compra": (trades["entrada"].map(dia) + " " + trades["hora"]).str.strip(),
            "Preco": trades["preco_entrada"].map(num),
            "Stop": trades["stop"].map(num),
            "Venda": trades["saida"].map(dia),
            "Preco ": trades["preco_saida"].map(num),
            "Retorno": trades["retorno"].map(pct),
            "R": trades["r"].map(num),
            "Motivo": trades["motivo"],
        }
    )
    return "\n".join([*linhas, log.to_string(index=False)])


def _conferir(semana: pd.Series, cfg: Config) -> list[str]:
    """As quatro condições do setup, com o valor medido e o mínimo exigido."""
    inclinacao, minima = pct(semana["inclinacao"]), pct(cfg.inclinacao_min, 0)
    if cfg.modo_ep == "A":
        ep = (
            f"semana {pct(semana['alta'])} (min. {pct(cfg.ep_alta_semanal, 0)}), melhor dia "
            f"{pct(semana['salto_dia'])} (min. {pct(cfg.ep_salto_diario, 0)}), fechou a "
            f"{pct(semana['posicao_fechamento'], 0)} da amplitude (min. {pct(cfg.ep_fechamento_min, 0)})"
        )
    else:
        ep = "balanco forte divulgado na semana (modo B)"
    return [
        f"  Base previa     {pct(semana['base'], 0)} das semanas abaixo ou perto da SMA 30 "
        f"(min. mais de {pct(cfg.base_fracao_min, 0)})",
        f"  Rompimento      fechou a {num(semana['Close'])}, com a SMA 30 em {num(semana['tendencia'])}; "
        f"SMA 30 variou {inclinacao} em {cfg.inclinacao_semanas} semanas (min. {minima})",
        f"  Volume          semana {num(semana['volume_rel'], 1)}x a media (min. {num(cfg.volume_semanal_mult, 1)}x) "
        f"ou melhor dia {num(semana['volume_rel_dia'], 1)}x (min. {num(cfg.volume_diario_mult, 1)}x)",
        f"  Episodic Pivot  {ep}",
    ]
