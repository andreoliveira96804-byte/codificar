"""Gráficos: teste de sanidade anotado e curvas de patrimônio."""

from __future__ import annotations

from pathlib import Path

import matplotlib

matplotlib.use("Agg")  # só salva em arquivo; funciona sem tela

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from matplotlib.lines import Line2D
from matplotlib.ticker import FixedLocator, FuncFormatter, NullLocator

from .config import Config
from .relatorio import num, pct
from .sinais import MEDIAS_ENTRADA, Ativo

# Paleta validada para daltonismo e contraste. Texto nunca usa a cor da série.
AZUL, LARANJA, AGUA, VERMELHO = "#257de0", "#f47230", "#00b894", "#dc3c3d"
TINTA, TINTA_2, GRADE, EIXO, CINZA = "#191919", "#666666", "#e7e7e7", "#c2c2c2", "#9a9a9a"
COR_MEDIA = dict(zip(MEDIAS_ENTRADA, (AZUL, LARANJA)))
MESES = "jan fev mar abr mai jun jul ago set out nov dez".split()

plt.rcParams.update(
    {
        "font.size": 10, "text.color": TINTA, "axes.edgecolor": EIXO, "axes.labelcolor": TINTA_2,
        "xtick.color": TINTA_2, "ytick.color": TINTA_2, "axes.spines.top": False,
        "axes.spines.right": False, "axes.grid": True, "axes.grid.axis": "y", "grid.color": GRADE,
        "axes.axisbelow": True, "axes.titlelocation": "left", "axes.titlesize": 12,
        "axes.titleweight": "bold", "legend.frameon": False,
    }
)  # fmt: skip


# ----------------------------------------------------------------------------- teste de sanidade
def grafico_sanidade(ativo: Ativo, trades: pd.DataFrame, cfg: Config, inicio: str, fim: str, arquivo: Path) -> None:
    """Em cima, o período inteiro. Embaixo, zoom no gatilho mais recente, com o volume."""
    datas = ativo.calendario
    i0 = datas.searchsorted(pd.Timestamp(inicio))
    i1 = datas.searchsorted(pd.Timestamp(fim), side="right") - 1
    gatilhos = [g for g in ativo.gatilhos if i0 <= g.i <= i1]

    fig = plt.figure(figsize=(14, 13 if gatilhos else 6.5), layout="constrained")
    fig.suptitle(
        f"{ativo.ticker}: gatilhos, compras e vendas de {datas[i0].year} a {datas[i1].year}",
        x=0.01, ha="left", fontsize=16, fontweight="bold",
    )  # fmt: skip
    if gatilhos:
        geral, zoom, volume = fig.subplots(3, 1, height_ratios=[5, 5, 1.6])
        _painel_zoom(zoom, volume, ativo, trades, cfg, gatilhos[-1])
    else:
        geral = fig.subplots()

    _precos(geral, ativo, cfg, i0, i1)
    # Em escala logarítmica, a mesma distância vertical é a mesma variação em %.
    geral.set_yscale("log")
    geral.set_title("Período inteiro (escala logarítmica)")
    _eixos_do_periodo(geral, datas, i0, i1)
    _semanas_gatilho(geral, gatilhos)
    _marcar_compras_e_stops(geral, ativo, trades)
    _marcar_saidas(geral, ativo, trades)

    linhas, nomes = geral.get_legend_handles_labels()
    marcas = {
        "Compra (cor da média)": Line2D([], [], ls="", marker="^", ms=10, mfc=TINTA_2, mec="white"),
        "Stop": Line2D([], [], ls="", marker="X", ms=9, mfc=VERMELHO, mec="white"),
        "Saída A, B ou C": Line2D([], [], ls="", marker="o", ms=11, mfc=TINTA, mec="white"),
    }
    fig.legend([*linhas, *marcas.values()], [*nomes, *marcas], loc="outside lower left", ncols=7)
    fig.savefig(arquivo, dpi=150)
    plt.close(fig)


def _painel_zoom(zoom, vol, a: Ativo, trades: pd.DataFrame, cfg: Config, g) -> None:
    datas = a.calendario
    trades = trades[trades["gatilho"] == g.data] if len(trades) else trades
    ultima_compra = datas.get_indexer(trades["entrada"]).max() if len(trades) else g.i + 10
    z0, z1 = max(g.i_inicio - 8, 0), min(ultima_compra + 11, len(datas) - 1)
    x = np.arange(z0, z1 + 1)

    _precos(zoom, a, cfg, z0, z1)
    zoom.set_title(f"Zoom: gatilho de {g.data:%d/%m/%Y} e compras no pullback (candle branco = alta, cinza = baixa)")
    _semanas_gatilho(zoom, [g])
    _marcar_compras_e_stops(zoom, a, trades, detalhado=True)
    zoom.tick_params(labelbottom=False)

    volume, media = a.volume[x] / 1e6, a.volume_medio[x] / 1e6
    vol.bar(x, volume, width=0.7, color=np.where(volume < media, "#cfcfcf", "#7d7d7d"))
    vol.plot(x, media, color=TINTA, lw=1.5)
    vol.set_title(
        f"Volume em milhões (barra clara = abaixo da média de {cfg.volume_janela} dias, a linha preta)", fontsize=10
    )
    _semanas_gatilho(vol, [g], rotulo=False)
    vol.sharex(zoom)
    inicios = [i for i in x if i == z0 or datas[i].week != datas[i - 1].week]
    vol.set_xticks(inicios, [f"{datas[i]:%d/%m}" for i in inicios])
    zoom.set_xlim(z0 - 1, z1 + 1)


