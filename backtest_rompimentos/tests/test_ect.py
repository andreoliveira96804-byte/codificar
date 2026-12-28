"""Testes do estudo das notas ECT. Usam só dados sintéticos."""
import dataclasses

import numpy as np
import pandas as pd
import statsmodels.api as sm
from conftest import aleatorio, constante, fazer_painel

from rompimentos import ect, protocolo, sinais
from rompimentos.carteira import Mercado
from rompimentos.ect_analise import Analise, Sorteios, aparar, medir
from rompimentos.protocolo import Bloco

BL = Bloco("t", 210, 409)


def sorteio(reps=400, bloco=20):
    return Sorteios(BL, bloco, reps, 1)


def test_primeira_abertura_depende_da_hora_de_liberacao():
    assert ect.primeira_abertura_util(np.array([5, 5]), np.array(["abertura (9:30)", "10:00"])).tolist() == [5, 6]


def test_diferenca_igual_a_regressao_com_efeito_de_trimestre():
    g = np.random.default_rng(3)
    n = 500
    t = g.integers(BL.ini, BL.fim + 1, n)
    q = (t - BL.ini) // 50
    a = g.random(n) < .2 + .15 * q
    y = 0.03 * a + 0.05 * q + g.normal(0, .1, n)
    X = np.column_stack([a.astype(float), np.eye(4)[q]])
    b = sm.OLS(y, X).fit().params[0]
    s = sorteio()
    assert np.isclose(s.diferenca(t, y, a, q)["valor"], b, atol=1e-10)
    r = s.regressao(t, y, a[:, None].astype(float), q)[0]
    assert np.isclose(r["valor"], b, atol=1e-6)
    d = s.diferenca(t, y, a, q)
    assert np.isclose(d["ic_inf"], r["ic_inf"], atol=1e-4) and np.isclose(d["ic_sup"], r["ic_sup"], atol=1e-4)
    assert np.isclose(s.ponto(y, a, q), b, atol=1e-10) and np.isnan(s.ponto(y[a], a[a], q[a]))
    # sem o efeito de trimestre a comparação simples erraria, porque os grupos mudam de tamanho com o tempo
    assert abs(y[a].mean() - y[~a].mean() - b) > .01


def test_media_e_p_valor_reagem_ao_efeito():
    g = np.random.default_rng(5)
    t = g.integers(BL.ini, BL.fim + 1, 800)
    y = g.normal(0, .1, 800)
    s = sorteio()
    assert np.isclose(s.media(t, y)["valor"], y.mean()) and s.media(t, y)["p"] > .05
    m = s.media(t, y + .05)
    assert m["p"] < .01 and m["ic_inf"] > 0
    z = y.copy()
    z[:10] = np.nan
    assert np.isclose(s.media(t, z)["valor"], y[10:].mean())


def test_correlacao_de_postos_dentro_do_trimestre():
    g = np.random.default_rng(7)
    n = 600
    t, q = np.sort(g.integers(BL.ini, BL.fim + 1, n)), np.zeros(n, int)
    a = g.integers(0, 8, n) / 10                                   # com empates, como as notas
    b = .2 * a + g.normal(0, .1, n)
    s = sorteio()
    assert np.isclose(s.correlacao(t, a, b, q)["valor"], pd.Series(a).corr(pd.Series(b), method="spearman"))
    # um degrau comum ao trimestre inteiro não pode virar correlação
    q = (t - BL.ini) // 50
    r = s.correlacao(t, a + 5.0 * q, g.normal(0, .1, n) + 3.0 * q, q)
    assert r["ic_inf"] < 0 < r["ic_sup"] and abs(r["valor"]) < .15


def test_blocos_preservam_o_numero_de_pregoes():
    assert (sorteio().W.sum(1) == BL.fim - BL.ini + 1).all()


def test_aparar_limita_extremos():
    y = np.r_[np.zeros(98), 100.0, -100.0]
    assert np.abs(aparar(y)).max() < 100


def _estudo(p, g, j, uso_h="abertura (9:30)", p0=None, spy0=400.0):
    cfg, pl = protocolo.ler(), ect.plano()
    ind = sinais.calcular(p, cfg)
    x = pd.DataFrame(dict(g=g, j=j))
    x["uso"], x["uso_h"] = x.g, uso_h
    x["e0"], x["e1"] = x.uso, np.maximum(x.g + 1, ect.primeira_abertura_util(x.uso.to_numpy(), x.uso_h.to_numpy()))
    x["p0"] = p.O[x.g, x.j] if p0 is None else p0
    x["spy0"], x["faixa"], x["trimestre"], x["tk"] = spy0, "alta", "2020Q4", "T"
    x = pd.concat([x, ect.classificar(p, ind, cfg, x.g.to_numpy(), x.j.to_numpy())], axis=1)
    return ect.Estudo(pl, cfg, p, ind, Mercado(p, ind, np.zeros(p.T)), x, Bloco("t", int(x.g.min()), p.T - 1))


