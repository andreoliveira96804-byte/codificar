"""Estudo de eventos: fórmula do retorno, proventos, splits, censura, eventos terminais e comparação E × A."""
import numpy as np
import pandas as pd
import pytest

from conftest import aleatorio, constante, fazer_painel, rodar
from rompimentos import eventos as ev
from rompimentos import sinais
from rompimentos.carteira import Mercado
from rompimentos.protocolo import Bloco

T0 = 230


def base(**kw):
    O, H, L, C, V = constante(T=262)
    O[T0], H[T0], L[T0], C[T0] = 99, 105, 98, 101
    for n in range(T0 + 1, 262):
        O[n], H[n], L[n], C[n] = 104 + n - T0 - 1, 106 + n - T0 - 1, 103 + n - T0 - 1, 105 + n - T0 - 1
    return O, H, L, C, V


def test_retorno_mae_mfe_excesso_e_censura(cfg):
    p = fazer_painel(*base(), prov=[(T0 + 1, 0, 5.0, T0 + 1, "dividendo"), (T0 + 4, 0, 2.0, T0 + 9, "dividendo")])
    p.spy.loc[T0 + 4, "O"] = 404.0
    m = Mercado(p, sinais.calcular(p, cfg), np.zeros(p.T))
    b = Bloco("x", 200, T0 + 6)
    r = ev.avaliar(m, pd.DataFrame(dict(j=[0], t=[T0])), b, [3, 5, 10], 0.001).iloc[0]
    assert np.isclose(r.ret_3, (107 * .999 + 2) / (104 * 1.001) - 1)            # provento na data ex da entrada não conta
    assert np.isclose(r.exc_3, r.ret_3 - 0.01)
    assert np.isclose(r.mae_3, 103 / 104 - 1) and np.isclose(r.mfe_3, 108 / 104 - 1)
    assert np.isclose(r.ret_5, (109 * .999 + 2) / (104 * 1.001) - 1)
    assert np.isnan(r.ret_10) and r.status_10 == ev.CENSURADO


def test_split_no_meio_nao_muda_o_evento(cfg):
    O, H, L, C, V = base()
    f = lambda p: ev.avaliar(Mercado(p, sinais.calcular(p, cfg), np.zeros(p.T)), pd.DataFrame(dict(j=[0], t=[T0])), Bloco("x", 200, 261), [10], .001).iloc[0]
    a = f(fazer_painel(O, H, L, C, V, prov=[(T0 + 7, 0, 2.0, T0 + 7, "dividendo")]))
    X = [x.copy() for x in (O, H, L, C)]
    for x in X:
        x[T0 + 5:] /= 4
    W = V.copy()
    W[T0 + 5:] *= 4
    b = f(fazer_painel(*X, W, splits=[(T0 + 5, 0, 4.0)], prov=[(T0 + 7, 0, 0.5, T0 + 7, "dividendo")]))
    for k in ("ret_10", "exc_10", "mae_10", "mfe_10"):
        assert np.isclose(a[k], b[k])


def test_perda_terminal_e_saida_atrasada_aparecem(cfg):
    O, H, L, C, V = base()
    for x in (O, H, L, C, V):
        x[T0 + 5:T0 + 13] = np.nan
    O[T0 + 13], L[T0 + 13] = 10, 10
    p = fazer_painel(O, H, L, C, V)
    m = Mercado(p, sinais.calcular(p, cfg), np.zeros(p.T))
    s, b = pd.DataFrame(dict(j=[0], t=[T0])), Bloco("x", 200, 261)
    r = ev.avaliar(m, s, b, [10], .001).iloc[0]
    assert r.status_10 == ev.ATRASADO and np.isclose(r.ret_10, 10 * .999 / (104 * 1.001) - 1)
    for x in (O, H, L, C, V):
        x[T0 + 5:] = np.nan
    C[T0 + 4] = L[T0 + 4] = 30
    p = fazer_painel(O, H, L, C, V)
    r = ev.avaliar(Mercado(p, sinais.calcular(p, cfg), np.zeros(p.T)), s, b, [10], .001).iloc[0]
    assert r.status_10 == ev.TERMINAL and np.isclose(r.ret_10, 30 / (104 * 1.001) - 1)


def test_evento_e_carteira_dao_o_mesmo_retorno(cfg):
    """A mesma operação medida pelos dois caminhos independentes."""
    p = aleatorio()
    r, s, _ = rodar(p, cfg, "A")
    m = Mercado(p, sinais.calcular(p, cfg), np.zeros(p.T))
    e = ev.avaliar(m, s[s.regra == "A"], Bloco("teste", 200, p.T - 1), [10], .001)
    x = r.operacoes[r.operacoes.motivo.isin(["prazo", "prazo_atrasado_por_suspensao", "evento_terminal"])].merge(e[["j", "t", "ret_10"]], on=["j", "t"])
    assert len(x) > 50 and np.allclose(x.ret_liquido, x.ret_10)


def test_e_contra_a_caixa_e_saida_comum(cfg):
    O, H, L, C, V = base()
    O[T0 + 2], H[T0 + 2], L[T0 + 2], C[T0 + 2] = 102, 103, 100, 102           # reteste em T0+2 → compra em T0+3
    p = fazer_painel(O, H, L, C, V)
    b, rf = Bloco("x", 200, 261), 1e-3
    m = Mercado(p, sinais.calcular(p, cfg), np.full(p.T, rf))
    ret = sinais.retestes(p, m.ind, cfg, b)
    _, _, r = ev.e_contra_a(m, ret, b, ev.Blocos(b, cfg), cfg, .001)
    x = r[r.t == T0].iloc[0]
    sai = O[T0 + 11, 0] * .999
    assert np.isclose(x.ret_a, sai / (O[T0 + 1, 0] * 1.001) - 1)
    assert np.isclose(x.ret_e, (1 + rf) ** 2 * sai / (O[T0 + 3, 0] * 1.001) - 1)


def test_falha_do_rompimento(cfg):
    O, H, L, C, V = base()
    C[T0 + 5], L[T0 + 5] = 99.9, 99
    p = fazer_painel(O, H, L, C, V)
    m = Mercado(p, sinais.calcular(p, cfg), np.zeros(p.T))
    s = pd.DataFrame(dict(j=[0], t=[T0], R=[100.0]))
    assert ev.falha_do_rompimento(m, s, Bloco("x", 200, 261))[0] == 1
    assert ev.falha_do_rompimento(m, s, Bloco("x", 200, T0 + 5))[0] == 1
    assert np.isnan(ev.falha_do_rompimento(m, s, Bloco("x", 200, T0 + 4))[0])


def test_tercil_do_vix_usa_so_a_vespera():
    v = np.r_[np.linspace(10, 40, 300), 5.0, 90.0]
    t = ev.tercis_vix(v)
    assert np.isnan(t[251]) and t[299] == 2 and t[301] == 0 and t[300] == 2
