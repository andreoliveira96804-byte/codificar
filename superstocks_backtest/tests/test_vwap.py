"""Testes da VWAP ancorada: pullback no diário e reclaim em barras de 2 minutos. Também rodam sem internet."""

from __future__ import annotations

from dataclasses import replace

import numpy as np
import pandas as pd
import pytest
from test_backtest import CALENDARIO, SEM_CUSTO, papel_com_gatilho

from superstocks import intradiario
from superstocks.config import Config
from superstocks.intradiario import barras_2min, buscar_reclaims, pregao_regular
from superstocks.simulador import simular
from superstocks.sinais import RECLAIM, VWAP, preparar_ativo, primeira_entrada, vwap_ancorada

# Dois dias de lado depois do EP, só para o papel existir no diário.
LADO = [(118, 119, 115, 118, 800), (118, 119, 115, 118, 800)]
NIVEL = 117.0  # VWAP fixa nos testes do sinal


def ativo_de(depois, **opcoes):
    cfg = Config(**SEM_CUSTO, **opcoes)
    ativo = preparar_ativo("X", papel_com_gatilho(depois), CALENDARIO, cfg)
    return ativo, ativo.gatilhos[0], cfg


def intradia(*dias, primeiro):
    """Cada dia é uma lista de barras (abertura, máxima, mínima, fechamento), a partir das 9:30."""
    partes = []
    for n, barras in enumerate(dias):
        horario = pd.date_range(CALENDARIO[primeiro + n] + pd.Timedelta("9h30min"), periods=len(barras), freq="2min")
        colunas = ["abertura", "maxima", "minima", "fechamento"]
        partes.append(pd.DataFrame(barras, columns=colunas, index=horario, dtype=float).assign(i=primeiro + n))
    return pd.concat(partes).assign(vwap=NIVEL, volume=100.0)


# O preço perde a VWAP às 9:32, fecha acima dela às 9:34 e a compra sai na abertura das 9:36.
PERDE_E_RETOMA = [(118, 118, 117.5, 117.5), (117.5, 117.6, 115.8, 116), (116, 117.5, 116, 117.4)]


# ----------------------------------------------------------------------------- VWAP no diário
def test_vwap_ancorada_na_abertura_do_dia_do_gap():
    ativo, g, _ = ativo_de([(120, 120.5, 117, 119, 800)])
    assert CALENDARIO[g.i_gap] == pd.Timestamp("2021-03-12")  # a sexta que abriu a 112, contra 100 na véspera
    vwap = vwap_ancorada(ativo, g.i_gap)
    dia_1, dia_2 = (121 + 111 + 120) / 3, (120.5 + 117 + 119) / 3
    assert np.isnan(vwap[g.i_gap - 1]) and vwap[g.i_gap] == pytest.approx(dia_1)
    assert vwap[g.i_gap + 1] == pytest.approx((dia_1 * 5000 + dia_2 * 800) / 5800)


def test_ancora_e_o_maior_gap_de_abertura_e_nao_o_maior_salto():
    df = papel_com_gatilho(LADO)
    quinta, sexta = pd.Timestamp("2021-03-11"), pd.Timestamp("2021-03-12")
    precos = ["Open", "High", "Low", "Close"]
    df.loc[quinta, precos] = 108, 109, 106, 107  # abre 8% acima e fecha com 7% de alta
    df.loc[sexta, precos] = 107, 121, 106.5, 120  # abre sem gap e fecha com 12% de alta
    (g,) = preparar_ativo("X", df, CALENDARIO, Config(**SEM_CUSTO)).gatilhos
    assert CALENDARIO[g.i_gap] == quinta


def test_pullback_ate_a_vwap_nao_precisa_chegar_na_ema():
    # Recuo raso, até 117: encosta na VWAP (117,5) e fica longe da EMA 9 (uns 107).
    ativo, g, cfg = ativo_de([(120, 120.5, 117, 119, 800), (119.5, 121, 119, 120.5, 900)])
    assert primeira_entrada(ativo, g, (9,), cfg) is None
    entrada = primeira_entrada(ativo, g, (VWAP,), cfg)
    assert entrada.preco == 120.5 and entrada.stop == pytest.approx(117 * 0.995)


# ----------------------------------------------------------------------------- reclaim em 2 minutos
def test_reclaim_compra_na_barra_seguinte_com_stop_na_minima_do_dia():
    ativo, g, cfg = ativo_de(LADO)
    barras = intradia([*PERDE_E_RETOMA, (117.6, 119, 117.2, 118.8), (118.8, 118.9, 116.5, 118)], primeiro=g.i + 1)
    (e,) = buscar_reclaims(ativo, g, barras, cfg)
    assert (e.i, e.hora, e.preco, e.i_toque) == (g.i + 1, "09:36", 117.6, g.i + 1)
    assert e.stop == pytest.approx(115.8 - 0.01)
    assert e.resto_do_dia == (119, 116.5)  # só o que veio depois da compra