def _precos(ax, a: Ativo, cfg: Config, i0: int, i1: int) -> None:
    """Candles em cinza, para as quatro médias se destacarem."""
    x = np.arange(i0, i1 + 1)
    abertura, fechamento = a.abertura[x], a.fechamento[x]
    ax.vlines(x, a.minima[x], a.maxima[x], color=CINZA, lw=0.8, zorder=2)
    ax.bar(
        x, np.abs(fechamento - abertura), bottom=np.minimum(abertura, fechamento), width=0.7, linewidth=0.8,
        edgecolor=CINZA, color=np.where(fechamento >= abertura, "white", CINZA), zorder=2,
    )  # fmt: skip
    for n in MEDIAS_ENTRADA:
        ax.plot(x, a.medias[n][x], color=COR_MEDIA[n], lw=1.8, zorder=3, label=f"{cfg.tipo_media} {n} diária")
    semanais = a.semanal[["magic", "tendencia"]].reindex(a.calendario, method="ffill").to_numpy()[x]
    for valores, cor, n in zip(semanais.T, (AGUA, TINTA), (cfg.sma_magic_line, cfg.sma_tendencia)):
        ax.plot(x, valores, color=cor, lw=1.8, drawstyle="steps-post", zorder=3, label=f"SMA {n} semanal")
    ax.set_ylabel("US$")


def _semanas_gatilho(ax, gatilhos, rotulo: bool = True) -> None:
    for g in gatilhos:
        ax.axvspan(g.i_inicio - 0.5, g.i + 0.5, color=AZUL, alpha=0.12, lw=0, zorder=0)
        if rotulo:
            texto = f"Semana do gatilho\n{'+' if g.forca > 0 else ''}{pct(g.forca)}"
            ax.annotate(
                texto, (g.i_inicio - 0.5, 0.80), xycoords=("data", "axes fraction"), xytext=(-6, 0),
                textcoords="offset points", ha="right", va="top", fontsize=9,
            )  # fmt: skip


def _marcar_compras_e_stops(ax, a: Ativo, trades: pd.DataFrame, detalhado: bool = False) -> None:
    if trades.empty:
        return
    posicao = {d: i for i, d in enumerate(a.calendario)}
    for t in trades.drop_duplicates(["entrada", "media"]).itertuples():
        i, i_toque, cor = posicao[t.entrada], posicao[t.toque], COR_MEDIA[t.media]
        ax.plot(i, t.preco_entrada, "^", ms=12, mfc=cor, mec="white", mew=1.5, zorder=6)
        if detalhado:
            ax.plot(i_toque, a.minima[i_toque], "o", ms=9, mfc=cor, mec="white", mew=1.5, zorder=6)
            ax.hlines(t.stop, i_toque - 0.5, i + 6, color=VERMELHO, lw=1.5, ls=(0, (6, 4)), zorder=4)
            texto = (
                f"Média de {t.media}: toque em {t.toque:%d/%m}\n"
                f"compra em {t.entrada:%d/%m} a {num(t.preco_entrada)}\nstop em {num(t.stop)}"
            )
            _rotulo(ax, texto, (i, a.maxima[i]), (0, 46), "offset points")

    for t in trades[trades["motivo"] == "stop inicial"].drop_duplicates("saida").itertuples():
        i = posicao[t.saida]
        ax.plot(i, t.preco_saida, "X", ms=10, mfc=VERMELHO, mec="white", mew=1.5, zorder=7)
        if detalhado:
            texto = f"stop atingido em {t.saida:%d/%m}\na {num(t.preco_saida)}"
            _rotulo(ax, texto, (i, a.minima[i]), (i, 0.03), ("data", "axes fraction"))


