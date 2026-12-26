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
from .sinais import MEDIAS_ENTRADA, RECLAIM, VWAP, Ativo, Gatilho, vwap_ancorada

# Paleta validada para daltonismo e contraste. Texto nunca usa a cor da série.
AZUL, LARANJA, AGUA, MAGENTA, VERMELHO = "#257de0", "#f47230", "#00b894", "#b0379b", "#dc3c3d"
TINTA, TINTA_2, GRADE, EIXO, CINZA = "#191919", "#666666", "#e7e7e7", "#c2c2c2", "#9a9a9a"
COR_MEDIA = dict(zip((*MEDIAS_ENTRADA, VWAP, RECLAIM), (AZUL, LARANJA, MAGENTA, MAGENTA)))
NOME_VWAP = "VWAP ancorada no dia do gap"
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
    if len(trades):  # as compras em barras de 2 minutos têm um gráfico próprio
        trades = trades[trades["media"] != RECLAIM]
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
    if cfg.vwap != "nao":
        for n, g in enumerate(gatilhos):
            _linha_vwap(geral, ativo, g, g.i_limite, na_legenda=n == 0)
    _marcar_compras_e_stops(geral, ativo, trades)
    _marcar_saidas(geral, ativo, trades)

    linhas, nomes = geral.get_legend_handles_labels()
    marcas = {
        "Compra (cor da média)": Line2D([], [], ls="", marker="^", ms=10, mfc=TINTA_2, mec="white"),
        "Stop": Line2D([], [], ls="", marker="X", ms=9, mfc=VERMELHO, mec="white"),
        "Saída A, B ou C": Line2D([], [], ls="", marker="o", ms=11, mfc=TINTA, mec="white"),
    }
    fig.legend([*linhas, *marcas.values()], [*nomes, *marcas], loc="outside lower left", ncols=8)
    fig.savefig(arquivo, dpi=150)
    plt.close(fig)


def _painel_zoom(zoom, vol, a: Ativo, trades: pd.DataFrame, cfg: Config, g) -> None:
    datas = a.calendario
    trades = trades[trades["gatilho"] == g.data] if len(trades) else trades
    ultima_compra = datas.get_indexer(trades["entrada"]).max() if len(trades) else g.i + 10
    z0, z1 = max(g.i_inicio - 8, 0), min(ultima_compra + 11, len(datas) - 1)
    x = np.arange(z0, z1 + 1)

    _precos(zoom, a, cfg, z0, z1)
    if cfg.vwap != "nao":
        _linha_vwap(zoom, a, g, z1)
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
    _candles(ax, x, a.abertura[x], a.maxima[x], a.minima[x], a.fechamento[x])
    for n in MEDIAS_ENTRADA:
        ax.plot(x, a.medias[n][x], color=COR_MEDIA[n], lw=1.8, zorder=3, label=f"{cfg.tipo_media} {n} diária")
    semanais = a.semanal[["magic", "tendencia"]].reindex(a.calendario, method="ffill").to_numpy()[x]
    for valores, cor, n in zip(semanais.T, (AGUA, TINTA), (cfg.sma_magic_line, cfg.sma_tendencia)):
        ax.plot(x, valores, color=cor, lw=1.8, drawstyle="steps-post", zorder=3, label=f"SMA {n} semanal")
    ax.set_ylabel("US$")


def _candles(ax, x, abertura, maxima, minima, fechamento) -> None:
    ax.vlines(x, minima, maxima, color=CINZA, lw=0.8, zorder=2)
    ax.bar(
        x, np.abs(fechamento - abertura), bottom=np.minimum(abertura, fechamento), width=0.7, linewidth=0.8,
        edgecolor=CINZA, color=np.where(fechamento >= abertura, "white", CINZA), zorder=2,
    )  # fmt: skip