def test_stop_do_reclaim_igual_ao_das_outras_entradas():
    ativo, g, cfg = ativo_de(LADO, stop_reclaim="pullback")
    barras = intradia([(118, 118, 117.5, 117.5)] * 5, [*PERDE_E_RETOMA, (117.6, 119, 117, 118)], primeiro=g.i + 1)
    (e,) = buscar_reclaims(ativo, g, barras, cfg)
    assert e.stop == pytest.approx(115 * 0.995)  # a mínima do recuo é a de ontem, 115, e não a de hoje


def test_reclaim_pode_acontecer_no_pregao_seguinte():
    ativo, g, cfg = ativo_de(LADO)
    barras = intradia(PERDE_E_RETOMA[:2], [(118, 119, 117.8, 118.5), (118.6, 119, 118, 118.5)], primeiro=g.i + 1)
    (e,) = buscar_reclaims(ativo, g, barras, cfg)
    assert (e.i, e.hora, e.i_toque) == (g.i + 2, "09:32", g.i + 1)


def test_perda_no_fim_da_semana_do_gatilho_conta():
    ativo, g, cfg = ativo_de(LADO)
    barras = intradia([(118, 118, 116, 116.5)], [(118, 119, 117.8, 118.5), (118.6, 119, 118, 118.5)], primeiro=g.i)
    (e,) = buscar_reclaims(ativo, g, barras, cfg)
    assert (e.i, e.hora, e.i_toque) == (g.i + 1, "09:32", g.i)


def test_sem_perder_a_vwap_nao_ha_reclaim():
    ativo, g, cfg = ativo_de(LADO)
    acima = [(118, 118.5, 116.9, 118)] * 10  # o pavio cruza, mas nenhuma barra fecha abaixo
    assert buscar_reclaims(ativo, g, intradia(acima, acima, primeiro=g.i + 1), cfg) == []


def test_barra_seguinte_abaixo_do_stop_espera_o_proximo_sinal():
    ativo, g, cfg = ativo_de(LADO)
    barras = [*PERDE_E_RETOMA, (115.5, 117.6, 115.5, 117.3), (117.4, 118, 117.1, 118)]
    (e,) = buscar_reclaims(ativo, g, intradia(barras, primeiro=g.i + 1), cfg)
    assert e.hora == "09:38" and e.stop == pytest.approx(115.5 - 0.01)


def test_perder_a_minima_do_ep_cancela_o_reclaim():
    ativo, g, cfg = ativo_de([(118, 119, 98, 118, 800), (118, 119, 115, 118, 800)])  # a mínima do EP é 99
    fundo = [(118, 118, 98, 99.5), (99.5, 118, 99, 117.5), (117.6, 118, 117, 118)]
    barras = intradia(fundo, [*PERDE_E_RETOMA, (117.6, 119, 117.2, 118.8)], primeiro=g.i + 1)
    assert buscar_reclaims(ativo, g, barras, cfg) == []


@pytest.mark.parametrize(
    "stop",
    [{"stop_reclaim": "dia"}, {"stop_reclaim": "pullback"}, {"stop_reclaim": "pullback", "stop_tipo": "atr"}],
    ids=["dia", "pullback", "pullback-atr"],
)
def test_cortar_o_futuro_intradiario_nao_muda_a_compra(stop):
    """A compra das 9:36 tem de sair igual sem as barras seguintes e sem a barra diária do próprio dia."""
    r = np.random.default_rng(7)
    n_dias, n_barras, total, topo_no_dia = 12, 30, 0, 0
    for _ in range(12):
        fechamento = 117 + np.cumsum(r.normal(0, 0.6, (n_dias, n_barras)), axis=1) + r.normal(0, 0.8, (n_dias, 1))
        abertura = fechamento + r.normal(0, 0.1, fechamento.shape)
        maxima = np.maximum(abertura, fechamento) + r.uniform(0, 0.2, fechamento.shape)
        minima = np.minimum(abertura, fechamento) - r.uniform(0, 0.2, fechamento.shape)
        diario = [(o[0], h.max(), m.min(), c[-1], 900) for o, h, m, c in zip(abertura, maxima, minima, fechamento)]
        ativo, g, cfg = ativo_de(diario, **stop)
        barras = intradia(*np.stack([abertura, maxima, minima, fechamento], axis=2), primeiro=g.i + 1)
        for e in buscar_reclaims(ativo, g, barras, cfg):
            cortado = ativo_de(diario[: e.i - g.i - 1], **stop)[0]
            ate_a_compra = barras[barras.index <= CALENDARIO[e.i] + pd.Timedelta(f"{e.hora}:00")]
            de_novo = buscar_reclaims(cortado, g, ate_a_compra, cfg)[-1]
            assert (de_novo.i, de_novo.hora, de_novo.preco, de_novo.stop) == (e.i, e.hora, e.preco, e.stop)
            total += 1
            topo_no_dia += ativo.maxima[e.i] > ativo.maxima[g.i_inicio : e.i].max()
    assert total > 50 and topo_no_dia > 5  # inclui dias em que a máxima do recuo muda depois da compra


