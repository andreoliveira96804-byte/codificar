"""Regras operacionais da carteira, variantes secundárias e estatística."""
import numpy as np
import pandas as pd

from conftest import aleatorio, constante, fazer_painel, rodar
from rompimentos import avaliacao as av
from rompimentos import sinais
from rompimentos.carteira import Mercado, Parametros, simular
from rompimentos.protocolo import Bloco

T0 = 230


def varios(N=14, T=262, vol=None, emp=None, **kw):
    """N papéis rompem no mesmo dia T0, com volumes decrescentes."""
    O, H, L, C, V = constante(T, N)
    O[T0], H[T0], L[T0], C[T0] = 99, 105, 98, 101
    O[T0 + 1:], H[T0 + 1:], L[T0 + 1:], C[T0 + 1:] = 104, 104.5, 103, 104
    V[:] = np.linspace(3e6, 1e6, N) if vol is None else vol
    return fazer_painel(O, H, L, C, V, emp=emp, **kw)


def test_dez_vagas_ranking_e_recusas(cfg):
    r, _, _ = rodar(varios(), cfg)
    o = r.ordens[r.ordens.k == T0]
    assert (o.situacao == "executada").sum() == 10 and (o.situacao == "recusada_sem_vaga").sum() == 4
    assert o[o.situacao == "executada"].j.tolist() == list(range(10))              # maiores volumes financeiros
    x = r.operacoes
    assert np.allclose(x.valor_entrada + x.custo_compra, 10_000)                   # custo dentro da reserva
    assert abs(r.diario.caixa[r.diario.k == T0 + 1].iloc[0]) < 1e-6


def test_empate_pelo_identificador_e_uma_posicao_por_empresa(cfg):
    r, _, _ = rodar(varios(N=4, vol=2e6, emp=[0, 1, 1, 2]), cfg)
    o = r.ordens[r.ordens.k == T0].set_index("j").situacao
    assert o.to_dict() == {0: "executada", 1: "executada", 2: "ignorada_empresa_em_carteira", 3: "executada"}


def test_liquidez_limita_a_reserva(cfg):
    p = varios(N=1, vol=1.05e5)                                                   # US$ 10,29 milhões/dia → 0,1% = 10.290
    r, _, _ = rodar(p, cfg)
    assert r.ordens.limite.iloc[0] == "patrimonio"
    r, _, _ = rodar(p, cfg, capital=1e6)
    o = r.ordens.iloc[0]
    assert o.limite == "liquidez" and np.isclose(o.reserva, 0.001 * 1.05e5 * 98)


def test_vaga_so_reabre_depois_da_venda(cfg):
    """Posição que sai na abertura de e+10 ainda ocupa a vaga no fechamento de e+9."""
    p = varios(N=11)
    for a, v in ((p.O, 104), (p.H, 110), (p.L, 103), (p.C, 109)):                 # papel 10 rompe de novo em e+9 e e+10
        a[T0 + 10, 10] = v
    for a, v in ((p.O, 109), (p.H, 115), (p.L, 108), (p.C, 114)):
        a[T0 + 11, 10] = v
    r, _, _ = rodar(p, cfg)
    s = r.ordens[r.ordens.j == 10].set_index("k").situacao
    assert s[T0] == s[T0 + 10] == "recusada_sem_vaga" and s[T0 + 11] == "executada"


def test_suspensao_abertura_inviavel_e_evento_terminal(cfg):
    p = varios(N=3)
    for a in (p.O, p.H, p.L, p.C, p.V):
        a[T0 + 1, 0] = np.nan                       # 0: abertura inviável cancela a compra
        a[T0 + 11:T0 + 14, 1] = np.nan              # 1: saída espera a primeira abertura
        a[T0 + 6:, 2] = np.nan                      # 2: deslistado sem negociação posterior
    p.O[T0 + 14, 1] = 60.0
    p.L[T0 + 14, 1] = 60.0
    p.C[T0 + 5, 2] = 20.0
    r, _, _ = rodar(p, cfg)
    assert r.ordens[(r.ordens.k == T0) & (r.ordens.j == 0)].situacao.iloc[0] == "cancelada_abertura_inviavel"
    a, b = (r.operacoes[r.operacoes.j == j].iloc[0] for j in (1, 2))
    assert (a.motivo, a.k_saida, a.preco_saida) == ("prazo_atrasado_por_suspensao", T0 + 14, 60)
    assert (b.motivo, b.k_saida, b.preco_saida, b.custo_venda) == ("evento_terminal", T0 + 6, 20, 0)   # a perda aparece