def _linha_vwap(ax, a: Ativo, g: Gatilho, ate: int, na_legenda: bool = True) -> None:
    x = np.arange(g.i_gap, ate + 1)
    ax.plot(x, vwap_ancorada(a, g.i_gap)[x], color=MAGENTA, lw=2, zorder=4, label=NOME_VWAP if na_legenda else None)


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
    anterior, altura = -np.inf, 46
    for t in trades.drop_duplicates(["entrada", "media"]).sort_values("entrada").itertuples():
        i, i_toque, cor = posicao[t.entrada], posicao[t.toque], COR_MEDIA[t.media]
        ax.plot(i, t.preco_entrada, "^", ms=12, mfc=cor, mec="white", mew=1.5, zorder=6)
        if detalhado:
            ax.plot(i_toque, a.minima[i_toque], "o", ms=9, mfc=cor, mec="white", mew=1.5, zorder=6)
            ax.hlines(t.stop, i_toque - 0.5, i + 6, color=VERMELHO, lw=1.5, ls=(0, (6, 4)), zorder=4)
            nome = t.media if t.media == VWAP else f"Média de {t.media}"
            texto = (
                f"{nome}: toque em {t.toque:%d/%m}\n"
                f"compra em {t.entrada:%d/%m} a {num(t.preco_entrada)}\nstop em {num(t.stop)}"
            )
            altura = 96 if altura == 46 and i - anterior < 8 else 46  # compras próximas: textos em alturas alternadas
            anterior = i
            _rotulo(ax, texto, (i, a.maxima[i]), (0, altura), "offset points")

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


# ----------------------------------------------------------------------------- compra em barras de 2 minutos
def grafico_reclaim(a: Ativo, g: Gatilho, barras: pd.DataFrame, trades: pd.DataFrame, arquivo: Path) -> None:
    """Em cima, as compras do gatilho no gráfico diário. Embaixo, a primeira delas em barras de 2 minutos."""
    trades = trades[trades["gatilho"] == g.data].drop_duplicates("entrada").sort_values("entrada")
    fig, (diario, intradia) = plt.subplots(2, 1, figsize=(14, 11), layout="constrained")
    fig.suptitle(
        f"{a.ticker}: compra quando o preço retoma a VWAP ancorada em {a.calendario[g.i_gap]:%d/%m/%Y}",
        x=0.01, ha="left", fontsize=16, fontweight="bold",
    )  # fmt: skip
    _reclaims_no_diario(diario, a, g, trades)
    primeira = trades.iloc[0]
    _reclaim_em_2min(intradia, barras[barras["i"] == a.calendario.get_loc(primeira["entrada"])], primeira)
    for ax in (diario, intradia):
        ax.set_ylabel("US$")
        ax.yaxis.set_major_formatter(FuncFormatter(lambda v, _: num(v, 0)))
    marcas = {
        "Compra": Line2D([], [], ls="", marker="^", ms=10, mfc=MAGENTA, mec="white"),
        "Stop": Line2D([], [], color=VERMELHO, lw=1.5, ls=(0, (6, 4)), marker="X", ms=9, mec="white"),
    }
    linhas, nomes = intradia.get_legend_handles_labels()
    fig.legend([*linhas, *marcas.values()], [*nomes, *marcas], loc="outside lower left", ncols=3)
    fig.savefig(arquivo, dpi=150)
    plt.close(fig)