# ----------------------------------------------------------------------------- simulação
def simular_reclaim(resto_do_dia, **opcoes):
    """Compra a 117,60 com stop em 115,79. A barra diária do dia da compra vai de 110 a 125."""
    ativo, g, cfg = ativo_de([(111, 125, 110, 124, 900), (124, 125, 123, 124, 900)], **opcoes)
    barras = intradia([*PERDE_E_RETOMA, (117.6, 119, 117.2, 118.8)], primeiro=g.i + 1)
    (e,) = buscar_reclaims(ativo, g, barras, cfg)
    ativo = replace(ativo, reclaims={g.i: [replace(e, resto_do_dia=resto_do_dia)]})
    return simular({"X": ativo}, (RECLAIM,), "A", cfg).trades.iloc[0]


@pytest.mark.parametrize(("minima_depois", "estopado"), [(115.79, True), (115.80, False)])
def test_no_dia_da_compra_so_vale_a_minima_depois_dela(minima_depois, estopado):
    t = simular_reclaim((125, minima_depois))
    assert (t.motivo == "stop inicial") == estopado
    assert t.hora == "09:36" and t.media == RECLAIM


@pytest.mark.parametrize(("maxima_depois", "realizou"), [(123.1, True), (122, False)])
def test_parcial_no_dia_da_compra_so_vale_a_maxima_depois_dela(maxima_depois, realizou):
    t = simular_reclaim((maxima_depois, 117), parcial=True)  # +3R = 117,60 + 3 x 1,81 = 123,03
    primeiro_dia = t.preco_parcial == pytest.approx(117.6 + 3 * 1.81)
    assert primeiro_dia == realizou


def test_reentrada_espera_uma_nova_perda_e_retomada():
    dia_1 = [*PERDE_E_RETOMA, (117.6, 119, 117.2, 118.8), (118.8, 118.9, 115, 115.5)]  # estopa e fecha abaixo
    dia_2 = [(118, 119, 117.8, 118.5), (118.6, 119, 118, 118.5)]  # já abre acima
    ativo, g, cfg = ativo_de([(118, 119, 115, 115.5, 900), (118, 119, 117.8, 118.5, 900)], max_entradas=2)
    ativo = replace(ativo, reclaims={g.i: buscar_reclaims(ativo, g, intradia(dia_1, dia_2, primeiro=g.i + 1), cfg)})
    trades = simular({"X": ativo}, (RECLAIM,), "A", cfg).trades
    assert list(trades["entrada"]) == [CALENDARIO[g.i + 1], CALENDARIO[g.i + 2]]
    assert list(trades["hora"]) == ["09:36", "09:32"] and trades["motivo"].iloc[0] == "stop inicial"


def test_no_mesmo_dia_o_caixa_vai_para_quem_sinalizou_antes():
    ativo, g, cfg = ativo_de(LADO, alocacao_max=1.0, risco_por_trade=1.0)
    barras = [*PERDE_E_RETOMA, (117.6, 119, 117.2, 118.8)]
    (cedo,) = buscar_reclaims(ativo, g, intradia(barras, primeiro=g.i + 1), cfg)
    forte = replace(g, forca=9.9)
    tarde = replace(cedo, ticker="FORTE", gatilho=forte, hora="15:00")
    ativos = {
        "FORTE": replace(ativo, ticker="FORTE", gatilhos=[forte], reclaims={g.i: [tarde]}),
        "CEDO": replace(ativo, ticker="CEDO", reclaims={g.i: [replace(cedo, ticker="CEDO")]}),
    }
    assert list(simular(ativos, (RECLAIM,), "C", cfg).trades["ticker"]) == ["CEDO"]


# ----------------------------------------------------------------------------- dados da Massive
def test_pregao_regular_e_vesperas_de_feriado():
    fica = ["2024-07-05 09:30", "2024-07-05 15:58", "2024-07-03 12:58", "2024-11-29 12:58", "2024-12-24 12:58"]
    sai = ["2024-07-05 09:28", "2024-07-05 16:00", "2024-07-03 13:00", "2024-11-29 13:00", "2024-12-24 13:00"]
    barras = pd.DataFrame({"x": 0}, index=pd.to_datetime([*fica, *sai]))
    assert list(pregao_regular(barras).index) == list(pd.to_datetime(fica))


