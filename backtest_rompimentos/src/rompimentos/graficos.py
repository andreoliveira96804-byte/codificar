"""Gráficos do relatório, feitos só a partir dos CSVs de resultados."""
from __future__ import annotations

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from matplotlib.lines import Line2D
from matplotlib.ticker import FuncFormatter

from .caminhos import RELATORIO, RESULTADOS
from .protocolo import NOMES, REGRAS

AZUL, LARANJA, CINZA = "#257de0", "#f47230", "#9a9a9a"
TINTA, TINTA2, GRADE, EIXO = "#191919", "#666666", "#e7e7e7", "#c2c2c2"
FIG = RELATORIO / "figuras"
plt.rcParams.update({"font.family": ["Inter", "DejaVu Sans"], "font.size": 9.5, "text.color": TINTA, "axes.labelcolor": TINTA2, "xtick.color": TINTA2, "ytick.color": TINTA2,
                     "axes.edgecolor": EIXO, "axes.spines.top": False, "axes.spines.right": False, "axes.spines.left": False, "axes.grid": True, "axes.grid.axis": "y",
                     "grid.color": GRADE, "grid.linewidth": .8, "axes.axisbelow": True, "xtick.major.size": 0, "ytick.major.size": 0, "lines.linewidth": 1.6,
                     "lines.solid_joinstyle": "round", "lines.solid_capstyle": "round", "figure.facecolor": "white", "savefig.facecolor": "white"})
FUNDO = dict(facecolor="white", edgecolor="none", pad=.8)          # evita linha passando por trás do rótulo


def virg(x: float, n: int = 2) -> str:
    x = round(float(x), n) + 0.0                                    # sem "−0,00"
    return f"{x:.{n}f}".replace(".", ",").replace("-", "−")


def _ler(nome: str) -> pd.DataFrame:
    return pd.read_csv(RESULTADOS / nome)


def _titulo(fig, titulo: str, sub: str, topo: float) -> None:
    alt = fig.get_figheight()
    fig.text(.02, 1 - .16 / alt, titulo, fontsize=13, fontweight="semibold", va="top")
    fig.text(.02, 1 - .45 / alt, sub, fontsize=9.5, color=TINTA2, va="top", linespacing=1.4)
    fig.subplots_adjust(top=1 - topo / alt)


def _salvar(fig, nome: str) -> None:
    FIG.mkdir(parents=True, exist_ok=True)
    fig.savefig(FIG / f"{nome}.png", dpi=200, metadata={"Software": None})
    plt.close(fig)