def test_fronteira_zera_a_carteira_com_custo(cfg):
    p = varios(N=2)
    b = Bloco("x", 200, T0 + 4)
    r, _, _ = rodar(p, cfg, bloco=b)
    x = r.operacoes
    assert (x.motivo == "saida_administrativa_fronteira").all() and (x.k_saida == T0 + 4).all() and (x.custo_venda > 0).all()
    assert r.diario.acoes.iloc[-1] == 0 and r.diario.k.iloc[-1] == T0 + 4


def test_intradiario_gatilho_e_abertura(cfg):
    O, H, L, C, V = constante(T=262, N=3)
    H[T0, 0], O[T0, 1], H[T0, 1] = 100.01, 101.5, 102                            # 0 toca o gatilho; 1 abre acima; 2 não toca
    H[T0, 2] = 100.0
    p = fazer_painel(O, H, L, C, V)
    ind = sinais.calcular(p, cfg)
    cand = {t: [(j, ind.ADV[t, j], np.nan, ind.R20[t, j], t) for j in range(3)] for t in (T0,)}
    r = simular(Mercado(p, ind, np.zeros(p.T)), cand, Bloco("x", 200, 261), Parametros.do_protocolo(cfg, intradiario=True))
    x = r.operacoes.set_index("j")
    assert x.preco_entrada.to_dict() == {0: 100.01, 1: 101.5} and (x.e == T0).all() and (x.k_saida == T0 + 10).all()
    assert r.ordens.set_index("j").situacao[2] == "nao_acionada" and np.allclose(r.ordens.reserva, 10_000)   # capital reservado para as três


def test_risco_inteiro_e_reducao_na_abertura(cfg):
    p = varios(N=1)
    r, _, _ = rodar(p, cfg, risco=0.005)
    o, x = r.ordens.iloc[0], r.operacoes.iloc[0]
    atr = sinais.calcular(p, cfg).ATR[T0, 0]
    assert o.qtd_risco == int(500 // (2 * atr)) and o.qtd_planejada == min(o.qtd_risco, int(10_000 // (101 * 1.001)))
    assert x.qtd_entrada == int(o.reserva // (104 * 1.001)) < o.qtd_planejada     # abertura a 104 custa mais que a estimativa a 101
    r2, _, _ = rodar(p, cfg, risco=0.015)
    assert r2.ordens.limite.iloc[0] == "patrimonio"


def test_holm_bootstrap_e_sharpe(cfg):
    assert np.allclose(av.holm(np.array([0.01, 0.04, 0.03, 0.005, 0.5])), [0.04, 0.09, 0.09, 0.025, 0.5])
    g = np.random.default_rng(0)
    x = g.normal(0.0005, 0.01, 500)
    assert np.isclose(av.sharpe(x), np.sqrt(252) * x.mean() / x.std(ddof=1)) and np.isnan(av.sharpe(np.zeros(9)))
    ex = pd.DataFrame(dict(A=x, B=x, C=x + 0.01))
    _, c = av.inferencia_sharpe(ex, cfg)
    assert c.p.iloc[0] == 1 and c.dif.iloc[0] == 0 and c.p.iloc[1] < 0.001
    i = av.indices_blocos(100, 20, 50, 42)
    assert i.shape == (50, 100) and (np.diff(i[:, :20], axis=1) == 1).all() and i.max() < 100
    assert (i == av.indices_blocos(100, 20, 50, 42)).all()


def test_referencia_com_exposicao_total_replica_spy():
    r = np.array([0.01, -0.02, 0.03])
    assert np.allclose(av.referencia_exposicao(np.ones(4), r, np.zeros(3), 0.001), r)
    assert np.allclose(av.referencia_exposicao(np.zeros(4), r, np.full(3, 1e-4), 0.001), 1e-4)


def test_queda_maxima():
    dd, dur, _ = av.queda(np.array([0.1, -0.5, 0.2, 0.2, 1.0]))
    assert np.isclose(dd, -0.5) and dur == 3