class SessaoFalsa:
    """Responde como a Massive: X é de outra empresa (preços erráticos) e o histórico está no ticker antigo."""

    def __init__(self, ativo, g, escala=1.0, pagina_2=True):
        self.pedidos, self.pagina_2, dias = [], pagina_2, range(g.i_gap, g.i_limite + 1)
        self.certo, self.errado = [], []
        for i in dias:
            for k in range(3):
                horario = (CALENDARIO[i] + pd.Timedelta(minutes=570 + 2 * k)).tz_localize("America/New_York")
                preco = ativo.fechamento[i] / escala + (0.5 if k < 2 else 0)  # a última barra fecha com o diário
                barra = {"t": int(horario.timestamp() * 1000), "o": preco, "h": preco, "l": preco, "c": preco, "v": 10}
                self.certo.append(barra)
                self.errado.append(barra | {"c": preco * (1 + i % 3)})

    def get(self, url, params, timeout):
        self.pedidos.append(url)
        if "/events" in url:
            corpo = {"results": {"events": [{"ticker_change": {"ticker": t}} for t in ("X", "VELHO")]}}
        elif url == "pagina2":
            corpo = {"results": self.certo[5:] if self.pagina_2 else []}
        else:
            corpo = {"results": self.certo[:5], "next_url": "pagina2"} if "/VELHO/" in url else {"results": self.errado}
        return Resposta(200, corpo)


class Resposta:
    def __init__(self, status_code, corpo=None):
        self.status_code, self.corpo = status_code, corpo

    def json(self):
        return self.corpo

    def raise_for_status(self):
        pass


def test_barras_vem_do_ticker_certo_na_escala_do_diario_e_ficam_no_cache(tmp_path):
    lado = [(118, 119, 117, 118 + i % 2, 800) for i in range(40)]
    ativo, g, _ = ativo_de(lado)
    sessao = SessaoFalsa(ativo, g, escala=1.25)  # como numa cisão que só uma das fontes ajustou
    barras = barras_2min(ativo, g, tmp_path, sessao)
    n_dias = g.i_limite - g.i_gap + 1
    assert len(barras) == 3 * n_dias and barras.index[0] == CALENDARIO[g.i_gap] + pd.Timedelta("9h30min")
    assert barras.groupby("i")["fechamento"].last().to_numpy() == pytest.approx(
        ativo.fechamento[g.i_gap : g.i_limite + 1]
    )
    assert barras["vwap"].iloc[4] == pytest.approx(
        barras["fechamento"].iloc[:5].mean()
    )  # volumes iguais: média simples
    pedidos = len(sessao.pedidos)
    pd.testing.assert_frame_equal(barras_2min(ativo, g, tmp_path, sessao), barras)
    assert len(sessao.pedidos) == pedidos


def test_janela_com_pregoes_faltando_nao_serve(tmp_path):
    ativo, g, _ = ativo_de(LADO * 20)
    assert barras_2min(ativo, g, tmp_path, SessaoFalsa(ativo, g)) is not None
    assert barras_2min(ativo, g, tmp_path / "outro", SessaoFalsa(ativo, g, pagina_2=False)) is None
    assert not (tmp_path / "outro").exists()


def test_sem_barras_o_gatilho_sai_do_teste_para_todas_as_entradas(tmp_path, monkeypatch):
    ativo, _, cfg = ativo_de(LADO, inicio_2min="2019-01-01")
    monkeypatch.setattr(intradiario.requests.Session, "get", lambda *a, **k: Resposta(403))  # fora do plano
    novos, sem_barras = intradiario.com_reclaims({"X": ativo}, cfg, tmp_path)
    assert sem_barras == 1 and novos["X"].gatilhos == []


def test_limite_de_consultas_por_minuto_espera_e_tenta_de_novo(tmp_path, monkeypatch):
    ativo, g, _ = ativo_de(LADO)
    sessao, esperas, recusas = SessaoFalsa(ativo, g), [], [Resposta(429), Resposta(429)]
    responder = sessao.get
    monkeypatch.setattr(sessao, "get", lambda *a, **k: recusas.pop() if recusas else responder(*a, **k))
    monkeypatch.setattr(intradiario.time, "sleep", esperas.append)
    assert barras_2min(ativo, g, tmp_path, sessao) is not None
    assert esperas == [60, 60]


def test_chave_recusada_avisa_como_resolver(tmp_path, monkeypatch):
    ativo, g, _ = ativo_de(LADO)
    monkeypatch.setattr(intradiario.requests.Session, "get", lambda *a, **k: Resposta(401))
    with pytest.raises(SystemExit, match="MASSIVE_API_KEY"):
        barras_2min(ativo, g, tmp_path)