def _reclaims_no_diario(ax, a: Ativo, g: Gatilho, trades: pd.DataFrame) -> None:
    posicao = {d: i for i, d in enumerate(a.calendario)}
    i0, i1 = max(g.i_gap - 9, 0), min(posicao[trades["entrada"].max()] + 14, len(a.calendario) - 1)
    x = np.arange(i0, i1 + 1)
    _candles(ax, x, a.abertura[x], a.maxima[x], a.minima[x], a.fechamento[x])
    _linha_vwap(ax, a, g, i1)
    lista = []
    for n, t in enumerate(trades.itertuples(), start=1):
        i, fim, estopada = posicao[t.entrada], min(posicao[t.saida], i1), t.motivo == "stop inicial"
        ax.hlines(t.stop, i - 0.4, fim + 0.4, color=VERMELHO, lw=1.5, ls=(0, (6, 4)), zorder=4)
        ax.plot(i, t.preco_entrada, "^", ms=12, mfc=MAGENTA, mec="white", mew=1.5, zorder=6)
        ax.annotate(
            str(n), (i, a.maxima[i]), xytext=(0, 5), textcoords="offset points", ha="center", fontweight="bold",
            fontsize=11, zorder=9,
        )  # fmt: skip
        if estopada:
            ax.plot(fim, t.preco_saida, "X", ms=10, mfc=VERMELHO, mec="white", mew=1.5, zorder=7)
        fim_da_historia = (
            f"stop atingido em {t.saida:%d/%m}, a {num(t.preco_saida)}" if estopada else "stop não atingido"
        )
        lista.append(
            f"{n}. {t.entrada:%d/%m} às {t.hora}: compra a {num(t.preco_entrada)}, stop em {num(t.stop)}\n"
            f"    {fim_da_historia}"
        )
    # Antes do gap o preço era menor, então o alto à esquerda está sempre livre.
    fundo = {"facecolor": "white", "edgecolor": "none", "pad": 4}
    ax.text(0.01, 0.97, "\n".join(lista), transform=ax.transAxes, va="top", linespacing=1.5, zorder=9, bbox=fundo)
    ax.set_title("Gráfico diário: cada compra, numerada, e o stop dela (candle branco = alta, cinza = baixa)")
    ax.set_xticks(x[::2], [f"{a.calendario[i]:%d/%m}" for i in x[::2]])


def _reclaim_em_2min(ax, dia: pd.DataFrame, t: pd.Series) -> None:
    """O pregão da compra `t`: onde o preço perde a VWAP, onde a retoma e o que aconteceu depois."""
    x, horas = np.arange(len(dia)), [f"{h:%H:%M}" for h in dia.index]
    minima = dia["minima"].to_numpy()
    _candles(ax, x, dia["abertura"], dia["maxima"], minima, dia["fechamento"])
    ax.plot(x, dia["vwap"], color=MAGENTA, lw=2, zorder=4, label=NOME_VWAP)
    ax.set_title(f"Compra 1, em {t['entrada']:%d/%m/%Y}, em barras de 2 minutos (horário de Nova York)")
    ax.set_xticks(x[::15], horas[::15])
    na_altura = ("data", "axes fraction")

    compra = horas.index(t["hora"])
    perdas = np.flatnonzero(dia["fechamento"].to_numpy()[:compra] < dia["vwap"].to_numpy()[:compra])
    if len(perdas):
        k = perdas[0]
        _rotulo(ax, f"{horas[k]}: fecha\nabaixo da VWAP", (k, minima[k]), (k, 0.05), na_altura)
    ax.plot(compra, t["preco_entrada"], "^", ms=12, mfc=MAGENTA, mec="white", mew=1.5, zorder=6)
    texto = f"{t['hora']}: a barra anterior fechou acima da VWAP (reclaim); compra a {num(t['preco_entrada'])}"
    _rotulo(ax, texto, (compra, t["preco_entrada"]), (compra + 3, 0.90), na_altura, ha="left")

    toques = np.flatnonzero(minima[compra:] <= t["stop"])
    fim = compra + toques[0] if len(toques) else len(dia) - 1
    ax.hlines(t["stop"], compra, len(dia) - 1, color=VERMELHO, lw=1.5, ls=(0, (6, 4)), zorder=4)
    if len(toques):
        ax.plot(fim, t["preco_saida"], "X", ms=10, mfc=VERMELHO, mec="white", mew=1.5, zorder=7)
        texto = f"{horas[fim]}: atinge o stop, venda a {num(t['preco_saida'])}"
        _rotulo(ax, texto, (fim, t["preco_saida"]), (fim + 6, 0.78), na_altura, ha="left")


# ----------------------------------------------------------------------------- eixos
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
    linhas = -(-len(curvas) // 3)
    fig, eixos = plt.subplots(linhas, 3, figsize=(14, 5.4 * linhas), sharey=True, squeeze=False, layout="constrained")
    for ax in eixos.flat[len(curvas) :]:
        ax.remove()
    eixos = eixos.flat[: len(curvas)]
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
        if ax.get_subplotspec().is_first_col():
            ax.set_ylabel("US$ mil")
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