def _paineis(amostra: str, titulo: str, sub: str, nome: str, queda: bool) -> None:
    d = _ler("principais/patrimonio_diario.csv").query("amostra == @amostra")
    ref = _ler("principais/referencias_retorno_diario.csv").query("amostra == @amostra")
    x = pd.to_datetime(ref.data)
    serie = {r: d[d.regra == r].patrimonio.to_numpy() for r in REGRAS}
    spy = {r: 1e5 * np.r_[1, np.cumprod(1 + ref[f"spy_exposicao_{r}"].to_numpy())] for r in REGRAS}
    if queda:
        f = lambda v: v / np.maximum.accumulate(v) - 1
        serie, spy = {r: f(v) * 100 for r, v in serie.items()}, {r: f(v) * 100 for r, v in spy.items()}
    else:
        serie, spy = {r: v / 1e3 for r, v in serie.items()}, {r: v / 1e3 for r, v in spy.items()}
    fig, ax = plt.subplots(3, 2, figsize=(8, 8.6), sharex=True, sharey=True)
    for a, r in zip(ax.flat, REGRAS):
        cor = LARANJA if r == "A" else AZUL
        a.plot(x, spy[r][1:], color=CINZA, lw=1.2)
        if r != "A":
            a.plot(x, serie["A"][1:], color=LARANJA, lw=1.0, alpha=.75)
        a.plot(x, serie[r][1:], color=cor)
        a.set_title(f"{r} · {NOMES[r]}", loc="left", fontsize=10, fontweight="semibold", pad=5)
        if queda:
            a.fill_between(x, serie[r][1:], 0, color=cor, alpha=.10, lw=0)
            i = int(np.argmin(serie[r][1:]))
            a.plot(x.iloc[i], serie[r][1:][i], "o", ms=5.5, color=cor, mec="white", mew=1.2)
            dir_ = i < len(x) * .6
            a.annotate(f"{virg(serie[r][1:][i], 1)}%", (x.iloc[i], serie[r][1:][i]), xytext=(7 if dir_ else -7, -3), textcoords="offset points", ha="left" if dir_ else "right", va="center", fontsize=9)
        else:
            a.axhline(100, color=EIXO, lw=.9, zorder=1)
            a.plot(x.iloc[-1], serie[r][-1], "o", ms=5.5, color=cor, mec="white", mew=1.2, clip_on=False, zorder=5)
            a.annotate(f"{serie[r][-1]:.0f}", (x.iloc[-1], serie[r][-1]), xytext=(6, 0), textcoords="offset points", va="center", fontsize=9.5, fontweight="semibold", annotation_clip=False)
    a = ax.flat[0]
    if queda:
        a.set_ylim(min(v.min() for v in serie.values()) * 1.13, 1)
    a.yaxis.set_major_formatter(FuncFormatter(lambda v, _: f"{v:.0f}%".replace("-", "−") if queda else f"{v:.0f}"))
    if amostra == "teste_final":
        a.xaxis.set_major_locator(matplotlib.dates.YearLocator())
        a.xaxis.set_major_formatter(matplotlib.dates.DateFormatter("%Y"))
    else:
        a.xaxis.set_major_locator(matplotlib.dates.MonthLocator(bymonth=(1, 4, 7, 10)))
        a.xaxis.set_major_formatter(FuncFormatter(lambda v, _: {1: "jan", 4: "abr", 7: "jul", 10: "out"}[matplotlib.dates.num2date(v).month]))
    fig.legend(handles=[Line2D([], [], color=AZUL, lw=2, label="Regra do painel"), Line2D([], [], color=LARANJA, lw=2, label="A · rompimento simples"),
                        Line2D([], [], color=CINZA, lw=2, label="SPY com a mesma exposição da regra")], loc="upper left", bbox_to_anchor=(.012, 1 - .78 / 8.6), ncols=3, frameon=False, fontsize=9.5, handlelength=1.4,
               columnspacing=1.6)
    fig.subplots_adjust(left=.07, right=.95, bottom=.04, hspace=.28, wspace=.14)
    _titulo(fig, titulo, sub, 1.42)
    _salvar(fig, nome)


def contrastes() -> None:
    d = _ler("principais/contrastes_contra_A.csv")
    fig, ax = plt.subplots(1, 2, figsize=(8, 3.5), sharey=True)
    for a, (am, tit) in zip(ax, (("teste_final", "Teste final · out/2022 a dez/2025"), ("adicional_2026", "Bloco adicional · 2026"))):
        g = d[d.amostra == am].reset_index(drop=True)
        y = np.arange(len(g))[::-1]
        a.axvline(0, color=TINTA2, lw=1)
        a.hlines(y, g.ic_inf, g.ic_sup, color=AZUL, lw=2, alpha=.45)
        a.plot(g.dif, y, "o", ms=8, color=AZUL, mec="white", mew=1.4)
        for yi, v, p in zip(y, g.dif, g.p_holm):
            a.annotate(f"{'+' if v > 0 else ''}{virg(v)}   p {virg(p, 3 if p < .1 else 2)}", (v, yi), xytext=(0, 9), textcoords="offset points", ha="center", fontsize=8.5, bbox=FUNDO, zorder=4)
        a.set_title(tit, loc="left", fontsize=10, fontweight="semibold")
        a.grid(axis="y", visible=False)
        a.grid(axis="x", visible=True)
        a.xaxis.set_major_formatter(FuncFormatter(lambda v, _: virg(v, 0)))
        a.set_ylim(-.5, len(g) - .25)
    ax[0].set_yticks(y, [f"{c[0]} · {NOMES[c[0]]}" for c in g.contraste], color=TINTA, fontsize=9.5)
    ax[0].set_xlim(-4.7, 4.7)
    ax[1].set_xlim(-4.7, 4.7)
    fig.subplots_adjust(left=.23, right=.98, bottom=.08, wspace=.06)
    _titulo(fig, "Só a diferença de E se distingue de zero no teste final, e ela não se repetiu em 2026", "Diferença de Sharpe líquido contra A. Barra: intervalo de 95%. p: ajustado por Holm para cinco comparações.", 1.1)
    _salvar(fig, "contrastes")


