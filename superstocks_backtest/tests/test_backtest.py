"""Testes com dados sintéticos: rodam sem internet, em poucos segundos."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from superstocks.config import Config
from superstocks.dados import cobertura_sp500, membros_sp500
from superstocks.indicadores import barras_semanais
from superstocks.metricas import metricas_capital, metricas_trades
from superstocks.simulador import simular
from superstocks.sinais import VWAP, preparar_ativo, primeira_entrada, semanas_de_balanco_forte

FERIADOS = pd.to_datetime(["2020-04-10", "2021-04-02", "2022-04-15"])  # sextas-feiras santas
CALENDARIO = pd.bdate_range("2019-01-01", "2023-12-29").difference(FERIADOS)
SEM_CUSTO = {"slippage": 0.0, "corretagem": 0.0, "inicio": "2019-02-01"}
SEXTA_DO_EP = pd.Timestamp("2021-03-12")


def papel_com_gatilho(depois) -> pd.DataFrame:
    """Um ano de lado perto de 100, a semana do EP até 120 e o que vier em `depois`.

    Cada barra é uma tupla (abertura, máxima, mínima, fechamento, volume).
    """
    datas = CALENDARIO[CALENDARIO >= "2020-01-06"]
    n_base = datas.get_loc(SEXTA_DO_EP) - 4
    barras = [(100, 101, 99, 100 + 0.2 * (-1) ** i, 1000) for i in range(n_base)]
    barras += [(100, 101, 99, 100, 1000)] * 4 + [(112, 121, 111, 120, 5000), *depois]
    colunas = ["Open", "High", "Low", "Close", "Volume"]
    return pd.DataFrame(barras, columns=colunas, index=datas[: len(barras)], dtype=float).assign(Dividends=0.0)


# Depois do EP: dois dias de recuo com volume seco; o segundo encosta na EMA 9 (que está em 108).
RECUO = [(120, 120.5, 116, 117, 800), (117, 118, 109, 113, 700)]
STOP = 109 * 0.995  # mínima do recuo menos 0,5% = 108,455


def aleatorio(semente: int) -> pd.DataFrame:
    """Passeio aleatório com saltos de volume, para gerar muitos gatilhos."""
    r = np.random.default_rng(semente)
    n = len(CALENDARIO)
    retorno = r.normal(0, 0.02, n)
    volume = r.lognormal(10, 0.4, n)
    saltos = r.random(n) < 0.03
    retorno[saltos] += r.uniform(0.08, 0.25, saltos.sum())
    volume[saltos] *= 5
    fechamento = 50 * np.exp(np.cumsum(retorno - 0.0045))
    abertura = np.r_[fechamento[0], fechamento[:-1]] * (1 + r.normal(0, 0.005, n))
    maxima = np.maximum(abertura, fechamento) * (1 + r.uniform(0, 0.015, n))
    minima = np.minimum(abertura, fechamento) * (1 - r.uniform(0, 0.015, n))
    colunas = {"Open": abertura, "High": maxima, "Low": minima, "Close": fechamento, "Volume": volume}
    return pd.DataFrame(colunas, index=CALENDARIO).assign(Dividends=0.0)


# ----------------------------------------------------------------------------- look-ahead
def test_barra_semanal_so_existe_depois_do_ultimo_pregao_da_semana():
    df = aleatorio(0)
    semana_santa = pd.Timestamp("2020-04-09")  # quinta: a sexta é feriado
    assert semana_santa in barras_semanais(df, CALENDARIO).index
    ate_quarta = df.loc[:"2020-04-08"]
    assert barras_semanais(ate_quarta, CALENDARIO).index[-1] == pd.Timestamp("2020-04-03")
    assert barras_semanais(ate_quarta, ate_quarta.index).index[-1] == pd.Timestamp("2020-04-03")


@pytest.mark.parametrize("gatilho", ["rompimento", "fechamento"])
@pytest.mark.parametrize("medias", [(9, 21), (VWAP,)])
@pytest.mark.parametrize("semente", range(4))
def test_cortar_o_futuro_nao_muda_o_passado(semente, medias, gatilho):
    """O teste definitivo de look-ahead: sinais até a data X têm de ser iguais com e sem o futuro."""
    df, cfg = aleatorio(semente), Config(gatilho=gatilho)
    completo = preparar_ativo("X", df, CALENDARIO, cfg)
    assert len(completo.gatilhos) >= 3

    def ate(ativo, corte):
        entradas = [primeira_entrada(ativo, g, medias, cfg) for g in ativo.gatilhos if g.i <= corte]
        return [(e.i, e.media, round(e.preco, 8), round(e.stop, 8)) for e in entradas if e and e.i <= corte]

    n_entradas = 0
    for g in completo.gatilhos:
        for corte in (g.i - 1, g.i, g.i + 4, g.i + 12):
            cortado = preparar_ativo("X", df.iloc[: corte + 1], CALENDARIO, cfg)
            assert [x.i for x in cortado.gatilhos] == [x.i for x in completo.gatilhos if x.i <= corte]
            assert ate(cortado, corte) == ate(completo, corte)
        n_entradas += len(ate(completo, g.i + 12))
    assert n_entradas > 0


def test_balanco_apos_o_fechamento_so_vale_no_pregao_seguinte():
    datas = pd.to_datetime(["2021-03-05 16:05", "2022-03-04 16:05"])  # sextas-feiras, após o fechamento
    balancos = pd.DataFrame({"eps": [1.0, 1.5], "surpresa": [0.0, 0.0]}, index=datas)
    # +50% sobre um ano antes. Divulgado na sexta à noite, pertence à semana SEGUINTE.
    assert semanas_de_balanco_forte(balancos, CALENDARIO, Config()) == [pd.Timestamp("2022-03-11")]


# ----------------------------------------------------------------------------- entrada
def entrada_de(depois, medias=(9,), **opcoes):
    cfg = Config(**SEM_CUSTO, **opcoes)
    ativo = preparar_ativo("X", papel_com_gatilho(depois), CALENDARIO, cfg)
    assert [g.data for g in ativo.gatilhos] == [SEXTA_DO_EP]
    return primeira_entrada(ativo, ativo.gatilhos[0], medias, cfg), ativo, cfg


def test_rompimento_compra_na_maxima_do_candle_de_toque():
    entrada, _, _ = entrada_de([*RECUO, (114, 119, 113, 118, 900)])
    assert entrada.preco == 118 and not entrada.na_abertura  # máxima do 2º candle do recuo
    assert entrada.stop == pytest.approx(STOP)


def test_abertura_com_gap_compra_na_abertura_e_nao_no_preco_antigo():
    entrada, _, _ = entrada_de([*RECUO, (122, 124, 121, 123, 900)])
    assert entrada.preco == 122 and entrada.na_abertura


def test_fechamento_em_alta_compra_na_abertura_seguinte():
    depois = [*RECUO, (113, 117, 112, 116, 900), (115, 117, 114, 116, 900)]
    entrada, ativo, _ = entrada_de(depois, gatilho="fechamento")
    assert entrada.preco == 115 and entrada.i == ativo.gatilhos[0].i + 4


@pytest.mark.parametrize(("minimo", "n_gatilhos"), [(0.0, 1), (0.119, 1), (0.121, 0)])
def test_gap_minimo_de_abertura(minimo, n_gatilhos):
    cfg = Config(ep_gap_min=minimo)  # no dia do EP o papel abre a 112, contra 100 na véspera
    assert len(preparar_ativo("X", papel_com_gatilho(RECUO), CALENDARIO, cfg).gatilhos) == n_gatilhos


def test_sem_volume_seco_nao_ha_entrada():
    cheio = [(*precos, 9000) for *precos, _ in RECUO]
    assert entrada_de([*cheio, (114, 119, 113, 118, 9000)])[0] is None


def test_perder_a_minima_do_ep_cancela_o_setup():
    assert entrada_de([*RECUO, (112, 113, 98, 110, 700), (111, 119, 110, 118, 900)])[0] is None


@pytest.mark.parametrize(("espera", "entra"), [(28, True), (29, False)])
def test_janela_de_30_pregoes(espera, entra):
    de_lado = [(120, 120.5, 119, 120, 1200)] * espera  # mínimas acima da EMA 21
    toque_e_compra = [(119, 119.5, 109, 118, 700), (118, 125, 117.5, 124, 900)]
    entrada, _, _ = entrada_de([*de_lado, *toque_e_compra], medias=(21,), margem_toque=0.0)
    assert (entrada is not None) == entra  # comprar no 30º pregão vale, no 31º não


# ----------------------------------------------------------------------------- carteira
def simular_um(depois, saida, dividendo=None, **opcoes):
    df = papel_com_gatilho(depois)
    if dividendo:
        df.iloc[dividendo[0], df.columns.get_loc("Dividends")] = dividendo[1]
    cfg = Config(**{**SEM_CUSTO, **opcoes})
    return simular({"X": preparar_ativo("X", df, CALENDARIO, cfg)}, (9,), saida, cfg)


def test_tamanho_respeita_risco_e_teto():
    compra = [*RECUO, (114, 119, 113, 118, 900)]
    t = simular_um(compra, "C").trades.iloc[0]
    assert t.qtd == int(0.015 * 100_000 / (118 - STOP))  # manda o risco de 1,5%
    t = simular_um(compra, "C", alocacao_max=0.10).trades.iloc[0]
    assert t.qtd == int(0.10 * 100_000 / 118)  # manda o teto por ativo


def test_stop_com_gap_executa_na_abertura_pior_que_o_stop():
    t = simular_um([*RECUO, (114, 119, 113, 118, 900), (105, 106, 104, 105, 900)], "C").trades.iloc[0]
    assert t.motivo == "stop inicial" and t.preco_saida == 105


@pytest.mark.parametrize(
    ("barra", "estopado"),
    [
        ((117, 119, 107, 112, 900), True),  # abriu perto da máxima: comprou, depois caiu ao stop
        ((108.6, 119, 108, 118, 900), False),  # abriu perto da mínima: a queda veio antes da compra
        ((108.6, 119, 107, 108, 900), True),  # fechou abaixo do stop: estopado com certeza
    ],
)
def test_ordem_dos_precos_no_dia_da_compra(barra, estopado):
    t = simular_um([*RECUO, barra], "C").trades.iloc[0]
    assert (t.motivo == "stop inicial") == estopado


def test_saida_a_exige_dois_fechamentos_seguidos_e_vende_na_abertura_seguinte():
    alta = [(118 + 2 * i, 121 + 2 * i, 117 + 2 * i, 120 + 2 * i, 900) for i in range(15)]
    um_so = [(130, 131, 125, 126, 900), (140, 150, 139, 149, 900)]
    dois = [(130, 131, 125, 126, 900), (126, 127, 124, 125, 900), (124.5, 126, 124, 125, 900)]
    t = simular_um([*RECUO, *alta, *um_so, *dois], "A").trades.iloc[0]
    assert t.preco_saida == 124.5 and t.motivo.startswith("2 fech.")


@pytest.mark.parametrize(("saida", "motivo"), [("A", "SMA 30"), ("B", "SMA 10"), ("C", "SMA 30")])
def test_saida_semanal_so_executa_na_segunda_feira(saida, motivo):
    # Entra na quarta. A semana seguinte derrete e fecha abaixo da SMA 30, sem tocar no stop largo.
    # Na saída A quem vende é o teto de proteção: só houve um fechamento abaixo da EMA 21.
    semana_1 = [*RECUO, (114, 119, 113, 118, 900), (118, 119, 117, 118, 900), (118, 119, 117, 118, 900)]
    semana_2 = [(118, 119, 117, 117, 900)] * 4 + [(101, 102, 99, 99.5, 900)]
    r = simular_um([*semana_1, *semana_2, (98, 99, 97, 98, 900)], saida, stop_margem=0.2)
    t = r.trades.iloc[0]
    assert t.motivo == f"semana abaixo da {motivo}"
    assert t.saida.weekday() == 0 and t.preco_saida == 98


def test_parcial_em_3r_e_dividendo_entram_no_resultado():
    risco = 118 - STOP
    sobe = [(118, 118 + 3 * risco + 1, 118, 145, 900), (145, 146, 144, 145, 900)]
    depois = [*RECUO, (114, 119, 113, 118, 900), *sobe]
    t = simular_um(depois, "A", parcial=True, dividendo=(-1, 0.5)).trades.iloc[0]
    parcial = int(t.qtd / 3)
    assert t.preco_parcial == pytest.approx(118 + 3 * risco)
    esperado = parcial * 3 * risco + (t.qtd - parcial) * (145 - 118 + 0.5)
    assert t.lucro == pytest.approx(esperado)


def test_custos_dos_dois_lados():
    depois = [*RECUO, (114, 119, 113, 118, 900), (105, 106, 104, 105, 900)]
    t = simular_um(depois, "C", slippage=0.001, corretagem=0.0005).trades.iloc[0]
    compra, venda = 118 * 1.001, 105 * 0.999
    assert (t.preco_entrada, t.preco_saida) == pytest.approx((compra, venda))
    assert t.lucro == pytest.approx(t.qtd * (venda * 0.9995 - compra * 1.0005))
    assert t.r == pytest.approx(t.lucro / (t.qtd * (compra - STOP)))


def test_reentrada_depende_do_parametro():
    depois = [*RECUO, (117, 119, 107, 112, 700), (113, 120, 112, 119, 900)]
    assert len(simular_um(depois, "C").trades) == 1
    trades = simular_um(depois, "C", max_entradas=2).trades
    assert len(trades) == 2 and trades.iloc[1].entrada > trades.iloc[0].saida


def test_sem_alavancagem_quando_o_caixa_nao_da_para_todos():
    depois = [*RECUO, (114, 119, 113, 118, 900), (118, 119, 117, 118, 900)]
    cfg = Config(**SEM_CUSTO)
    ativos = {t: preparar_ativo(t, papel_com_gatilho(depois), CALENDARIO, cfg) for t in "ABCDEFGH"}
    # Oito sinais no mesmo dia, cada um pedindo 18,5% do capital. Cabem cinco inteiros: para o
    # sexto sobram 7%, menos que a metade do tamanho calculado, e ele é ignorado.
    assert list(simular(ativos, (9,), "C", cfg).trades["ticker"]) == list("ABCDE")
    r = simular(ativos, (9,), "C", Config(**SEM_CUSTO, caixa_minimo=0.0))
    assert len(r.trades) == 6 and 0.99 < r.exposicao.max() <= 1.0


def test_patrimonio_fecha_com_a_soma_dos_trades():
    cfg = Config(inicio="2019-06-01")
    ativos = {f"P{s}": preparar_ativo(f"P{s}", aleatorio(s), CALENDARIO, cfg) for s in range(12)}
    r = simular(ativos, (9, 21), "B", cfg)
    assert len(r.trades) > 20
    assert r.capital.iloc[-1] == pytest.approx(cfg.capital + r.trades["lucro"].sum())


# ----------------------------------------------------------------------------- universo e métricas
def test_membros_do_sp500_sao_os_de_cada_epoca(tmp_path):
    (tmp_path / "sp500_atual.csv").write_text("ticker\nAAA\nBRK.B\nVOLTOU\nSW\n")
    (tmp_path / "sp500_mudancas.csv").write_text(
        "data,entrou,saiu\n2023-05-01,VOLTOU,\n2022-01-10,BRK.B,SAIU\n2021-03-01,,VOLTOU\n"
    )
    membros = membros_sp500(tmp_path)

    def dentro(ticker, data):
        return any(entrou <= pd.Timestamp(data) < saiu for entrou, saiu in membros[ticker])

    assert dentro("AAA", "2015-01-01") and dentro("AAA", "2025-01-01")
    assert not dentro("BRK-B", "2022-01-07") and dentro("BRK-B", "2022-01-10")
    assert dentro("SAIU", "2022-01-07") and not dentro("SAIU", "2022-01-10")
    assert [dentro("VOLTOU", d) for d in ("2021-02-26", "2022-06-01", "2023-05-01")] == [True, False, True]
    # A Smurfit Westrock (SW) só existe desde a fusão. Antes, quem estava no índice era a WestRock.
    assert [dentro("SW", d) for d in ("2024-07-05", "2024-07-08")] == [False, True]
    assert [dentro("WRK", d) for d in ("2024-07-05", "2024-07-08")] == [True, False]


def test_cobertura_nao_conta_barra_solta_nem_ticker_reaproveitado():
    dias = CALENDARIO[:100]
    primeira_metade = [(pd.Timestamp.min, dias[50])]
    precos = {
        "OK": pd.DataFrame(index=dias),
        "COMPRADA": pd.DataFrame(index=dias[49:50]),  # sobrou uma barra
        "OUTRA": pd.DataFrame(index=dias[60:]),  # o ticker hoje é de outra empresa
    }
    fracao, sem_dados = cobertura_sp500(dict.fromkeys([*precos, "SUMIU"], primeira_metade), precos, dias)
    assert sem_dados == ["COMPRADA", "OUTRA", "SUMIU"]
    assert fracao == pytest.approx((50 + 1) / 200)


def test_metricas():
    capital = pd.Series(
        [100.0, 120.0, 90.0, 121.0], index=pd.to_datetime(["2020-01-01", "2020-06-01", "2021-06-01", "2021-12-31"])
    )
    m = metricas_capital(capital)
    assert m["max_drawdown"] == pytest.approx(-0.25)
    assert m["cagr"] == pytest.approx(0.10, abs=1e-3)
    trades = pd.DataFrame({"lucro": [300.0, -100.0, -50.0], "r": [3.0, -1.0, -0.5], "aberta": False})
    m = metricas_trades(trades)
    assert (m["win_rate"], m["payoff"], m["profit_factor"]) == pytest.approx((1 / 3, 4.0, 2.0))