def _marcar_saidas(ax, a: Ativo, trades: pd.DataFrame) -> None:
    """Uma letra por regra de saída. Regras que vendem no mesmo dia aparecem juntas."""
    if trades.empty:
        return
    anterior = None
    for data, grupo in trades[trades["motivo"] != "stop inicial"].groupby("saida"):
        i, preco = a.calendario.get_loc(data), grupo["preco_saida"].iloc[0]
        letras = "/".join(sorted(grupo["regra"].unique()))
        verbo = "Em aberto" if grupo["aberta"].iloc[0] else f"Saída {letras}"
        # Vendas próximas: o texto de uma vai à esquerda da própria linha e o da outra à direita.
        perto = anterior is not None and i - anterior < 40
        anterior = i
        ax.plot(i, preco, "o", ms=17, mfc=TINTA, mec="white", mew=1.5, zorder=7)
        ax.text(i, preco, letras, color="white", ha="center", va="center", fontsize=9, fontweight="bold", zorder=8)
        _rotulo(
            ax, f"{verbo}\n{data:%d/%m} a {num(preco)}", (i, preco), (i, 0.08 if perto else 0.2),
            ("data", "axes fraction"), ha="left" if perto else "right",
        )  # fmt: skip


def _rotulo(ax, texto: str, ponto: tuple, onde: tuple, coordenadas, ha: str = "center") -> None:
    """Texto ligado ao ponto por uma linha fina."""
    ax.annotate(
        texto, ponto, xytext=onde, textcoords=coordenadas, ha=ha, va="bottom", fontsize=9, zorder=9,
        arrowprops={"arrowstyle": "-", "color": TINTA_2, "lw": 0.8, "shrinkA": 0, "shrinkB": 8, "relpos": (
            {"left": 0, "center": 0.5, "right": 1}[ha], 0.5 if ha != "center" else (0 if onde[1] > 1 else 1))},
    )  # fmt: skip


def _eixos_do_periodo(ax, datas: pd.DatetimeIndex, i0: int, i1: int) -> None:
    meses = [i for i in range(i0, i1 + 1) if i == i0 or datas[i].month != datas[i - 1].month]
    nomes = [
        MESES[datas[i].month - 1] + (f"\n{datas[i].year}" if datas[i].month == 1 or i == i0 else "") for i in meses
    ]
    ax.set_xticks(meses, nomes)
    ax.set_xlim(i0 - 3, i1 + 6)
    ax.yaxis.set_major_locator(FixedLocator([10, 20, 30, 50, 75, 100, 150, 200, 300, 400, 600, 1000, 1500, 2000]))
    ax.yaxis.set_minor_locator(NullLocator())
    ax.yaxis.set_major_formatter(FuncFormatter(lambda v, _: num(v, 0)))


# ----------------------------------------------------------------------------- curvas de patrimônio
def grafico_curvas(curvas: dict[str, dict[str, pd.Series]], spy: pd.Series, arquivo: Path) -> None:
    """Um painel por variante de entrada, uma linha por regra de saída e o SPY em cinza."""
    fig, eixos = plt.subplots(1, len(curvas), figsize=(14, 5.4), sharey=True, layout="constrained")
    fig.suptitle(
        f"Patrimônio de US$ {num(spy.iloc[0] / 1000, 0)} mil em cada combinação de entrada e saída, contra o SPY",
        x=0.01, ha="left", fontsize=15, fontweight="bold",
    )  # fmt: skip
    ultimo = spy.index[-1]
    for ax, (entrada, por_saida) in zip(eixos, curvas.items()):
        series = {"SPY": spy} | {f"Saída {s}": c for s, c in por_saida.items()}
        for (nome, serie), cor in zip(series.items(), (CINZA, AZUL, LARANJA, AGUA)):
            ax.plot(serie.index, serie / 1000, color=cor, lw=1.5, label=nome)
        ax.set_title(f"Entrada: {entrada}")
        ax.set_xlim(spy.index[0], ultimo + (ultimo - spy.index[0]) * 0.22)  # espaço para os rótulos
        anos = range(spy.index[1].year, ultimo.year + 1)
        ax.set_xticks([pd.Timestamp(ano, 1, 1) for ano in anos], [str(ano) for ano in anos])
        ax.yaxis.set_major_formatter(FuncFormatter(lambda v, _: num(v, 0)))
    eixos[0].set_ylabel("US$ mil")
    for ax in eixos:  # depois que todos os painéis definiram a escala comum
        _rotular_pontas(ax, ultimo)
    fig.legend(*eixos[0].get_legend_handles_labels(), loc="outside lower left", ncols=4)
    fig.savefig(arquivo, dpi=150)
    plt.close(fig)


def _rotular_pontas(ax, x: pd.Timestamp) -> None:
    """Nome e valor final de cada linha, afastando os rótulos que se sobreporiam."""
    passo = 0.055 * np.diff(ax.get_ylim())[0]
    y = -np.inf
    for linha in sorted(ax.get_lines(), key=lambda linha: linha.get_ydata()[-1]):
        valor = linha.get_ydata()[-1]
        y = max(valor, y + passo)
        ax.annotate(
            f"{linha.get_label()}: {num(valor, 0)}", (x, valor), xytext=(x + pd.Timedelta(days=60), y),
            va="center", fontsize=9, arrowprops={"arrowstyle": "-", "color": TINTA_2, "lw": 0.6},
        )  # fmt: skip