def calendario() -> None:
    d = _ler("robustez/calendario_por_atraso.csv")
    d = d[(d.amostra == "teste_final") & (d.regra != "A")]
    fig, a = plt.subplots(figsize=(8, 3.6))
    ordem = [r for r in REGRAS if r != "A"][::-1]
    a.axvline(0, color=TINTA2, lw=1)
    for y, r in enumerate(ordem):
        g = d[d.regra == r]
        v = g.dif_sharpe_contra_A.to_numpy()
        a.hlines(y, v.min(), v.max(), color=AZUL, lw=1.4, alpha=.35)
        a.plot(v[1:], np.full(len(v) - 1, y), "o", ms=8, color=AZUL, mec="white", mew=1.2)
        a.plot(v[0], y, "o", ms=10, color=LARANJA, mec="white", mew=1.4, zorder=5)
        a.plot([v.mean()] * 2, [y - .28, y + .28], color=TINTA, lw=1.8, zorder=6)
        a.annotate(f"média {'+' if v.mean() >= .005 else ''}{virg(v.mean())}", (v.mean(), y + .28), xytext=(0, 3), textcoords="offset points", ha="center", fontsize=8.5, bbox=FUNDO, zorder=4)
    a.set_yticks(range(len(ordem)), [f"{r} · {NOMES[r]}" for r in ordem], color=TINTA, fontsize=9.5)
    a.set_ylim(-.5, len(ordem) - .3)
    a.grid(axis="y", visible=False)
    a.grid(axis="x", visible=True)
    a.xaxis.set_major_formatter(FuncFormatter(lambda v, _: virg(v, 1)))
    fig.legend(handles=[Line2D([], [], marker="o", ls="", ms=8, color=LARANJA, label="Início registrado"), Line2D([], [], marker="o", ls="", ms=7, color=AZUL, label="Início 1 a 10 pregões depois"),
                        Line2D([], [], color=TINTA, lw=1.8, label="Média das 11 datas")], loc="upper left", bbox_to_anchor=(.012, 1 - .78 / 3.6), ncols=3, frameon=False, fontsize=9.5, columnspacing=1.6, handletextpad=.4)
    fig.subplots_adjust(left=.23, right=.98, bottom=.09)
    _titulo(fig, "A vantagem de E encolhe quando a carteira começa em outro dia", "Diferença de Sharpe contra A no teste final. Diagnóstico feito depois do teste, fora do protocolo.", 1.25)
    _salvar(fig, "calendario")