def test_retorno_na_hora_usa_o_preco_da_hora_para_a_acao_e_para_o_spy():
    o, h, l, c, v = constante(T=300)
    p = fazer_painel(o, h, l, c, v)
    r = medir(_estudo(p, [250], [0], uso_h="10:00", p0=100.0, spy0=390.0)).iloc[0]
    esperado = .999 * 98 / (1.001 * 100) - 1
    assert np.isclose(r.h_ret_10, esperado) and np.isclose(r.h_exc_10, esperado - (400 / 390 - 1))
    assert np.isclose(r.f_ret_10, .999 / 1.001 - 1) and np.isclose(r.f_exc_10, r.f_ret_10)
    assert np.isclose(r.h_ret_0, .999 * 98 / (1.001 * 100) - 1)


def test_classificacao_no_dia_do_gap():
    o, h, l, c, v = constante(T=300, N=4)
    # 0: abre e fecha acima; 1: abre acima e devolve; 2: rompe durante o dia; 3: não rompe
    for j, (ab, fe) in enumerate(((110, 112), (110, 99), (99, 105), (97, 99))):
        o[250, j], c[250, j], h[250, j], l[250, j] = ab, fe, max(ab, fe) + 1, min(ab, fe) - 1
    v[250, 0] = 3e6
    es = _estudo(fazer_painel(o, h, l, c, v), [250] * 4, [0, 1, 2, 3])
    assert es.ev.formato.tolist() == ["abriu acima e segurou", "abriu acima e devolveu", "rompeu durante o dia", "não rompeu"]
    assert es.ev.A.tolist() == [1, 0, 1, 0] and es.ev.B.tolist() == [1, 0, 0, 0] and es.ev.C.tolist() == [1, 0, 1, 0]


def test_classificacao_nao_olha_o_futuro():
    p, g = aleatorio(), 300
    cfg = protocolo.ler()
    j = np.arange(p.N)
    a = ect.classificar(p, sinais.calcular(p, cfg), cfg, np.full(p.N, g), j)
    q = dataclasses.replace(p, **{k: getattr(p, k).copy() for k in ("O", "H", "L", "C", "V")})
    for k in ("O", "H", "L", "C", "V"):
        getattr(q, k)[g + 1:] *= np.random.default_rng(1).uniform(.5, 2, (p.T - g - 1, p.N))
    pd.testing.assert_frame_equal(a, ect.classificar(q, sinais.calcular(q, cfg), cfg, np.full(p.N, g), j))


def test_nota_vigente_respeita_prazo_troca_e_hora():
    o, h, l, c, v = constante(T=420, N=2)
    es = _estudo(fazer_painel(o, h, l, c, v), [250, 280, 300], [0, 0, 1])
    es.ev.loc[2, "e1"] = 303                                       # nota liberada só depois
    vig = ect.vigencia(es)
    assert (vig[250:280, 0] == 0).all() and (vig[280:341, 0] == 1).all() and vig[341, 0] == -1 and vig[249, 0] == -1
    assert vig[301, 1] == -1 and (vig[302:361, 1] == 2).all()


def test_criterio_de_leitura():
    base = dict(situacao="", ic_inf=0, ic_sup=0)
    d = Analise.julgar([dict(base, teste="a", p=.001, diferenca=.02, dif_2023_2024=.01, dif_2025_2026=.03, dif_aparada=.02),
                        dict(base, teste="b", p=.001, diferenca=.02, dif_2023_2024=-.01, dif_2025_2026=.03, dif_aparada=.02),
                        dict(base, teste="c", p=.04, diferenca=.02, dif_2023_2024=.01, dif_2025_2026=.03, dif_aparada=.02),
                        dict(base, teste="d", p=.04, diferenca=.02, dif_2023_2024=.01, dif_2025_2026=.03, dif_aparada=.02)])
    assert d.situacao.tolist() == ["evidência robusta", "indício", "inconclusivo", "inconclusivo"]
    d = Analise.julgar([dict(teste="x", situacao="amostra insuficiente", diferenca=np.nan, p=np.nan, dif_2023_2024=np.nan, dif_2025_2026=np.nan, dif_aparada=np.nan),
                        dict(base, teste="y", p=.03, diferenca=.02, dif_2023_2024=.01, dif_2025_2026=.03, dif_aparada=.02)])
    assert d.situacao.tolist() == ["amostra insuficiente", "evidência robusta"] and np.isclose(d.p_holm[1], .03)