def eventos() -> None:
    d = _ler("eventos/resumo_por_horizonte.csv").query("h == 10")
    fig, ax = plt.subplots(1, 2, figsize=(8, 3.6), sharey=True, sharex=True)
    for a, (am, tit) in zip(ax, (("teste_final", "Teste final · out/2022 a dez/2025"), ("adicional_2026", "Bloco adicional · 2026"))):
        g = d[d.amostra == am].set_index("regra").loc[list(REGRAS)[::-1]] * 1
        y = np.arange(len(g))
        a.axvline(0, color=TINTA2, lw=1)
        a.hlines(y, g.exc_ic_inf * 100, g.exc_ic_sup * 100, color=AZUL, lw=2, alpha=.45)
        a.plot(g.excesso_spy * 100, y, "o", ms=8, color=AZUL, mec="white", mew=1.4)
        for yi, v in zip(y, g.excesso_spy * 100):
            a.annotate(f"{'+' if v > 0 else ''}{virg(v)}%", (v, yi), xytext=(0, 8), textcoords="offset points", ha="center", fontsize=8.5, bbox=FUNDO, zorder=4)
        a.set_title(tit, loc="left", fontsize=10, fontweight="semibold")
        a.grid(axis="y", visible=False)
        a.grid(axis="x", visible=True)
        a.xaxis.set_major_formatter(FuncFormatter(lambda v, _: f"{virg(v, 0)}%"))
        a.set_ylim(-.5, len(g) - .3)
    ax[0].set_yticks(y, [f"{r} · {NOMES[r]}" for r in g.index], color=TINTA, fontsize=9.5)
    fig.subplots_adjust(left=.23, right=.98, bottom=.09, wspace=.10)
    _titulo(fig, "Em média, nenhum sinal rendeu mais que o SPY no teste final", "Retorno líquido por sinal em 10 pregões menos o do SPY nas mesmas datas. Barra: intervalo de 95% por blocos de datas.", 1.1)
    _salvar(fig, "eventos")


def _lista(x: list[str]) -> str:
    return x[0] if len(x) == 1 else ", ".join(x[:-1]) + " e " + x[-1]


def main() -> None:
    m = _ler("principais/metricas.csv")
    t, a = m[m.amostra == "teste_final"].set_index("regra"), m[m.amostra == "adicional_2026"].set_index("regra")
    ganhou, o = list(t.index[t.retorno_total > 0]), a.retorno_total.sort_values(ascending=False).index
    dd = -t.drawdown_max.sort_values(ascending=False) * 100
    c = _ler("principais/contrastes_contra_A.csv").set_index(["amostra", "contraste"])
    # os títulos afirmam resultados; se os dados mudarem, o gráfico não sai com um título falso
    assert list(c.loc["teste_final"].query("p_holm < .05 and dif > 0").index) == ["E-A"] and (c.loc["adicional_2026"].p_holm >= .05).all() and c.loc[("adicional_2026", "E-A"), "dif"] < 0
    assert (_ler("eventos/resumo_por_horizonte.csv").query("h == 10 and amostra == 'teste_final'").excesso_spy < 0).all()
    k = _ler("robustez/calendario_por_atraso.csv").query("amostra == 'teste_final' and regra == 'E'").dif_sharpe_contra_A.to_numpy()
    assert k[0] == k.max()
    _paineis("teste_final", f"Patrimônio no teste final: só {_lista(ganhou)} terminaram com lucro", "US$ mil, líquido de 10 pontos-base por lado. Cada conta começou com 100.", "patrimonio_teste_final", False)
    _paineis("teste_final", f"Quedas no teste final: de {dd.iloc[0]:.0f}% ({dd.index[0]}) a {dd.iloc[-1]:.0f}% ({dd.index[-1]})", "Distância até o pico anterior do patrimônio. O ponto marca a pior queda de cada regra.", "drawdown_teste_final", True)
    _paineis("adicional_2026", f"Patrimônio em 2026: {o[0]} e {o[1]} lideraram, {o[-1]} ficou em último", "US$ mil, líquido de 10 pontos-base por lado. Cada conta recomeçou com 100.", "patrimonio_2026", False)
    _paineis("adicional_2026", "Quedas em 2026", "Distância até o pico anterior do patrimônio. O ponto marca a pior queda de cada regra.", "drawdown_2026", True)
    contrastes()
    calendario()
    eventos()


if __name__ == "__main__":
    main()
